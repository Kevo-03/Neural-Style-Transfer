import io
import time
from urllib.parse import urlparse
import pytest
from unittest.mock import patch, MagicMock
from sqlmodel import select
from app.models import Image, User


def _seed(storage, key, data=b"data"):
    """Write a file into the temp storage dir and return its key."""
    path = storage / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def _all_files(storage):
    return [p for p in storage.rglob("*") if p.is_file()] if storage.exists() else []


def _fake_upload_file(name="test.jpg", content=b"fake-image-bytes", content_type="image/jpeg"):
    """Create a fake in-memory file for multipart upload."""
    return (name, io.BytesIO(content), content_type)


# ══════════════════════════════════════════════════════════════════════════
# ROOT
# ══════════════════════════════════════════════════════════════════════════

def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "NST API is running!"}


# ══════════════════════════════════════════════════════════════════════════
# POST /generate
# ══════════════════════════════════════════════════════════════════════════

@patch("app.routers.nst.celery_app.send_task")
def test_generate_image_success(mock_send_task, authenticated_client, session, storage):
    mock_task = MagicMock()
    mock_task.id = "celery-task-id-123"
    mock_send_task.return_value = mock_task

    response = authenticated_client.post(
        "/generate",
        files={
            "content_file": _fake_upload_file("content.jpg"),
            "style_file": _fake_upload_file("style.jpg"),
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "submitted"
    assert data["job_id"] == "celery-task-id-123"
    assert "database_id" in data

    # verify DB record
    image = session.get(Image, data["database_id"])
    assert image is not None
    assert image.status == "PENDING"
    assert image.content_path.startswith("content/")
    assert image.style_path.startswith("style/")

    # verify files actually landed on disk with the uploaded bytes
    assert (storage / image.content_path).read_bytes() == b"fake-image-bytes"
    assert (storage / image.style_path).read_bytes() == b"fake-image-bytes"

    # the worker receives storage keys
    assert mock_send_task.call_args.kwargs["args"][:2] == [image.content_path, image.style_path]


def test_generate_image_unauthenticated(client):
    response = client.post(
        "/generate",
        files={
            "content_file": _fake_upload_file(),
            "style_file": _fake_upload_file(),
        },
    )
    assert response.status_code == 401


def test_generate_image_invalid_mime(authenticated_client):
    response = authenticated_client.post(
        "/generate",
        files={
            "content_file": _fake_upload_file("content.pdf", content_type="application/pdf"),
            "style_file": _fake_upload_file("style.jpg"),
        },
    )
    assert response.status_code == 400
    assert "Invalid file type" in response.json()["detail"]


def test_generate_image_invalid_extension(authenticated_client):
    response = authenticated_client.post(
        "/generate",
        files={
            "content_file": _fake_upload_file("content.jpg"),
            "style_file": _fake_upload_file("style.exe", content_type="image/jpeg"),  # Fake mime but bad extension
        },
    )
    assert response.status_code == 400
    assert "Unsupported image format" in response.json()["detail"]


def test_generate_image_too_large(authenticated_client):
    # Generating 21 MB of fake bytes
    big_content = b"0" * (21 * 1024 * 1024)
    response = authenticated_client.post(
        "/generate",
        files={
            "content_file": _fake_upload_file("content.jpg", content=big_content),
            "style_file": _fake_upload_file("style.jpg"),
        },
    )
    assert response.status_code == 413
    assert "too large" in response.json()["detail"]


@patch("app.routers.nst.save_upload")
def test_generate_image_upload_failure(mock_upload, authenticated_client):
    """save_upload returning None (e.g. disk full) must surface as a 500."""
    mock_upload.return_value = None

    response = authenticated_client.post(
        "/generate",
        files={
            "content_file": _fake_upload_file(),
            "style_file": _fake_upload_file(),
        },
    )

    assert response.status_code == 500
    assert "upload" in response.json()["detail"].lower()


# ══════════════════════════════════════════════════════════════════════════
# GET /status/{image_id}
# ══════════════════════════════════════════════════════════════════════════

def test_get_image_status_success(authenticated_client, client, session, storage):
    user = session.exec(select(User).where(User.username == "user_a")).first()

    image = Image(
        user_id=user.id,
        content_path=_seed(storage, "content/1.jpg"),
        style_path=_seed(storage, "style/1.jpg"),
        result_path=_seed(storage, "results/1.jpg", b"result-data"),
        status="COMPLETED",
    )
    session.add(image)
    session.commit()
    session.refresh(image)

    response = authenticated_client.get(f"/status/{image.id}")
    assert response.status_code == 200

    data = response.json()
    assert data["id"] == image.id
    assert data["status"] == "COMPLETED"
    assert data["result"] is not None

    # the signed URL is directly loadable by a client with no auth cookie
    url = urlparse(data["result"])
    assert url.path == "/files/results/1.jpg"
    file_res = client.get(f"{url.path}?{url.query}")
    assert file_res.status_code == 200
    assert file_res.content == b"result-data"


def test_get_image_status_not_found(authenticated_client):
    response = authenticated_client.get("/status/9999")
    assert response.status_code == 400
    assert response.json()["detail"] == "Image job not found"


def test_get_image_status_forbidden(authenticated_client, second_authenticated_client, session):
    user_a = session.exec(select(User).where(User.username == "user_a")).first()
    image = Image(
        user_id=user_a.id,
        content_path="content/c.jpg",
        style_path="style/s.jpg",
        status="PENDING",
    )
    session.add(image)
    session.commit()
    session.refresh(image)

    # user_b tries to access user_a's image
    response = second_authenticated_client.get(f"/status/{image.id}")
    assert response.status_code == 403


# ══════════════════════════════════════════════════════════════════════════
# GET /library
# ══════════════════════════════════════════════════════════════════════════

def test_get_library_success(authenticated_client, session, storage):
    user = session.exec(select(User).where(User.username == "user_a")).first()

    img1 = Image(
        user_id=user.id, content_path="content/c1.jpg",
        style_path="style/s1.jpg", status="COMPLETED",
        result_path=_seed(storage, "results/r1.jpg"),
    )
    img2 = Image(
        user_id=user.id, content_path="content/c2.jpg",
        style_path="style/s2.jpg", status="PENDING",
    )
    session.add_all([img1, img2])
    session.commit()

    response = authenticated_client.get("/library")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    results = {item["status"]: item["result"] for item in data}
    assert "/files/results/r1.jpg?" in results["COMPLETED"]
    assert results["PENDING"] is None


def test_get_library_empty(authenticated_client):
    response = authenticated_client.get("/library")
    assert response.status_code == 200
    assert response.json() == []


def test_get_library_isolation(authenticated_client, second_authenticated_client, session):
    user_a = session.exec(select(User).where(User.username == "user_a")).first()
    user_b = session.exec(select(User).where(User.username == "user_b")).first()

    session.add(Image(
        user_id=user_a.id, content_path="content/a.jpg",
        style_path="style/a.jpg", status="PENDING",
    ))
    session.add(Image(
        user_id=user_b.id, content_path="content/b.jpg",
        style_path="style/b.jpg", status="PENDING",
    ))
    session.commit()

    # user_a should only see their own image
    response = authenticated_client.get("/library")
    assert len(response.json()) == 1


# ══════════════════════════════════════════════════════════════════════════
# DELETE /library/{image_id}
# ══════════════════════════════════════════════════════════════════════════

def test_delete_image_success(authenticated_client, session, storage):
    user = session.exec(select(User).where(User.username == "user_a")).first()

    image = Image(
        user_id=user.id,
        content_path=_seed(storage, "content/del.jpg"),
        style_path=_seed(storage, "style/del.jpg"),
        result_path=_seed(storage, "results/del.jpg"),
        status="COMPLETED",
    )
    session.add(image)
    session.commit()
    session.refresh(image)

    response = authenticated_client.delete(f"/library/{image.id}")
    assert response.status_code == 200
    assert response.json()["message"] == "Image and stored files deleted successfully"

    # verify removed from DB
    assert session.get(Image, image.id) is None

    # verify files removed from disk
    assert _all_files(storage) == []


def test_delete_image_not_found(authenticated_client):
    response = authenticated_client.delete("/library/9999")
    assert response.status_code == 404


def test_delete_image_forbidden(authenticated_client, second_authenticated_client, session, storage):
    user_a = session.exec(select(User).where(User.username == "user_a")).first()
    image = Image(
        user_id=user_a.id, content_path=_seed(storage, "content/c.jpg"),
        style_path=_seed(storage, "style/s.jpg"), status="PENDING",
    )
    session.add(image)
    session.commit()
    session.refresh(image)

    # user_b tries to delete user_a's image
    response = second_authenticated_client.delete(f"/library/{image.id}")
    assert response.status_code == 403
    assert session.get(Image, image.id) is not None
    assert len(_all_files(storage)) == 2


# ══════════════════════════════════════════════════════════════════════════
# POST /generate-public
# ══════════════════════════════════════════════════════════════════════════

@patch("app.routers.nst.celery_app.send_task")
def test_generate_public_success(mock_send_task, client, storage):
    mock_task = MagicMock()
    mock_task.id = "public-task-123"
    mock_send_task.return_value = mock_task

    response = client.post(
        "/generate-public",
        files={
            "content_file": _fake_upload_file(),
            "style_file": _fake_upload_file(),
        },
    )

    assert response.status_code == 200
    assert response.json()["task_id"] == "public-task-123"

    content_key, style_key = mock_send_task.call_args.kwargs["args"]
    assert content_key.startswith("temp-public/content/")
    assert style_key.startswith("temp-public/style/")
    assert (storage / content_key).is_file()


# ══════════════════════════════════════════════════════════════════════════
# GET /status/public/{task_id}
# These endpoints only read Celery AsyncResult — no DB or disk interaction,
# so we mock AsyncResult directly.
# ══════════════════════════════════════════════════════════════════════════

@patch("app.routers.nst.AsyncResult")
def test_public_status_processing(mock_async_result, client):
    mock_result = MagicMock()
    mock_result.state = "PENDING"
    mock_async_result.return_value = mock_result

    response = client.get("/status/public/some-task-id")
    assert response.status_code == 200
    assert response.json()["status"] == "PROCESSING"


@patch("app.routers.nst.get_file_url", side_effect=lambda request, key: f"signed-{key}")
@patch("app.routers.nst.AsyncResult")
def test_public_status_success(mock_async_result, mock_sign, client):
    mock_result = MagicMock()
    mock_result.state = "SUCCESS"
    mock_result.result = {"status": "COMPLETED", "result_key": "temp-public/results/pub.jpg"}
    mock_async_result.return_value = mock_result

    response = client.get("/status/public/some-task-id")
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "COMPLETED"
    assert data["result_url"] == "signed-temp-public/results/pub.jpg"
    assert "result_key" not in data


@patch("app.routers.nst.AsyncResult")
def test_public_status_failure(mock_async_result, client):
    mock_result = MagicMock()
    mock_result.state = "FAILURE"
    mock_result.info = Exception("GPU ran out of memory")
    mock_async_result.return_value = mock_result

    response = client.get("/status/public/some-task-id")
    assert response.status_code == 200
    assert response.json()["status"] == "FAILED"


# ══════════════════════════════════════════════════════════════════════════
# CELERY EAGER MODE — round-trip tests
# Tests the real Celery dispatch → result flow using a lightweight mock
# task registered with task_always_eager=True. No Redis broker needed.
# ══════════════════════════════════════════════════════════════════════════

def test_generate_public_roundtrip(client, storage, celery_eager):
    """Full round-trip: POST /generate-public dispatches a real Celery task
    (eager mode), then GET /status/public/{task_id} retrieves the real result
    from AsyncResult — no mocking of Celery at all."""
    response = client.post(
        "/generate-public",
        files={
            "content_file": _fake_upload_file(),
            "style_file": _fake_upload_file(),
        },
    )

    assert response.status_code == 200
    task_id = response.json()["task_id"]

    # task ran eagerly — AsyncResult should have the real result
    status_response = client.get(f"/status/public/{task_id}")
    assert status_response.status_code == 200

    data = status_response.json()
    assert data["status"] == "completed"
    assert "/files/temp-public/results/mock_output.jpg?" in data["result_url"]


@patch("app.routers.nst.celery_app.send_task", side_effect=Exception("Broker unreachable"))
def test_generate_public_celery_down(mock_send_task, client, storage):
    """When Celery broker is unreachable the endpoint should return 500
    and clean up both uploaded files so they don't orphan on disk."""
    response = client.post(
        "/generate-public",
        files={
            "content_file": _fake_upload_file(),
            "style_file": _fake_upload_file(),
        },
    )

    assert response.status_code == 500
    assert "queue" in response.json()["detail"].lower()

    # Both uploaded files must have been deleted
    assert _all_files(storage) == []


# ══════════════════════════════════════════════════════════════════════════
# GET /files/{key} — signed local file serving
# ══════════════════════════════════════════════════════════════════════════

def _signed_path(key, expires_in=60):
    from app.storage import _sign
    expires = int(time.time()) + expires_in
    return f"/files/{key}?expires={expires}&sig={_sign(key, expires)}"


def test_serve_file_valid_signature(client, storage):
    _seed(storage, "results/ok.jpg", b"jpeg-bytes")
    response = client.get(_signed_path("results/ok.jpg"))
    assert response.status_code == 200
    assert response.content == b"jpeg-bytes"
    assert response.headers["content-type"] == "image/jpeg"


def test_serve_file_bad_signature(client, storage):
    _seed(storage, "results/ok.jpg")
    expires = int(time.time()) + 60
    response = client.get(f"/files/results/ok.jpg?expires={expires}&sig=deadbeef")
    assert response.status_code == 403


def test_serve_file_signature_bound_to_key(client, storage):
    """A valid signature for one file must not unlock another."""
    _seed(storage, "results/mine.jpg")
    _seed(storage, "results/theirs.jpg")
    query = _signed_path("results/mine.jpg").split("?")[1]
    response = client.get(f"/files/results/theirs.jpg?{query}")
    assert response.status_code == 403


def test_serve_file_expired(client, storage):
    _seed(storage, "results/old.jpg")
    response = client.get(_signed_path("results/old.jpg", expires_in=-1))
    assert response.status_code == 403


def test_serve_file_missing(client, storage):
    response = client.get(_signed_path("results/nope.jpg"))
    assert response.status_code == 404


def test_resolve_key_blocks_traversal(storage):
    from app.storage import resolve_key
    assert resolve_key("../secret.txt") is None
    assert resolve_key("results/../../secret.txt") is None
    assert resolve_key("/etc/passwd") is None
    assert resolve_key("https://old-bucket.cdn.digitaloceanspaces.com/x.jpg") is None
    assert resolve_key("results/fine.jpg") == (storage / "results/fine.jpg").resolve()


def test_purge_expired_public_files(storage):
    import os
    from app.storage import purge_expired_public_files
    old = storage / _seed(storage, "temp-public/results/old.jpg")
    fresh = storage / _seed(storage, "temp-public/results/fresh.jpg")
    private = storage / _seed(storage, "results/private.jpg")
    two_days_ago = time.time() - 48 * 3600
    os.utime(old, (two_days_ago, two_days_ago))
    os.utime(private, (two_days_ago, two_days_ago))

    assert purge_expired_public_files(max_age_hours=24) == 1
    assert not old.exists()
    assert fresh.exists()
    assert private.exists()  # never touches logged-in users' files


def test_public_api_url_override(storage, monkeypatch):
    from app.config import settings
    from app.storage import get_file_url
    _seed(storage, "results/x.jpg")
    monkeypatch.setattr(settings, "public_api_url", "https://api.example.com/")
    url = get_file_url(MagicMock(), "results/x.jpg")
    assert url.startswith("https://api.example.com/files/results/x.jpg?expires=")
