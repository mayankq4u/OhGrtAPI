"""
Router-level tests using FastAPI's TestClient against the live ASGI app
with upstream HTTP calls and the Arq pool mocked out.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import auth, clients, jobs, main, storage


# ---------------------------------------------------------------------------
# Sync endpoints — happy paths with mocked upstreams
# ---------------------------------------------------------------------------

def test_image_sync_returns_png_and_calls_upstream(client, monkeypatch):
    fake = AsyncMock(return_value=b"\x89PNG\r\n\x1a\nfake-bytes")
    monkeypatch.setattr(clients, "call_image", fake)

    r = client.post("/image/generate", json={"prompt": "a cat"})

    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content.startswith(b"\x89PNG")
    fake.assert_awaited_once()
    payload = fake.await_args.args[0]
    assert payload["prompt"] == "a cat"


def test_voice_sync_returns_wav(client, monkeypatch):
    monkeypatch.setattr(clients, "call_voice", AsyncMock(return_value=b"RIFFwav-bytes"))
    r = client.post("/voice/tts", json={"text": "hello"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content == b"RIFFwav-bytes"


def test_text_sync_returns_json(client, monkeypatch):
    monkeypatch.setattr(
        clients, "call_text",
        AsyncMock(return_value={"response": "ok", "tool_used": False}),
    )
    r = client.post("/text/chat", json={"message": "hi"})
    assert r.status_code == 200
    assert r.json() == {"response": "ok", "tool_used": False}


# ---------------------------------------------------------------------------
# Sync endpoints — upstream failure → 502
# ---------------------------------------------------------------------------

def test_image_sync_upstream_failure_502(client, monkeypatch):
    monkeypatch.setattr(clients, "call_image", AsyncMock(side_effect=RuntimeError("boom")))
    r = client.post("/image/generate", json={"prompt": "x"})
    assert r.status_code == 502
    assert "upstream image API failed" in r.json()["detail"]


def test_voice_sync_upstream_failure_502(client, monkeypatch):
    monkeypatch.setattr(clients, "call_voice", AsyncMock(side_effect=RuntimeError("boom")))
    r = client.post("/voice/tts", json={"text": "x"})
    assert r.status_code == 502


def test_text_sync_upstream_failure_502(client, monkeypatch):
    monkeypatch.setattr(clients, "call_text", AsyncMock(side_effect=RuntimeError("boom")))
    r = client.post("/text/chat", json={"message": "x"})
    assert r.status_code == 502


# ---------------------------------------------------------------------------
# Async endpoints — enqueue happens, returns job_id
# ---------------------------------------------------------------------------

def test_image_async_enqueues(client, monkeypatch):
    enq = AsyncMock(return_value="job-abc")
    monkeypatch.setattr(jobs, "enqueue", enq)
    r = client.post("/image/jobs", json={"prompt": "x"})
    assert r.status_code == 200
    assert r.json() == {"job_id": "job-abc", "status_url": "/jobs/job-abc"}
    enq.assert_awaited_once()
    assert enq.await_args.args[1] == "image_job"


def test_voice_async_enqueues(client, monkeypatch):
    monkeypatch.setattr(jobs, "enqueue", AsyncMock(return_value="job-v"))
    r = client.post("/voice/jobs", json={"text": "x"})
    assert r.status_code == 200
    assert r.json()["job_id"] == "job-v"


def test_text_async_enqueues(client, monkeypatch):
    monkeypatch.setattr(jobs, "enqueue", AsyncMock(return_value="job-t"))
    r = client.post("/text/jobs", json={"message": "x"})
    assert r.status_code == 200
    assert r.json()["job_id"] == "job-t"


# ---------------------------------------------------------------------------
# Validation — Pydantic Field bounds enforced
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("body", [
    {},                                                      # missing required prompt
    {"prompt": "x", "steps": 0},                             # steps < 1
    {"prompt": "x", "steps": 999},                           # steps > 100
    {"prompt": "x", "guidance_scale": 0.5},                  # gs < 1.0
    {"prompt": "x", "guidance_scale": 50.0},                 # gs > 20
    {"prompt": "x", "width": 100},                           # width < 256
    {"prompt": "x", "width": 2048},                          # width > 768
    {"prompt": "x", "height": 100},                          # height < 256
])
def test_image_validation_rejects_bad_input(client, body):
    r = client.post("/image/generate", json=body)
    assert r.status_code == 422


@pytest.mark.parametrize("body", [
    {},                                          # missing required text
    {"text": "x", "speed": 0.1},                 # speed < 0.5
    {"text": "x", "speed": 5.0},                 # speed > 2.0
])
def test_voice_validation_rejects_bad_input(client, body):
    r = client.post("/voice/tts", json=body)
    assert r.status_code == 422


def test_text_validation_rejects_missing_message(client):
    r = client.post("/text/chat", json={})
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Content negotiation on GET /
# ---------------------------------------------------------------------------

def test_root_serves_html_when_browser_accepts_html(client):
    r = client.get("/", headers={"Accept": "text/html"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "OhGrt Unified API" in r.text


def test_root_serves_json_to_programmatic_clients(client):
    r = client.get("/", headers={"Accept": "application/json"})
    assert r.status_code == 200
    assert "endpoints" in r.json()
    assert "upstream" in r.json()


def test_root_default_accept_returns_json(client):
    """No Accept header → default */* → JSON, not HTML."""
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")


def test_info_endpoint_always_json(client):
    r = client.get("/info")
    assert r.status_code == 200
    assert "endpoints" in r.json()


# ---------------------------------------------------------------------------
# Files & jobs router
# ---------------------------------------------------------------------------

def test_files_404_for_missing(client):
    r = client.get("/files/definitely-not-a-real-file.png")
    assert r.status_code == 404


def test_files_serves_existing_file(client, monkeypatch, tmp_path):
    # Redirect storage to a fresh tmp dir and drop a file
    monkeypatch.setattr(storage, "OUTPUTS_DIR", tmp_path)
    (tmp_path / "abc.png").write_bytes(b"fake-png")

    r = client.get("/files/abc.png")
    assert r.status_code == 200
    assert r.content == b"fake-png"
    assert r.headers["content-type"] == "image/png"


def test_files_traversal_returns_404(client, monkeypatch, tmp_path):
    """Try to grab a file that exists outside OUTPUTS_DIR via `..`."""
    monkeypatch.setattr(storage, "OUTPUTS_DIR", tmp_path)
    (tmp_path.parent / "leak.txt").write_bytes(b"secret")
    try:
        # Starlette normalises the path; depending on version we may get 404 from us
        # or a 400-ish from the framework. Either way, we must not leak the bytes.
        r = client.get("/files/..%2Fleak.txt")
        assert r.status_code in (404, 400)
        assert r.content != b"secret"
    finally:
        (tmp_path.parent / "leak.txt").unlink(missing_ok=True)


def test_jobs_lookup_proxies_status(client, monkeypatch):
    monkeypatch.setattr(
        jobs, "status",
        AsyncMock(return_value={
            "job_id": "x",
            "status": "complete",
            "result": {"kind": "json", "data": {"response": "hi", "tool_used": False}},
        }),
    )
    r = client.get("/jobs/x")
    assert r.status_code == 200
    assert r.json()["status"] == "complete"
    assert r.json()["result"]["data"]["response"] == "hi"


# ---------------------------------------------------------------------------
# Auth — when API_KEY is set, all protected routes need the header
# ---------------------------------------------------------------------------

def _client_with_auth(monkeypatch, secret: str = "secret-123") -> TestClient:
    """Build a TestClient with auth.API_KEY temporarily set."""
    monkeypatch.setattr(auth, "API_KEY", secret)
    return TestClient(main.app)


def test_protected_endpoint_rejects_missing_key(monkeypatch):
    with _client_with_auth(monkeypatch) as c:
        r = c.post("/image/generate", json={"prompt": "x"})
        assert r.status_code == 401


def test_protected_endpoint_rejects_wrong_key(monkeypatch):
    with _client_with_auth(monkeypatch, "real") as c:
        r = c.post("/voice/tts", json={"text": "x"}, headers={"X-API-Key": "fake"})
        assert r.status_code == 401


def test_protected_endpoint_accepts_correct_key(monkeypatch):
    monkeypatch.setattr(clients, "call_voice", AsyncMock(return_value=b"WAV"))
    with _client_with_auth(monkeypatch, "real") as c:
        r = c.post("/voice/tts", json={"text": "x"}, headers={"X-API-Key": "real"})
        assert r.status_code == 200
        assert r.content == b"WAV"


def test_health_open_even_with_auth_on(monkeypatch):
    """/health stays open so monitoring works without leaking the API key."""
    # Force health probes to return None quickly (don't hit real upstreams)
    async def _none(_url, timeout=5.0):
        return None
    monkeypatch.setattr(clients, "health", _none)
    with _client_with_auth(monkeypatch) as c:
        r = c.get("/health")
        assert r.status_code == 200
        body = r.json()
        # All upstreams should report ok=False because health() returned None
        assert body["image"]["ok"] is False
        assert body["voice"]["ok"] is False
        assert body["text"]["ok"] is False


def test_jobs_endpoint_protected_when_auth_on(monkeypatch):
    with _client_with_auth(monkeypatch) as c:
        r = c.get("/jobs/anything")
        assert r.status_code == 401


def test_files_endpoint_protected_when_auth_on(monkeypatch):
    with _client_with_auth(monkeypatch) as c:
        r = c.get("/files/anything.png")
        assert r.status_code == 401
