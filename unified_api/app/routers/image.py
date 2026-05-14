from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import clients, jobs, ratelimit
from app.auth import require_api_key

router = APIRouter(
    prefix="/image",
    tags=["image"],
    dependencies=[Depends(require_api_key), *ratelimit.dependencies()],
)


class ImageRequest(BaseModel):
    prompt: str
    negative_prompt: Optional[str] = None
    steps: int = Field(default=25, ge=1, le=100)
    guidance_scale: float = Field(default=7.5, ge=1.0, le=20.0)
    width: int = Field(default=512, ge=256, le=768)
    height: int = Field(default=512, ge=256, le=768)
    seed: Optional[int] = None


@router.post("/generate", responses={200: {"content": {"image/png": {}}}})
async def generate_sync(req: ImageRequest):
    try:
        data = await clients.call_image(req.model_dump(exclude_none=True))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"upstream image API failed: {e}")
    return StreamingResponse(BytesIO(data), media_type="image/png")


@router.post("/jobs")
async def generate_async(req: ImageRequest, request: Request):
    job_id = await jobs.enqueue(request.app.state.arq, "image_job", req.model_dump(exclude_none=True))
    return {"job_id": job_id, "status_url": f"/jobs/{job_id}"}
