from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, status, Request
from app.rate_limiter import limiter
from sqlmodel import Session, select, desc
from celery import Celery
from celery.result import AsyncResult
from app.db import get_session
from app.config import settings
from app.models import Image, User
from app.schemas import ImageLibraryResponse
from app.storage import save_upload, delete_file, get_file_url, PUBLIC_PREFIX
from app.dependencies import get_current_user, validate_uploads
from typing import Annotated

router = APIRouter()

celery_app = Celery("nst_worker", broker=settings.redis_url, backend=settings.redis_url)

@router.post("/generate")
@limiter.limit("3/minute")
def generate_image(
    request: Request,
    content_file: Annotated[UploadFile, File(...)],
    style_file: Annotated[UploadFile, File(...)],
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    _: Annotated[None, Depends(validate_uploads)],
):

    content_key = save_upload(content_file, folder="content")
    style_key = save_upload(style_file, folder="style")

    if not content_key or not style_key:
        # Clean up whichever file did save before raising
        delete_file(content_key)
        delete_file(style_key)
        raise HTTPException(
            status_code=500,
            detail="Failed to upload images to storage. Please try again."
        )

    new_image = Image(
        content_path=content_key,
        style_path=style_key,
        status="PENDING",
        user_id=current_user.id
    )

    try:
        session.add(new_image)
        session.commit()
        session.refresh(new_image)

        task = celery_app.send_task(
            "generate_art",
            args=[content_key, style_key, new_image.id]
        )
    except Exception:
        # Roll back the DB record and delete the orphan files
        session.rollback()
        delete_file(content_key)
        delete_file(style_key)
        raise HTTPException(
            status_code=500,
            detail="Failed to queue task. Your images were not saved. Please try again."
        )

    return {
        "job_id": task.id,
        "database_id": new_image.id,
        "status": "submitted",
        "task_id": task.id,
        "message": "Images uploaded successfully. Processing started."
    }

@router.get("/status/{image_id}", response_model=ImageLibraryResponse)
def get_image_status(
    request: Request,
    image_id: int,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    image = session.get(Image, image_id)

    if not image:
        raise HTTPException(status_code=400, detail= "Image job not found")

    if image.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this image"
        )

    return {
        "id": image.id,
        "status": image.status,
        "result": get_file_url(request, image.result_path),
    }

@router.get("/library", response_model=list[ImageLibraryResponse])
def get_user_library(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
):

    statement = select(Image).where(Image.user_id == current_user.id).order_by(desc(Image.created_at))
    images = session.exec(statement).all()

    return [
        {
            "id": image.id,
            "status": image.status,
            "result": get_file_url(request, image.result_path),
        }
        for image in images
    ]

@router.delete("/library/{image_id}")
def delete_image(
    image_id: int,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)]
):
    image = session.get(Image, image_id)

    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    if image.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to delete this image"
        )

    delete_file(image.result_path)
    delete_file(image.content_path)
    delete_file(image.style_path)

    session.delete(image)
    session.commit()

    return {"message": "Image and stored files deleted successfully"}

@router.post("/generate-public")
@limiter.limit("3/minute")
def generate_public_art(
    request: Request,
    content_file: UploadFile = File(...),
    style_file: UploadFile = File(...),
    _: None = Depends(validate_uploads),
):

    content_key = save_upload(content_file, f"{PUBLIC_PREFIX}/content")
    style_key = save_upload(style_file, f"{PUBLIC_PREFIX}/style")

    if not content_key or not style_key:
        delete_file(content_key)
        delete_file(style_key)
        raise HTTPException(
            status_code=500,
            detail="Failed to upload images to storage. Please try again."
        )

    try:
        task = celery_app.send_task(
            "generate_art",
            args=[content_key, style_key],
            kwargs={"image_id": None, "is_public": True}
        )
    except Exception:
        # Clean up saved files so they don't orphan on disk
        delete_file(content_key)
        delete_file(style_key)
        raise HTTPException(
            status_code=500,
            detail="Failed to queue task. Please try again."
        )

    return {"task_id": task.id}

@router.get("/status/public/{task_id}")
def get_public_status(request: Request, task_id: str):
    task_result = AsyncResult(task_id, app=celery_app)

    if task_result.state == "PENDING" or task_result.state == "STARTED":
        return {"status": "PROCESSING"}

    elif task_result.state == "SUCCESS":
        result_data = dict(task_result.result)

        result_key = result_data.pop("result_key", None)
        if result_key:
            result_data["result_url"] = get_file_url(request, result_key)

        return result_data

    elif task_result.state == "FAILURE":
        return {"status": "FAILED", "error": str(task_result.info)}

    return {"status": "UNKNOWN"}
