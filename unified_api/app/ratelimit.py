"""
Per-IP rate limiting via fastapi-limiter (Redis-backed).

Disabled when RATE_LIMIT_PER_MINUTE=0. The init helper is called from the
gateway's lifespan; routers ask `dependencies()` for the dependency list to
attach. Returning an empty list bypasses rate limiting cleanly.
"""

from __future__ import annotations

from fastapi import Depends
from fastapi_limiter.depends import RateLimiter

from app.config import RATE_LIMIT_PER_MINUTE


def dependencies() -> list:
    if RATE_LIMIT_PER_MINUTE <= 0:
        return []
    return [Depends(RateLimiter(times=RATE_LIMIT_PER_MINUTE, seconds=60))]
