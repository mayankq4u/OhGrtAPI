"""
Rate limit enforcement test.
Fires 80 requests at /text/jobs as fast as possible from a single IP.
Counts 200 (accepted) vs 429 (rate-limited) responses.
"""
from __future__ import annotations
import asyncio, os, time
import httpx

BASE_URL = os.getenv("OHGRT_BASE_URL", "http://localhost:8100")
API_KEY  = os.getenv("OHGRT_API_KEY", "")
HEADERS  = {"X-API-Key": API_KEY, "Content-Type": "application/json"} if API_KEY else {"Content-Type": "application/json"}
N = 80


async def fire(client: httpx.AsyncClient, idx: int) -> tuple[int, str]:
    try:
        r = await client.post(f"{BASE_URL}/text/jobs",
                              json={"message": f"rate-limit-test-{idx}"},
                              headers=HEADERS, timeout=10)
        retry_after = r.headers.get("retry-after", "")
        return r.status_code, retry_after
    except Exception as e:
        return -1, str(e)


async def main():
    print(f"Firing {N} requests to /text/jobs with no delay (rate limit = 60/min)...")
    t0 = time.monotonic()
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*[fire(client, i) for i in range(N)])
    elapsed = time.monotonic() - t0

    codes = [r[0] for r in results]
    ok      = codes.count(200) + codes.count(202)
    limited = codes.count(429)
    errors  = len([c for c in codes if c not in (200, 202, 429)])

    retry_afters = [r[1] for r in results if r[0] == 429 and r[1]]

    print(f"Wall time: {elapsed:.2f}s")
    print(f"  200/202 (accepted) : {ok}")
    print(f"  429 (rate-limited) : {limited}")
    print(f"  errors             : {errors}")
    if retry_afters:
        print(f"  Retry-After values : {set(retry_afters)}")
    if limited > 0:
        print("PASS: rate limiter is enforcing the cap")
    else:
        print("WARN: no 429s seen — limiter may not be active or requests were too slow")


if __name__ == "__main__":
    asyncio.run(main())
