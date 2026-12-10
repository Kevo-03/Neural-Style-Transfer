import io
from unittest.mock import patch

import celery_worker


def _fake_run_inference(content, style):
    return io.BytesIO(b"stylized:" + content + b"+" + style)


def _seed(storage, key, data):
    path = storage / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return key


def test_public_job_writes_result_and_drops_inputs(storage):
    c = _seed(storage, "temp-public/content/c.jpg", b"C")
    s = _seed(storage, "temp-public/style/s.jpg", b"S")

    with patch.object(celery_worker, "run_inference", _fake_run_inference):
        result = celery_worker.generate_art_task.run(c, s, image_id=None, is_public=True)

    assert result["status"] == "completed"
    assert result["result_key"].startswith("temp-public/results/")
    assert (storage / result["result_key"]).read_bytes() == b"stylized:C+S"
    # anonymous inputs are removed once processed
    assert not (storage / c).exists()
    assert not (storage / s).exists()


def test_private_job_updates_db_and_keeps_inputs(storage):
    c = _seed(storage, "content/c.jpg", b"C")
    s = _seed(storage, "style/s.jpg", b"S")

    with patch.object(celery_worker, "run_inference", _fake_run_inference), \
         patch.object(celery_worker, "_set_status") as set_status:
        result = celery_worker.generate_art_task.run(c, s, image_id=7)

    assert result["status"] == "completed"
    assert result["result_key"].startswith("results/")
    set_status.assert_any_call(7, "PROCESSING")
    set_status.assert_called_with(7, "COMPLETED", result["result_key"])
    assert (storage / c).exists() and (storage / s).exists()


def test_missing_input_marks_failed(storage):
    with patch.object(celery_worker, "_set_status") as set_status:
        result = celery_worker.generate_art_task.run("content/gone.jpg", "style/gone.jpg", image_id=3)

    assert result["status"] == "failed"
    set_status.assert_called_with(3, "FAILED")
