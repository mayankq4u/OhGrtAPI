from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from app import clients, jobs, ratelimit
from app.auth import require_api_key

router = APIRouter(
    prefix="/voice",
    tags=["voice"],
    dependencies=[Depends(require_api_key), *ratelimit.dependencies()],
)

_VALID_LANG_CODES = {"a", "b", "e", "f", "h", "i", "j", "p", "r", "z"}


class VoiceRequest(BaseModel):
    text: str
    voice: str = "af_heart"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    lang_code: Optional[str] = Field(
        default=None,
        examples=[None],
        description="Pipeline language override. Valid: a=en-US, b=en-GB, e=es, f=fr, h=hi, i=it, j=ja, p=pt-BR, r=ru, z=zh",
    )

    @field_validator("lang_code")
    @classmethod
    def validate_lang_code(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in _VALID_LANG_CODES:
            raise ValueError(f"Invalid lang_code '{v}'. Must be one of: {sorted(_VALID_LANG_CODES)}")
        return v


@router.post(
    "/tts",
    response_class=Response,
    responses={200: {"content": {"audio/wav": {}}, "description": "WAV audio file"}},
)
async def tts_sync(req: VoiceRequest):
    try:
        data = await clients.call_voice(req.model_dump(exclude_none=True))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"upstream voice API failed: {e}")
    return Response(
        content=data,
        media_type="audio/wav",
        headers={"Content-Disposition": "attachment; filename=output.wav"},
    )


@router.post("/jobs")
async def tts_async(req: VoiceRequest, request: Request):
    job_id = await jobs.enqueue(request.app.state.arq, "voice_job", req.model_dump(exclude_none=True))
    return {"job_id": job_id, "status_url": f"/jobs/{job_id}"}
