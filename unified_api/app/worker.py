from app import clients, storage
from app.config import JOB_TIMEOUT
from app.jobs import redis_settings


async def image_job(ctx, payload: dict, job_id: str) -> dict:
    data = await clients.call_image(payload)
    filename = f"{job_id}.png"
    storage.save(filename, data)
    return {
        "kind": "binary",
        "content_type": "image/png",
        "file_url": f"/files/{filename}",
        "filename": filename,
        "size": len(data),
    }


async def voice_job(ctx, payload: dict, job_id: str) -> dict:
    data = await clients.call_voice(payload)
    filename = f"{job_id}.wav"
    storage.save(filename, data)
    return {
        "kind": "binary",
        "content_type": "audio/wav",
        "file_url": f"/files/{filename}",
        "filename": filename,
        "size": len(data),
    }


async def text_job(ctx, payload: dict, job_id: str) -> dict:
    result = await clients.call_text(payload)
    return {"kind": "json", "data": result}


class WorkerSettings:
    functions = [image_job, voice_job, text_job]
    redis_settings = redis_settings()
    job_timeout = JOB_TIMEOUT
    keep_result = 3600  # seconds — how long to retain job results in Redis
    max_jobs = 4
