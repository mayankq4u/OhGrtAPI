"""
Shared test fixtures.

Sets safe defaults for env vars BEFORE importing the app (so module-level
config reads pick them up), redirects file output into a tempdir, and
short-circuits Redis so the lifespan can run without a real Redis instance.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock

# 1) Repo importable from this file's location
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))

# 2) Env defaults — must be set before any `from app...` import
_TEST_OUTPUTS = Path(tempfile.mkdtemp(prefix="ohgrt_test_outputs_"))
os.environ.setdefault("OUTPUTS_DIR", str(_TEST_OUTPUTS))
os.environ.setdefault("API_KEY", "")          # auth open by default in tests
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "0")  # no rate-limit dep in tests
os.environ.setdefault("REDIS_HOST", "redis-disabled")
os.environ.setdefault("REDIS_PORT", "6379")
os.environ.setdefault("IMAGE_API_URL", "http://image-test:8000")
os.environ.setdefault("VOICE_API_URL", "http://voice-test:8000")
os.environ.setdefault("TEXT_API_URL",  "http://text-test:8000")

# 3) Replace jobs.get_pool with a no-real-Redis stub before main is imported.
# main.lifespan will call this at TestClient startup; returning an AsyncMock
# satisfies app.state.arq without touching the network.
import app.jobs as _jobs  # noqa: E402

async def _fake_get_pool() -> AsyncMock:
    pool = AsyncMock()
    return pool

_jobs.get_pool = _fake_get_pool  # type: ignore[assignment]

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def fastapi_app():
    """The unified_api FastAPI app, freshly imported."""
    from app.main import app
    return app


@pytest.fixture
def client(fastapi_app):
    """TestClient with the lifespan running (against the stubbed pool)."""
    with TestClient(fastapi_app) as tc:
        yield tc
