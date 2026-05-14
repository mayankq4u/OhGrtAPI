from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app import clients, jobs, ratelimit
from app.auth import require_api_key

router = APIRouter(
    prefix="/text",
    tags=["text"],
    dependencies=[Depends(require_api_key), *ratelimit.dependencies()],
)


class TextRequest(BaseModel):
    message: str


@router.post("/chat")
async def chat_sync(req: TextRequest):
    try:
        return await clients.call_text(req.model_dump())
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"upstream text API failed: {e}")


@router.post("/jobs")
async def chat_async(req: TextRequest, request: Request):
    job_id = await jobs.enqueue(request.app.state.arq, "text_job", req.model_dump())
    return {"job_id": job_id, "status_url": f"/jobs/{job_id}"}
