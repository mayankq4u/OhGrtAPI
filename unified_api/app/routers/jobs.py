import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from app import jobs, ratelimit, storage
from app.auth import require_api_key

router = APIRouter(
    tags=["jobs"],
    dependencies=[Depends(require_api_key), *ratelimit.dependencies()],
)


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    return await jobs.status(request.app.state.arq, job_id)


@router.get("/files/{filename}")
async def get_file(filename: str):
    p = storage.path_for(filename)
    if p is None:
        raise HTTPException(status_code=404, detail="file not found")
    media_type, _ = mimetypes.guess_type(filename)
    return FileResponse(path=p, media_type=media_type or "application/octet-stream", filename=filename)
