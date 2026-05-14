"""
Sync endpoint latency test.
Hits /voice/tts, /text/chat, /image/generate directly (blocking path)
at concurrency=1 and concurrency=5, prints per-call timings + summary.

Usage:
  python bench/sync_latency.py
"""
from __future__ import annotations
import asyncio, os, statistics, time
import httpx

BASE_URL = os.getenv("OHGRT_BASE_URL", "http://localhost:8100")
API_KEY  = os.getenv("OHGRT_API_KEY", "")
HEADERS  = {"X-API-Key": API_KEY} if API_KEY else {}

ENDPOINTS = {
    "voice": ("/voice/tts",      {"text": "hello sync world"}, False),
    "text":  ("/text/chat",      {"message": "Reply with: ok"}, False),
    "image": ("/image/generate", {"prompt": "a red apple", "steps": 10, "width": 384, "height": 384}, True),
}


async def call_once(client: httpx.AsyncClient, path: str, payload: dict) -> float:
    t0 = time.monotonic()
    r = await client.post(f"{BASE_URL}{path}", json=payload, headers=HEADERS, timeout=120)
    r.raise_for_status()
    return time.monotonic() - t0


async def run_concurrency(service: str, path: str, payload: dict, concurrency: int, n: int):
    sem = asyncio.Semaphore(concurrency)
    results: list[float] = []
    errors = 0

    async def bounded(client):
        nonlocal errors
        async with sem:
            try:
                t = await call_once(client, path, payload)
                results.append(t)
            except Exception as e:
                errors += 1
                print(f"  error: {e}")

    async with httpx.AsyncClient() as client:
        t0 = time.monotonic()
        await asyncio.gather(*[bounded(client) for _ in range(n)])
        wall = time.monotonic() - t0

    if results:
        ps = sorted(results)
        p50 = ps[int(len(ps) * 0.5)]
        p95 = ps[min(int(len(ps) * 0.95), len(ps) - 1)]
        print(f"  [{service} c={concurrency} n={n}]  "
              f"ok={len(results)} err={errors}  "
              f"wall={wall:.2f}s  "
              f"mean={statistics.mean(results):.2f}s  "
              f"min={min(results):.2f}s  "
              f"p50={p50:.2f}s  p95={p95:.2f}s  "
              f"max={max(results):.2f}s")
    else:
        print(f"  [{service} c={concurrency} n={n}]  ALL FAILED ({errors} errors)")


async def main():
    for service, (path, payload, is_image) in ENDPOINTS.items():
        print(f"\n=== {service} sync ===")
        n1 = 3 if is_image else 5
        n5 = 5 if is_image else 10
        await run_concurrency(service, path, payload, concurrency=1, n=n1)
        await run_concurrency(service, path, payload, concurrency=5, n=n5)


if __name__ == "__main__":
    asyncio.run(main())
