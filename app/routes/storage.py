from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import iterate_in_threadpool

from app.exceptions import ApiError
from app.services.storage import (
    CONTENT_TYPES, MAX_UPLOAD_BYTES, MEDIA_TYPES, OCIProofStorage, get_signed_storage,
)

router = APIRouter(prefix="/api/storage", include_in_schema=False)


@router.put("/upload", status_code=204)
async def upload_image(request: Request, token: str) -> Response:
    storage = get_signed_storage()
    if not storage:
        raise ApiError(404, "not_found", "Image storage is unavailable.")
    key, content_type, size = storage.authorize(token, "PUT")
    if content_type not in CONTENT_TYPES or request.headers.get("Content-Type") != content_type:
        raise ApiError(400, "bad_request", "Image content type does not match the upload URL.")
    length = request.headers.get("Content-Length")
    if not isinstance(size, int) or not 1 <= size <= MAX_UPLOAD_BYTES or length not in (None, str(size)):
        raise ApiError(400, "bad_request", "Image size does not match the upload URL.")
    await storage.store(key, request.stream(), content_type, size)
    return Response(status_code=204)


@router.get("/image")
def download_image(token: str) -> Response:
    storage = get_signed_storage()
    if not storage:
        raise ApiError(404, "not_found", "Image storage is unavailable.")
    key, _, _ = storage.authorize(token, "GET")
    media_type = MEDIA_TYPES[key.rsplit(".", 1)[1]]
    if isinstance(storage, OCIProofStorage):
        data = storage.read(key)
        closed = False

        def close():
            nonlocal closed
            if not closed:
                closed = True
                data.close()

        async def chunks():
            try:
                async for chunk in iterate_in_threadpool(data.raw.stream(64 * 1024, decode_content=False)):
                    yield chunk
            finally:
                close()

        return StreamingResponse(chunks(), media_type=media_type, background=BackgroundTask(close))

    path = storage.path(key)
    if not path.is_file():
        raise ApiError(404, "not_found", "Image not found.")
    return FileResponse(path, media_type=media_type)
