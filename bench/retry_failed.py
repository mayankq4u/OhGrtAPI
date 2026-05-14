"""
Targeted retry for bad/blank image outputs from stress_1000.py.
Scans _test_outputs/stress_1000/ for PNGs < MIN_SIZE bytes,
resubmits each as a fresh image job with its original payload
(reconstructed from the img_XXXX index saved in the manifest),
downloads the new output, verifies it, and replaces the bad file.

Falls back to spread-sampled prompts when the manifest is absent
(first run after stress_1000.py before manifest support was added).

Usage:
  python bench/retry_failed.py
"""
from __future__ import annotations
import asyncio, hashlib, itertools, json, os, struct, sys, time
from pathlib import Path
import httpx

BASE_URL = os.getenv("OHGRT_BASE_URL", "http://localhost:8100")
API_KEY  = os.getenv("OHGRT_API_KEY", "")
HEADERS  = {"X-API-Key": API_KEY} if API_KEY else {}
OUT_DIR  = Path(__file__).parent.parent / "_test_outputs" / "stress_1000"
MANIFEST = OUT_DIR / "manifest.json"
MIN_SIZE = 2048   # bytes — anything smaller is a blank/corrupt PNG

POLL_INTERVAL = 2.0
POLL_TIMEOUT  = 300

# same subjects/styles as stress_1000.py — kept in sync
_IMG_SUBJECTS = [
    "a majestic lion", "a Bengal tiger", "an African elephant", "a lone wolf",
    "a bald eagle", "a bottlenose dolphin", "an emperor penguin", "a red fox",
    "a grizzly bear", "a great horned owl", "a fire-breathing dragon",
    "a unicorn", "a phoenix rising from flames", "a mermaid", "a samurai warrior",
    "an astronaut", "a medieval knight", "a wizard casting spells", "a sleek robot",
    "a Viking berserker", "a snow-capped mountain", "a deep ocean trench",
    "an ancient rainforest", "a vast Sahara desert", "an arctic glacier",
    "an erupting volcano", "a thundering waterfall", "a red rock canyon",
    "a tropical island", "a crystal cave", "a gothic castle", "a tall lighthouse",
    "an ancient temple", "Egyptian pyramids", "a glass skyscraper",
    "a stone cottage", "a Dutch windmill", "a suspension bridge",
    "a futuristic spaceship", "a deep-sea submarine", "a vintage steam locomotive",
    "a sailing ship", "a hot air balloon", "a black motorcycle",
    "a red racing bicycle", "a golden apple", "a blooming red rose",
    "a giant mushroom", "a glowing crystal ball", "an ancient treasure map",
]
_IMG_STYLES = [
    "photorealistic, 8k, detailed",
    "oil painting, impressionist, textured",
    "digital concept art, vibrant colors",
    "watercolor, soft edges, pastel tones",
    "pencil sketch, fine lines, shaded",
    "anime style, Studio Ghibli inspired",
    "cinematic lighting, dramatic shadows",
    "vintage photograph, sepia tone, aged",
    "neon noir, cyberpunk, rain-slicked streets",
    "pixel art, retro 16-bit style",
    "renaissance painting, chiaroscuro",
    "surrealist, dreamlike, Dali-inspired",
    "art deco, geometric, gold accents",
    "minimalist, clean lines, flat design",
    "comic book style, bold outlines, halftone",
    "hyper detailed, macro photography",
    "dark fantasy, moody atmosphere",
    "soft bokeh, golden hour light",
    "isometric 3D render, clean",
    "stained glass window, colorful fragments",
]

_ALL_COMBOS = list(itertools.product(_IMG_SUBJECTS, _IMG_STYLES))  # 1000 entries


def payload_for_index(idx: int) -> dict:
    subject, style = _ALL_COMBOS[idx % len(_ALL_COMBOS)]
    return {"prompt": f"{subject}, {style}", "steps": 15, "width": 512, "height": 512}


def _verify_png(data: bytes) -> tuple[bool, str]:
    if data[:4] != b'\x89PNG':
        return False, f"bad magic {data[:4].hex()}"
    if len(data) < MIN_SIZE:
        return False, f"too small {len(data)}b"
    return True, f"{len(data):,}b sha={hashlib.sha256(data).hexdigest()[:10]}"


async def submit_job(client: httpx.AsyncClient, payload: dict) -> str:
    for attempt in range(3):
        try:
            r = await client.post(f"{BASE_URL}/image/jobs",
                                  json=payload, headers=HEADERS, timeout=30)
            r.raise_for_status()
            return r.json()["job_id"]
        except Exception as e:
            if attempt == 2:
                raise
            await asyncio.sleep(1)
    return ""


async def poll_job(client: httpx.AsyncClient, job_id: str) -> dict:
    deadline = time.monotonic() + POLL_TIMEOUT
    while time.monotonic() < deadline:
        try:
            r = await client.get(f"{BASE_URL}/jobs/{job_id}",
                                 headers=HEADERS, timeout=10)
            data = r.json()
            if data["status"] in ("complete", "failed"):
                return data
        except Exception:
            pass
        await asyncio.sleep(POLL_INTERVAL)
    return {"status": "timeout"}


async def retry_one(client: httpx.AsyncClient, bad_path: Path,
                    payload: dict, idx: int) -> tuple[bool, str]:
    """Submit a fresh job for one bad file, replace it in-place on success."""
    try:
        job_id = await submit_job(client, payload)
        result_data = await poll_job(client, job_id)

        if result_data["status"] != "complete":
            return False, f"job {result_data['status']}"

        fname = result_data.get("result", {}).get("filename", "")
        if not fname:
            return False, "no filename in result"

        r = await client.get(f"{BASE_URL}/files/{fname}",
                             headers=HEADERS, timeout=60)
        r.raise_for_status()
        new_data = r.content

        ok, note = _verify_png(new_data)
        if not ok:
            return False, f"still bad after retry: {note}"

        # Replace in-place: keep original filename (the UUID stays the same in
        # the output dir so the overall file count doesn't change)
        bad_path.write_bytes(new_data)
        return True, f"{len(new_data):,}b sha={hashlib.sha256(new_data).hexdigest()[:10]}"

    except Exception as e:
        return False, str(e)


async def main():
    # 1. Find bad files
    bad_files = sorted(
        p for p in OUT_DIR.glob("*.png") if p.stat().st_size < MIN_SIZE
    )
    if not bad_files:
        print("No bad PNG files found — nothing to retry.")
        return 0

    print(f"Found {len(bad_files)} bad PNG(s) in {OUT_DIR}")

    # 2. Load manifest if available (maps filename -> original payload index)
    index_map: dict[str, int] = {}
    if MANIFEST.exists():
        manifest = json.loads(MANIFEST.read_text())
        index_map = {v["filename"]: v["payload_index"]
                     for v in manifest.values()
                     if "filename" in v and "payload_index" in v}
        print(f"Manifest loaded: {len(index_map)} entries")
    else:
        print("No manifest found — using spread-sampled replacement prompts")

    # 3. Assign payloads: use manifest index where available,
    #    otherwise distribute replacements evenly across the 1000-prompt space
    assignments: list[tuple[Path, dict, int]] = []
    fallback_indices = [int(i * len(_ALL_COMBOS) / len(bad_files))
                        for i in range(len(bad_files))]

    for i, bad_path in enumerate(bad_files):
        fname = bad_path.name
        if fname in index_map:
            idx = index_map[fname]
        else:
            idx = fallback_indices[i]
        payload = payload_for_index(idx)
        assignments.append((bad_path, payload, idx))
        print(f"  [{i+1:2d}] {fname[:16]}… "
              f"idx={idx:4d}  prompt: {payload['prompt'][:55]}")

    # 4. Run retries concurrently
    print(f"\nRetrying {len(assignments)} jobs...")
    t0 = time.monotonic()

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10, read=120, write=30, pool=None),
        limits=httpx.Limits(max_connections=50),
    ) as client:
        tasks = [retry_one(client, path, payload, idx)
                 for path, payload, idx in assignments]
        results = await asyncio.gather(*tasks)

    elapsed = time.monotonic() - t0
    passed = [(assignments[i][0], msg) for i, (ok, msg) in enumerate(results) if ok]
    failed = [(assignments[i][0], msg) for i, (ok, msg) in enumerate(results) if not ok]

    print(f"\n{'='*56}")
    print(f"Retry results: {len(passed)}/{len(assignments)} succeeded  ({elapsed:.1f}s)")
    for path, msg in passed:
        print(f"  [OK  ] {path.name[:16]}… -> {msg}")
    for path, msg in failed:
        print(f"  [FAIL] {path.name[:16]}… -> {msg}")

    # 5. Final verification of entire output dir
    all_pngs = list(OUT_DIR.glob("*.png"))
    still_bad = [p for p in all_pngs if p.stat().st_size < MIN_SIZE]
    print(f"\nFinal state: {len(all_pngs)} PNGs on disk, {len(still_bad)} still bad")

    return len(still_bad)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
