from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi_limiter import FastAPILimiter

from app import clients, jobs
from app.config import (
    IMAGE_API_URL,
    RATE_LIMIT_PER_MINUTE,
    REDIS_HOST,
    REDIS_PORT,
    TEXT_API_URL,
    VOICE_API_URL,
)
from app.landing import LANDING_HTML
from app.routers import image as image_router
from app.routers import jobs as jobs_router
from app.routers import text as text_router
from app.routers import voice as voice_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.arq = await jobs.get_pool()
    redis_client = None
    if RATE_LIMIT_PER_MINUTE > 0:
        redis_client = aioredis.from_url(f"redis://{REDIS_HOST}:{REDIS_PORT}", encoding="utf-8")
        await FastAPILimiter.init(redis_client)
    try:
        yield
    finally:
        await app.state.arq.close()
        if redis_client is not None:
            await FastAPILimiter.close()
            await redis_client.aclose()


app = FastAPI(
    title="OhGrt Unified API",
    description="Gateway over image / voice / text services with sync + async (Arq + Redis) endpoints.",
    lifespan=lifespan,
)

app.include_router(image_router.router)
app.include_router(voice_router.router)
app.include_router(text_router.router)
app.include_router(jobs_router.router)


_INFO = {
    "status": "running",
    "endpoints": {
        "image_sync": "POST /image/generate",
        "image_async": "POST /image/jobs",
        "voice_sync": "POST /voice/tts",
        "voice_async": "POST /voice/jobs",
        "text_sync": "POST /text/chat",
        "text_async": "POST /text/jobs",
        "job_status": "GET /jobs/{job_id}",
        "file_download": "GET /files/{filename}",
    },
    "upstream": {
        "image": IMAGE_API_URL,
        "voice": VOICE_API_URL,
        "text": TEXT_API_URL,
    },
}


@app.get("/", include_in_schema=False)
async def root(request: Request):
    accept = request.headers.get("accept", "")
    # Browsers send "text/html,...". Programmatic clients usually send */* or application/json.
    if "text/html" in accept:
        return HTMLResponse(LANDING_HTML)
    return JSONResponse(_INFO)


@app.get("/info", tags=["meta"])
async def info():
    """Programmatic metadata (also returned by GET / when Accept != text/html)."""
    return _INFO


@app.get("/health")
async def health():
    image, voice, text = (
        await clients.health(IMAGE_API_URL),
        await clients.health(VOICE_API_URL),
        await clients.health(TEXT_API_URL),
    )
    return {
        "image": {"ok": image is not None, "info": image},
        "voice": {"ok": voice is not None, "info": voice},
        "text": {"ok": text is not None, "info": text},
    }
