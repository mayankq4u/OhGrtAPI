import uuid

from arq.connections import ArqRedis, RedisSettings, create_pool
from arq.jobs import Job, JobStatus

from app.config import REDIS_HOST, REDIS_PORT


def redis_settings() -> RedisSettings:
    return RedisSettings(host=REDIS_HOST, port=REDIS_PORT)


async def get_pool() -> ArqRedis:
    return await create_pool(redis_settings())


def new_job_id() -> str:
    return uuid.uuid4().hex


async def enqueue(pool: ArqRedis, function: str, payload: dict) -> str:
    job_id = new_job_id()
    await pool.enqueue_job(function, payload, job_id, _job_id=job_id)
    return job_id


async def status(pool: ArqRedis, job_id: str) -> dict:
    job = Job(job_id, redis=pool)
    s: JobStatus = await job.status()
    out: dict = {"job_id": job_id, "status": s.value}
    if s == JobStatus.complete:
        try:
            result = await job.result(timeout=0.1)
            out["result"] = result
        except Exception as e:
            out["status"] = "failed"
            out["error"] = str(e)
    return out
