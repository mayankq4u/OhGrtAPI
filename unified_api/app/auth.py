"""
API-key authentication.

Set the API_KEY env var on the gateway/worker containers to require
clients to send `X-API-Key: <value>` on every protected endpoint.

If API_KEY is empty (the default), all endpoints stay open. This keeps
local-dev workflows unchanged. Once you set API_KEY, the dependency
fails closed.
"""

from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

API_KEY = os.getenv("API_KEY", "").strip()

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(provided: str | None = Security(api_key_header)) -> None:
    if not API_KEY:
        return  # auth disabled (no key configured)
    if not provided or not hmac.compare_digest(provided, API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or missing X-API-Key",
        )
