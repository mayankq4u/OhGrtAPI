"""
Async load test for the OhGrt unified API.

  python bench/load.py --service image --count 100 --concurrency 100
  python bench/load.py --service voice --count 100
  python bench/load.py --service text  --count 100

  # Image only — fixed seed produces byte-identical PNGs across all jobs;
  # the script verifies their hashes match (proves SD pipeline lock under load).
  python bench/load.py --service image --count 50 --seed 42 --steps 25

  # Image only — incrementing seed: each job is reproducible but distinct.
  python bench/load.py --service image --count 50 --seed-incr 1000

Submits N jobs concurrently to /<service>/jobs, polls /jobs/{id} until each
finishes, records per-job timing, prints a summary, and writes a CSV.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import os
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

BASE_URL = os.getenv("OHGRT_BASE_URL", "http://localhost:8000")


def auth_headers(args) -> dict:
    key = (getattr(args, "api_key", None) or "").strip() or os.getenv("OHGRT_API_KEY", "").strip()
    return {"X-API-Key": key} if key else {}

PATHS = {"image": "/image/jobs", "voice": "/voice/jobs", "text": "/text/jobs"}


def build_payload(service: str, idx: int, args: argparse.Namespace) -> dict:
    if service == "image":
        body: dict = {
            "prompt": f"a serene landscape with mountains and a lake, sample {idx}",
            "steps": args.steps,
            "guidance_scale": 7.5,
            "width": args.width,
            "height": args.height,
        }
        if args.seed is not None:
            body["prompt"] = "a serene landscape with mountains and a lake"  # constant prompt for byte-stable output
            body["seed"] = args.seed
        elif args.seed_incr is not None:
            body["seed"] = args.seed_incr + idx
        return body
    if service == "voice":
        return {"text": f"Benchmark sample number {idx}, the quick brown fox."}
    if service == "text":
        return {"message": f"Reply with just: ok-{idx}"}
    raise ValueError(service)


@dataclass
class JobRecord:
    idx: int
    job_id: str = ""
    submitted_at: float = 0.0
    completed_at: float = 0.0
    status: str = "pending"
    error: str = ""

    @property
    def latency_s(self) -> float:
        if self.completed_at and self.submitted_at:
            return self.completed_at - self.submitted_at
        return float("nan")


async def submit(
    client: httpx.AsyncClient,
    service: str,
    idx: int,
    rec: JobRecord,
    sem: asyncio.Semaphore,
    args: argparse.Namespace,
):
    async with sem:
        rec.submitted_at = time.monotonic()
        try:
            r = await client.post(
                f"{BASE_URL}{PATHS[service]}",
                json=build_payload(service, idx, args),
                headers=auth_headers(args),
                timeout=30,
            )
            r.raise_for_status()
            rec.job_id = r.json()["job_id"]
            rec.status = "submitted"
        except Exception as e:
            rec.status = "submit_failed"
            rec.error = str(e)


async def poll(client: httpx.AsyncClient, rec: JobRecord, poll_interval: float, headers: dict):
    if rec.status != "submitted":
        return
    while True:
        try:
            r = await client.get(f"{BASE_URL}/jobs/{rec.job_id}", headers=headers, timeout=10)
            data = r.json()
            s = data.get("status")
            if s == "complete":
                rec.completed_at = time.monotonic()
                rec.status = "complete"
                return
            if s == "failed":
                rec.completed_at = time.monotonic()
                rec.status = "failed"
                rec.error = data.get("error", "")
                return
        except Exception as e:
            rec.error = f"poll: {e}"
        await asyncio.sleep(poll_interval)


def percentiles(values: list[float], ps=(0.5, 0.9, 0.95, 0.99)) -> dict[str, float]:
    if not values:
        return {f"p{int(p*100)}": float("nan") for p in ps}
    s = sorted(values)
    out = {}
    for p in ps:
        # linear interpolation, similar to numpy.percentile
        k = (len(s) - 1) * p
        f = int(k)
        c = min(f + 1, len(s) - 1)
        out[f"p{int(p*100)}"] = s[f] + (s[c] - s[f]) * (k - f)
    return out


def fmt(v: float) -> str:
    return f"{v:.2f}" if v == v else "—"


async def run(args: argparse.Namespace):
    service, count, concurrency = args.service, args.count, args.concurrency
    print(f"# benchmark: {service}  N={count}  concurrency={concurrency}")
    print(f"# base_url={BASE_URL}")
    if service == "image":
        seed_mode = (
            f"fixed seed={args.seed}" if args.seed is not None
            else f"incrementing seed={args.seed_incr}+i" if args.seed_incr is not None
            else "no seed (random)"
        )
        print(f"# image params: {args.width}x{args.height}, {args.steps} steps, {seed_mode}")
    sem = asyncio.Semaphore(concurrency)
    records = [JobRecord(idx=i) for i in range(count)]
    csv_out = args.csv

    async with httpx.AsyncClient() as client:
        t0 = time.monotonic()

        await asyncio.gather(*[submit(client, service, i, records[i], sem, args) for i in range(count)])
        t_submitted = time.monotonic()

        n_submitted = sum(1 for r in records if r.status == "submitted")
        print(f"submitted {n_submitted}/{count} in {t_submitted - t0:.2f}s")

        headers = auth_headers(args)
        await asyncio.gather(*[poll(client, r, args.poll_interval, headers) for r in records if r.status == "submitted"])
        t_done = time.monotonic()

    completed  = [r for r in records if r.status == "complete"]
    failed     = [r for r in records if r.status == "failed"]
    submit_fail= [r for r in records if r.status == "submit_failed"]

    latencies = [r.latency_s for r in completed]

    elapsed_total = t_done - t0
    elapsed_processing = t_done - t_submitted

    pct = percentiles(latencies)

    print()
    print("== summary ==")
    print(f"completed       : {len(completed)} / {count}")
    print(f"submit_failed   : {len(submit_fail)}")
    print(f"job_failed      : {len(failed)}")
    print(f"total wall time : {elapsed_total:.2f}s")
    print(f"after submission: {elapsed_processing:.2f}s")
    print(f"throughput      : {len(completed) / elapsed_total:.2f} jobs/s   ({60*len(completed)/elapsed_total:.1f} jobs/min)")
    if latencies:
        print(f"latency mean    : {statistics.mean(latencies):.2f}s")
        print(f"latency stdev   : {statistics.stdev(latencies) if len(latencies)>1 else 0:.2f}s")
        print(f"latency min     : {min(latencies):.2f}s")
        print(f"latency p50/p90 : {pct['p50']:.2f}s / {pct['p90']:.2f}s")
        print(f"latency p95/p99 : {pct['p95']:.2f}s / {pct['p99']:.2f}s")
        print(f"latency max     : {max(latencies):.2f}s")

    # Hash verification: with fixed seed, every job should yield byte-identical PNG.
    # Mismatch ⇒ pipeline state leaked between concurrent calls (i.e. SD lock broken).
    if service == "image" and args.seed is not None and completed:
        print()
        print("== seed verification (fixed seed -> bytes must match) ==")
        headers = auth_headers(args)
        async with httpx.AsyncClient() as client:
            hashes: dict[str, list[int]] = {}
            for r in completed:
                resp = await client.get(f"{BASE_URL}/files/{r.job_id}.png", headers=headers, timeout=30)
                h = hashlib.sha256(resp.content).hexdigest()
                hashes.setdefault(h, []).append(r.idx)
        if len(hashes) == 1:
            h, idxs = next(iter(hashes.items()))
            print(f"PASS: all {len(idxs)} outputs identical (sha256={h[:16]}...)")
        else:
            print(f"FAIL: {len(hashes)} distinct hashes across {len(completed)} jobs:")
            for h, idxs in sorted(hashes.items(), key=lambda kv: -len(kv[1])):
                preview = ", ".join(str(x) for x in idxs[:6]) + (" ..." if len(idxs) > 6 else "")
                print(f"  {h[:16]}...  x{len(idxs)}  idx={preview}")

    if csv_out:
        csv_out.parent.mkdir(parents=True, exist_ok=True)
        with csv_out.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["idx", "job_id", "status", "submit_t", "complete_t", "latency_s", "error"])
            t_ref = min((r.submitted_at for r in records if r.submitted_at), default=0)
            for r in records:
                w.writerow([
                    r.idx, r.job_id, r.status,
                    f"{r.submitted_at - t_ref:.3f}" if r.submitted_at else "",
                    f"{r.completed_at - t_ref:.3f}" if r.completed_at else "",
                    fmt(r.latency_s),
                    r.error,
                ])
        print(f"\nwrote {csv_out}")

    return {
        "service": service,
        "count": count,
        "concurrency": concurrency,
        "completed": len(completed),
        "failed": len(failed) + len(submit_fail),
        "elapsed_total_s": elapsed_total,
        "throughput_per_min": 60 * len(completed) / elapsed_total if elapsed_total else 0,
        "latency": {
            "mean": statistics.mean(latencies) if latencies else 0,
            "min": min(latencies) if latencies else 0,
            "max": max(latencies) if latencies else 0,
            **pct,
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--service", required=True, choices=["image", "voice", "text"])
    p.add_argument("--count", type=int, default=100)
    p.add_argument("--concurrency", type=int, default=100)
    p.add_argument("--poll-interval", type=float, default=0.5)
    p.add_argument("--csv", type=Path, default=None)
    p.add_argument("--api-key", default=None,
                   help="X-API-Key header value. Falls back to OHGRT_API_KEY env var.")

    g = p.add_argument_group("image only")
    g.add_argument("--steps", type=int, default=20)
    g.add_argument("--width", type=int, default=512)
    g.add_argument("--height", type=int, default=512)
    seed = g.add_mutually_exclusive_group()
    seed.add_argument("--seed", type=int, default=None,
                      help="Fixed seed; same value for every job. Result PNGs must be byte-identical (verified).")
    seed.add_argument("--seed-incr", type=int, default=None, dest="seed_incr",
                      help="Per-job seed = N + idx. Each job is reproducible but distinct.")

    args = p.parse_args()

    if args.csv is None:
        suffix = f"_seed{args.seed}" if args.seed is not None else f"_seedincr{args.seed_incr}" if args.seed_incr is not None else ""
        args.csv = Path(__file__).parent / "results" / f"{args.service}_n{args.count}{suffix}.csv"

    summary = asyncio.run(run(args))
    if summary["completed"] != args.count:
        sys.exit(1)


if __name__ == "__main__":
    main()
