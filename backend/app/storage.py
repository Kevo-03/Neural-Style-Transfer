"""Local-disk file storage.

Files live under ``settings.storage_dir`` and are referenced in the database by
a relative *key* such as ``content/3f2a...e1.jpg``. Browsers receive
short-lived HMAC-signed URLs (``/files/<key>?expires=...&sig=...``) served by
``app.routers.files`` — the local equivalent of S3 presigned URLs, so private
images stay private without the frontend needing to send auth cookies.
"""
import hashlib
import hmac
import shutil
import time
import uuid
from pathlib import Path
from typing import BinaryIO, Optional
from urllib.parse import urlencode

from fastapi import HTTPException, Request, UploadFile

from app.config import settings

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "heic", "heif"}
PUBLIC_PREFIX = "temp-public"


def validate_upload(file: UploadFile, max_size_mb: int = 20):
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail=f"Invalid file type for {file.filename}. Must be an image.")

    ext = file.filename.split(".")[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported image format: {ext}")

    if file.size and file.size > max_size_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File {file.filename} is too large. Maximum size is {max_size_mb}MB.")


# ── paths ────────────────────────────────────────────────────────────────

def storage_root() -> Path:
    root = Path(settings.storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_key(key: str) -> Optional[Path]:
    """Map a storage key to an absolute path inside the storage root.

    Returns None for anything that isn't a plain relative key (legacy
    DigitalOcean URLs, absolute paths, ``..`` traversal attempts).
    """
    if not key or "://" in key:
        return None
    root = storage_root()
    path = (root / key).resolve()
    if not path.is_relative_to(root) or path == root:
        return None
    return path


def _new_key(folder: str, extension: str) -> str:
    return f"{folder.strip('/')}/{uuid.uuid4().hex}.{extension.lower()}"


# ── write / read / delete ────────────────────────────────────────────────

def save_stream(stream: BinaryIO, folder: str, extension: str) -> str:
    """Write a binary stream to storage and return its key."""
    key = _new_key(folder, extension)
    path = resolve_key(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "wb") as out:
            shutil.copyfileobj(stream, out)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return key


def save_upload(file: UploadFile, folder: str = "uploads") -> Optional[str]:
    """Persist an uploaded file. Returns its key, or None on failure."""
    extension = file.filename.split(".")[-1] if "." in file.filename else "jpg"
    try:
        file.file.seek(0)
        return save_stream(file.file, folder, extension)
    except Exception as e:
        print(f"Saving upload failed: {e}")
        return None


def read_file(key: str) -> bytes:
    path = resolve_key(key)
    if path is None or not path.is_file():
        raise FileNotFoundError(f"Stored file not found: {key}")
    return path.read_bytes()


def delete_file(key: Optional[str]):
    if not key:
        return
    path = resolve_key(key)
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except Exception as e:
        print(f"Failed to delete {key}: {e}")


def purge_expired_public_files(max_age_hours: Optional[int] = None) -> int:
    """Delete anonymous-mode files older than the TTL. Returns count removed."""
    max_age_hours = settings.public_file_ttl_hours if max_age_hours is None else max_age_hours
    public_dir = storage_root() / PUBLIC_PREFIX
    if not public_dir.is_dir():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for path in public_dir.rglob("*"):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except FileNotFoundError:
            pass
    return removed


# ── signed URLs ──────────────────────────────────────────────────────────

def _sign(key: str, expires: int) -> str:
    message = f"{key}:{expires}".encode()
    return hmac.new(settings.secret_key.encode(), message, hashlib.sha256).hexdigest()


def verify_signature(key: str, expires: int, sig: str) -> bool:
    if expires < int(time.time()):
        return False
    return hmac.compare_digest(_sign(key, expires), sig)


def get_file_url(request: Request, key: Optional[str], expiration: Optional[int] = None) -> Optional[str]:
    """Absolute, time-limited URL the browser can load directly."""
    if not key or resolve_key(key) is None:
        return None
    expiration = settings.file_url_expire_seconds if expiration is None else expiration
    expires = int(time.time()) + expiration
    base = (settings.public_api_url or str(request.base_url)).rstrip("/")
    query = urlencode({"expires": expires, "sig": _sign(key, expires)})
    return f"{base}/files/{key}?{query}"
