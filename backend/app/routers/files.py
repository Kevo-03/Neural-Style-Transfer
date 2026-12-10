import mimetypes

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.storage import resolve_key, verify_signature

router = APIRouter()


@router.get("/files/{key:path}", name="serve_file")
def serve_file(key: str, expires: int, sig: str):
    if not verify_signature(key, expires, sig):
        raise HTTPException(status_code=403, detail="Invalid or expired link")

    path = resolve_key(key)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )
