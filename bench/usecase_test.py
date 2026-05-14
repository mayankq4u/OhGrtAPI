"""
End-to-end use-case test suite for OhGrt Unified API.
Covers every documented endpoint, auth, validation, and error paths.

Usage:
  python bench/usecase_test.py
"""
from __future__ import annotations
import asyncio, hashlib, os, sys, time
import httpx

BASE_URL = os.getenv("OHGRT_BASE_URL", "http://localhost:8100")
API_KEY  = os.getenv("OHGRT_API_KEY", "")
GOOD_H   = {"X-API-Key": API_KEY} if API_KEY else {}
BAD_H    = {"X-API-Key": "wrong-key-000000000000000000000000000000000000000"}

PASS = "PASS"
FAIL = "FAIL"
results: list[tuple[str, str, str]] = []  # (name, status, detail)


def record(name: str, ok: bool, detail: str = ""):
    status = PASS if ok else FAIL
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" - {detail}" if detail else ""))
    results.append((name, status, detail))


async def poll_job(client: httpx.AsyncClient, job_id: str, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r = await client.get(f"{BASE_URL}/jobs/{job_id}", headers=GOOD_H, timeout=10)
        data = r.json()
        if data["status"] in ("complete", "failed", "not_found"):
            return data
        await asyncio.sleep(1)
    return {"status": "timeout"}


async def main():
    async with httpx.AsyncClient(timeout=180) as c:

        # ── Open endpoints (no auth required) ──────────────────────────────
        print("\n[1] Open endpoints")

        r = await c.get(f"{BASE_URL}/health")
        ok = r.status_code == 200
        d = r.json()
        detail = f"image={d['image']['ok']} voice={d['voice']['ok']} text={d['text']['ok']}"
        record("GET /health", ok and all(v["ok"] for v in d.values()), detail)

        r = await c.get(f"{BASE_URL}/", headers={"Accept": "application/json"})
        record("GET / (JSON)", r.status_code == 200 and "endpoints" in r.json())

        r = await c.get(f"{BASE_URL}/info")
        record("GET /info", r.status_code == 200 and r.json()["status"] == "running")

        r = await c.get(f"{BASE_URL}/docs")
        record("GET /docs (Swagger)", r.status_code == 200 and "swagger" in r.text.lower())

        r = await c.get(f"{BASE_URL}/openapi.json")
        record("GET /openapi.json", r.status_code == 200 and "paths" in r.json())

        # ── Authentication ──────────────────────────────────────────────────
        print("\n[2] Authentication")

        r = await c.post(f"{BASE_URL}/text/chat", json={"message": "hi"})  # no key
        record("POST /text/chat -no key ->401", r.status_code == 401)

        r = await c.post(f"{BASE_URL}/text/chat", json={"message": "hi"}, headers=BAD_H)
        record("POST /text/chat -wrong key ->401", r.status_code == 401)

        r = await c.post(f"{BASE_URL}/text/chat", json={"message": "Reply with: ok"}, headers=GOOD_H)
        record("POST /text/chat -valid key ->200", r.status_code == 200)

        # ── Input validation (422) ──────────────────────────────────────────
        print("\n[3] Input validation")

        r = await c.post(f"{BASE_URL}/image/generate", json={}, headers=GOOD_H)
        record("POST /image/generate -missing prompt ->422", r.status_code == 422)

        r = await c.post(f"{BASE_URL}/voice/tts", json={}, headers=GOOD_H)
        record("POST /voice/tts -missing text ->422", r.status_code == 422)

        r = await c.post(f"{BASE_URL}/text/chat", json={}, headers=GOOD_H)
        record("POST /text/chat -missing message ->422", r.status_code == 422)

        r = await c.post(f"{BASE_URL}/image/generate",
                         json={"prompt": "x", "steps": 999}, headers=GOOD_H)
        record("POST /image/generate -steps out of range ->422", r.status_code == 422)

        r = await c.post(f"{BASE_URL}/image/generate",
                         json={"prompt": "x", "width": 9999}, headers=GOOD_H)
        record("POST /image/generate -width out of range ->422", r.status_code == 422)

        # ── Text sync ──────────────────────────────────────────────────────
        print("\n[4] Text sync (POST /text/chat)")

        r = await c.post(f"{BASE_URL}/text/chat",
                         json={"message": "Reply with exactly: hello"}, headers=GOOD_H)
        ok = r.status_code == 200 and "response" in r.json()
        record("basic chat", ok, r.json().get("response", "")[:60] if ok else str(r.status_code))

        r = await c.post(f"{BASE_URL}/text/chat",
                         json={"message": "What is 2+2? Reply with just the number."}, headers=GOOD_H)
        record("math question", r.status_code == 200 and "response" in r.json(),
               r.json().get("response", "")[:60] if r.status_code == 200 else "")

        r = await c.post(f"{BASE_URL}/text/chat",
                         json={"message": "Reply with: ok"}, headers=GOOD_H)
        data = r.json()
        record("tool_used field present", r.status_code == 200 and "tool_used" in data,
               f"tool_used={data.get('tool_used')}")

        # ── Voice sync ──────────────────────────────────────────────────────
        print("\n[5] Voice sync (POST /voice/tts)")

        r = await c.post(f"{BASE_URL}/voice/tts",
                         json={"text": "Hello from the test suite."}, headers=GOOD_H)
        ok = r.status_code == 200 and r.headers.get("content-type", "").startswith("audio/wav")
        record("basic TTS -returns WAV", ok, f"{len(r.content)} bytes")

        r = await c.post(f"{BASE_URL}/voice/tts",
                         json={"text": "Speed test.", "speed": 1.5, "voice": "af_bella"},
                         headers=GOOD_H)
        record("TTS with speed + voice", r.status_code == 200, f"{len(r.content)} bytes")

        r = await c.post(f"{BASE_URL}/voice/tts",
                         json={"text": "UK accent test.", "lang_code": "b"}, headers=GOOD_H)
        record("TTS lang_code=b (UK English)", r.status_code == 200, f"{len(r.content)} bytes")

        # ── Image sync ──────────────────────────────────────────────────────
        print("\n[6] Image sync (POST /image/generate)")

        r = await c.post(f"{BASE_URL}/image/generate",
                         json={"prompt": "a red apple", "steps": 8, "width": 384, "height": 384},
                         headers=GOOD_H, timeout=120)
        ok = r.status_code == 200 and r.headers.get("content-type", "") == "image/png"
        record("basic generate -returns PNG", ok, f"{len(r.content)} bytes")

        r = await c.post(f"{BASE_URL}/image/generate",
                         json={"prompt": "a sunset", "negative_prompt": "clouds",
                               "steps": 8, "seed": 42, "width": 384, "height": 384},
                         headers=GOOD_H, timeout=120)
        record("generate with negative_prompt + seed", r.status_code == 200, f"{len(r.content)} bytes")

        # seed reproducibility: same params ->same bytes
        r1 = await c.post(f"{BASE_URL}/image/generate",
                          json={"prompt": "a blue circle", "steps": 8,
                                "seed": 7777, "width": 256, "height": 256},
                          headers=GOOD_H, timeout=120)
        r2 = await c.post(f"{BASE_URL}/image/generate",
                          json={"prompt": "a blue circle", "steps": 8,
                                "seed": 7777, "width": 256, "height": 256},
                          headers=GOOD_H, timeout=120)
        same = hashlib.sha256(r1.content).hexdigest() == hashlib.sha256(r2.content).hexdigest()
        record("seed reproducibility (same seed ->identical PNG)", same)

        # ── Text async ──────────────────────────────────────────────────────
        print("\n[7] Text async (POST /text/jobs ->GET /jobs/{id})")

        r = await c.post(f"{BASE_URL}/text/jobs",
                         json={"message": "Reply with: async-ok"}, headers=GOOD_H)
        ok = r.status_code == 200 and "job_id" in r.json()
        job_id = r.json().get("job_id", "") if ok else ""
        record("submit text job ->job_id returned", ok, f"job_id={job_id[:8]}…")

        if job_id:
            result = await poll_job(c, job_id)
            ok = result["status"] == "complete" and result.get("result", {}).get("kind") == "json"
            record("poll until complete -kind=json", ok,
                   result.get("result", {}).get("data", {}).get("response", "")[:60] if ok else result["status"])

            # unknown job id ->not_found
            r = await c.get(f"{BASE_URL}/jobs/00000000-nonexistent", headers=GOOD_H)
            record("GET /jobs/nonexistent ->not_found", r.json().get("status") == "not_found")

        # ── Voice async ──────────────────────────────────────────────────────
        print("\n[8] Voice async (POST /voice/jobs ->GET /jobs/{id} ->GET /files/{name})")

        r = await c.post(f"{BASE_URL}/voice/jobs",
                         json={"text": "Async voice test."}, headers=GOOD_H)
        ok = r.status_code == 200 and "job_id" in r.json()
        job_id = r.json().get("job_id", "") if ok else ""
        record("submit voice job ->job_id returned", ok)

        if job_id:
            result = await poll_job(c, job_id)
            ok = result["status"] == "complete"
            fname = result.get("result", {}).get("filename", "") if ok else ""
            record("poll until complete -binary/wav", ok and result["result"]["kind"] == "binary",
                   f"file={fname}")

            if fname:
                r = await c.get(f"{BASE_URL}/files/{fname}", headers=GOOD_H)
                ok = r.status_code == 200 and r.headers.get("content-type", "").startswith("audio/")
                record(f"GET /files/{fname[:16]}… ->audio bytes", ok, f"{len(r.content)} bytes")

        # ── Image async ──────────────────────────────────────────────────────
        print("\n[9] Image async (POST /image/jobs ->GET /jobs/{id} ->GET /files/{name})")

        r = await c.post(f"{BASE_URL}/image/jobs",
                         json={"prompt": "a green tree", "steps": 8,
                               "width": 256, "height": 256}, headers=GOOD_H)
        ok = r.status_code == 200 and "job_id" in r.json()
        job_id = r.json().get("job_id", "") if ok else ""
        record("submit image job ->job_id returned", ok)

        if job_id:
            result = await poll_job(c, job_id, timeout=180)
            ok = result["status"] == "complete"
            fname = result.get("result", {}).get("filename", "") if ok else ""
            record("poll until complete -binary/png", ok and result["result"]["kind"] == "binary",
                   f"file={fname}")

            if fname:
                r = await c.get(f"{BASE_URL}/files/{fname}", headers=GOOD_H)
                ok = r.status_code == 200 and r.headers.get("content-type", "") == "image/png"
                record(f"GET /files/{fname[:16]}… ->PNG bytes", ok, f"{len(r.content)} bytes")

        # ── File endpoint edge cases ─────────────────────────────────────────
        print("\n[10] File edge cases")

        r = await c.get(f"{BASE_URL}/files/does_not_exist.png", headers=GOOD_H)
        record("GET /files/missing.png ->404", r.status_code == 404)

        for traversal in ["../etc/passwd", "..%2Fetc%2Fpasswd", "%2F%2F%2Fetc%2Fpasswd"]:
            r = await c.get(f"{BASE_URL}/files/{traversal}", headers=GOOD_H)
            record(f"path traversal ({traversal[:20]}) ->400/404/422",
                   r.status_code in (400, 404, 422), f"got {r.status_code}")

        # ── Content negotiation ─────────────────────────────────────────────
        print("\n[11] Content negotiation (GET /)")

        r = await c.get(f"{BASE_URL}/", headers={"Accept": "text/html"})
        record("GET / Accept:text/html ->HTML landing page",
               r.status_code == 200 and "<html" in r.text.lower())

        r = await c.get(f"{BASE_URL}/", headers={"Accept": "application/json"})
        record("GET / Accept:application/json ->JSON", r.status_code == 200 and "endpoints" in r.json())

    # ── Summary ──────────────────────────────────────────────────────────────
    total  = len(results)
    passed = sum(1 for _, s, _ in results if s == PASS)
    failed = total - passed
    print(f"\n{'='*50}")
    print(f"Results: {passed}/{total} passed, {failed} failed")
    if failed:
        print("\nFailed tests:")
        for name, status, detail in results:
            if status == FAIL:
                print(f"  ✗ {name}" + (f" -{detail}" if detail else ""))
    return failed


if __name__ == "__main__":
    failed = asyncio.run(main())
    sys.exit(1 if failed else 0)
