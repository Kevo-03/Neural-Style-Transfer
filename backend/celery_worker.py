import time
from celery import Celery
from ml_engine.inference import run_inference
from app.db import engine
from app.models import Image
from app.config import settings
from app.storage import (
    PUBLIC_PREFIX,
    delete_file,
    purge_expired_public_files,
    read_file,
    save_stream,
)
from sqlmodel import Session

celery_app = Celery(
    "nst_worker",
    broker=settings.redis_url,
    backend=settings.redis_url
)


def _set_status(image_id, status, result_key=None):
    with Session(engine) as session:
        image = session.get(Image, image_id)
        if image:
            image.status = status
            if result_key:
                image.result_path = result_key
            session.add(image)
            session.commit()


@celery_app.task(name="generate_art")
def generate_art_task(content_key, style_key, image_id=None, is_public=False):

    print(f"Worker received job. Public Mode: {is_public}, DB ID: {image_id}")

    try:
        print("Reading input images from storage...")
        content_bytes = read_file(content_key)
        style_bytes = read_file(style_key)

        if not is_public and image_id:
            _set_status(image_id, "PROCESSING")

        print("Running ML Inference in RAM...")
        start = time.time()

        output_stream = run_inference(content_bytes, style_bytes)

        print(f"Inference finished in {time.time() - start:.2f}s")

        folder = f"{PUBLIC_PREFIX}/results" if is_public else "results"
        result_key = save_stream(output_stream, folder, "jpg")

        if not is_public and image_id:
            _set_status(image_id, "COMPLETED", result_key)

        return {"status": "completed", "result_key": result_key}

    except Exception as e:
        print(f"Worker Error: {e}")
        if not is_public and image_id:
            _set_status(image_id, "FAILED")
        return {"status": "failed", "error": str(e)}

    finally:
        if is_public:
            # Anonymous inputs are never shown again — drop them right away,
            # and sweep old anonymous results while we're here.
            delete_file(content_key)
            delete_file(style_key)
            purge_expired_public_files()
