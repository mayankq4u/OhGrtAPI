"""
Pipeline stress test: 20 image + 20 voice + 20 text jobs submitted concurrently.
All 60 jobs run simultaneously. Every output is downloaded and verified
(PNG magic bytes, WAV RIFF header, text response non-empty).
Outputs saved to _test_outputs/stress/.

Usage:
  python bench/stress_pipeline.py
"""
from __future__ import annotations
import asyncio, hashlib, os, struct, sys, time
from dataclasses import dataclass, field
from pathlib import Path
import httpx

BASE_URL  = os.getenv("OHGRT_BASE_URL", "http://localhost:8100")
API_KEY   = os.getenv("OHGRT_API_KEY", "")
HEADERS   = {"X-API-Key": API_KEY} if API_KEY else {}
OUT_DIR   = Path(__file__).parent.parent / "_test_outputs" / "stress"

# ── Payloads ──────────────────────────────────────────────────────────────────

IMAGE_PROMPTS = [
    ("lion",        "a majestic lion on a savanna at golden sunset, photorealistic"),
    ("city",        "a futuristic cyberpunk city skyline with neon reflections in rain"),
    ("cabin",       "a cozy log cabin surrounded by snow-covered pine trees"),
    ("reef",        "an underwater coral reef with tropical fish, vivid colors"),
    ("airship",     "a steampunk airship floating over Victorian London"),
    ("blossom",     "a Japanese cherry blossom garden in full bloom, spring morning"),
    ("oasis",       "a desert oasis with palm trees reflecting in still water at dusk"),
    ("knight",      "a medieval knight in full plate armor standing in a forest"),
    ("nebula",      "a colorful galaxy nebula with purple, blue and gold star clouds"),
    ("waterfall",   "a dramatic waterfall in a lush tropical rainforest"),
    ("fox",         "a red fox sitting in a pile of autumn leaves, close up"),
    ("lighthouse",  "a lighthouse on rocky cliffs during a fierce ocean storm"),
    ("market",      "a bustling street market in Marrakech, colorful spices and fabrics"),
    ("pyramid",     "ancient Egyptian pyramids at golden hour with long shadows"),
    ("village",     "a Swiss alpine village with snow-capped mountain peaks behind"),
    ("locomotive",  "a vintage steam locomotive crossing a mountain bridge at dusk"),
    ("anglerfish",  "a deep sea anglerfish glowing in the dark abyss, eerie"),
    ("castle",      "a fantasy castle floating on clouds above the clouds"),
    ("bamboo",      "a bamboo forest path with morning mist and soft sunlight"),
    ("wolf",        "a lone wolf howling at a full moon on a hilltop, dramatic sky"),
]

VOICE_TEXTS = [
    ("fox",         "The quick brown fox jumps over the lazy dog.",                   "af_heart", 1.0,  None),
    ("tech",        "Technology is transforming the way we live and work every day.", "af_bella", 1.0,  None),
    ("ai",          "Artificial intelligence is opening new frontiers in science.",    "af_heart", 0.9,  None),
    ("sunset",      "The sunset painted the sky in shades of orange and pink.",       "am_adam",  1.0,  None),
    ("coffee",      "Coffee is the fuel that powers most of the world's great ideas.","af_bella", 1.1,  None),
    ("journey",     "A journey of a thousand miles begins with a single step.",       "af_heart", 1.0,  None),
    ("ocean",       "The ocean holds more secrets than we have yet discovered.",      "am_adam",  0.85, None),
    ("music",       "Music has the power to heal the soul and lift the spirit.",      "af_heart", 1.0,  "b"),
    ("space",       "Space exploration represents humanity's greatest adventure.",    "af_bella", 1.2,  None),
    ("books",       "Reading books opens doors to worlds beyond imagination.",        "af_heart", 1.0,  None),
    ("mountains",   "The mountains stand silent as witnesses to centuries of change.","am_adam",  0.9,  None),
    ("rain",        "Rain falling on leaves creates nature's own symphony.",          "af_heart", 1.0,  None),
    ("kindness",    "Kindness costs nothing but means everything to those who receive it.", "af_bella", 1.0, None),
    ("cloud",       "Every cloud has a silver lining if you look closely enough.",    "af_heart", 1.1,  None),
    ("stars",       "The stars remind us how vast and beautiful the universe truly is.", "am_adam", 0.8, None),
    ("time",        "Time flies like an arrow. Fruit flies like a banana.",           "af_heart", 1.0,  None),
    ("innovation",  "Innovation is the engine that drives human progress forward.",   "af_bella", 1.0,  None),
    ("smile",       "A smile is the universal language of kindness.",                 "af_heart", 1.3,  None),
    ("wealth",      "The greatest wealth is to live content with little.",            "am_adam",  0.9,  None),
    ("dreams",      "Dreams are the seeds of tomorrow's greatest achievements.",      "af_heart", 1.0,  "b"),
]

TEXT_MESSAGES = [
    ("ml",          "What is machine learning? Answer in 2 sentences."),
    ("redis",       "What is Redis used for? Answer in 2 sentences."),
    ("rest_graph",  "What is the difference between REST and GraphQL? 2 sentences."),
    ("cuda",        "How does CUDA accelerate GPU computing? 2 sentences."),
    ("docker",      "What is a Docker container? 2 sentences."),
    ("async",       "What is asynchronous programming? 2 sentences."),
    ("neural",      "What is a neural network? 2 sentences."),
    ("tls",         "How does TLS encryption work? 2 sentences."),
    ("cap",         "What is the CAP theorem? 2 sentences."),
    ("webhook",     "What is a webhook? 2 sentences."),
    ("sql_nosql",   "Difference between SQL and NoSQL? 2 sentences."),
    ("cdn",         "How does a CDN work? 2 sentences."),
    ("queue",       "What is a message queue? 2 sentences."),
    ("k8s",         "What does Kubernetes do? 2 sentences."),
    ("ratelimit",   "What is rate limiting and why is it important? 2 sentences."),
    ("imgcomp",     "How does image compression work? 2 sentences."),
    ("restapi",     "What is a REST API? 2 sentences."),
    ("ws",          "What are WebSockets? 2 sentences."),
    ("proc_thread", "Difference between a process and a thread? 2 sentences."),
    ("audio_synth", "How does audio synthesis work? 2 sentences."),
]

# ── Job record ────────────────────────────────────────────────────────────────

@dataclass
class Job:
    kind: str          # image | voice | text
    name: str          # short slug
    payload: dict
    job_id: str = ""
    submit_t: float = 0.0
    complete_t: float = 0.0
    status: str = "pending"
    error: str = ""
    file_path: Path | None = None
    verify_ok: bool = False
    verify_note: str = ""
    file_bytes: int = 0

    @property
    def latency(self) -> float:
        return self.complete_t - self.submit_t if self.complete_t else float("nan")


# ── Submit ────────────────────────────────────────────────────────────────────

async def submit_all(client: httpx.AsyncClient, jobs_list: list[Job]):
    PATHS = {"image": "/image/jobs", "voice": "/voice/jobs", "text": "/text/jobs"}

    async def submit_one(j: Job):
        j.submit_t = time.monotonic()
        try:
            r = await client.post(f"{BASE_URL}{PATHS[j.kind]}", json=j.payload,
                                  headers=HEADERS, timeout=30)
            r.raise_for_status()
            j.job_id = r.json()["job_id"]
            j.status = "submitted"
        except Exception as e:
            j.status = "submit_failed"
            j.error = str(e)

    await asyncio.gather(*[submit_one(j) for j in jobs_list])


# ── Poll ──────────────────────────────────────────────────────────────────────

async def poll_all(client: httpx.AsyncClient, jobs_list: list[Job], timeout: float = 300.0):
    async def poll_one(j: Job):
        if j.status != "submitted":
            return
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                r = await client.get(f"{BASE_URL}/jobs/{j.job_id}", headers=HEADERS, timeout=10)
                data = r.json()
                s = data.get("status")
                if s == "complete":
                    j.complete_t = time.monotonic()
                    j.status = "complete"
                    j._result = data.get("result", {})
                    return
                if s == "failed":
                    j.complete_t = time.monotonic()
                    j.status = "failed"
                    j.error = data.get("error", "unknown")
                    return
            except Exception as e:
                j.error = f"poll: {e}"
            await asyncio.sleep(1.0)
        j.status = "timeout"

    await asyncio.gather(*[poll_one(j) for j in jobs_list])


# ── Download + verify ─────────────────────────────────────────────────────────

def verify_png(data: bytes, name: str) -> tuple[bool, str]:
    if len(data) < 8:
        return False, f"too small ({len(data)} bytes)"
    if data[:4] != b'\x89PNG':
        return False, f"bad magic: {data[:4].hex()}"
    if len(data) < 2048:
        return False, f"suspiciously small PNG ({len(data)} bytes)"
    return True, f"{len(data):,} bytes, sha256={hashlib.sha256(data).hexdigest()[:12]}"


def verify_wav(data: bytes, name: str) -> tuple[bool, str]:
    if len(data) < 44:
        return False, f"too small ({len(data)} bytes)"
    if data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        return False, f"bad RIFF/WAVE header: {data[:12].hex()}"
    reported_size = struct.unpack_from('<I', data, 4)[0]
    if len(data) < 1024:
        return False, f"suspiciously small WAV ({len(data)} bytes)"
    return True, f"{len(data):,} bytes, RIFF size={reported_size}, sha256={hashlib.sha256(data).hexdigest()[:12]}"


def verify_text_result(result: dict, name: str) -> tuple[bool, str]:
    if result.get("kind") != "json":
        return False, f"unexpected kind: {result.get('kind')}"
    data = result.get("data", {})
    resp = data.get("response", "")
    if not resp or len(resp) < 10:
        return False, f"response too short: {repr(resp)}"
    return True, f"{len(resp)} chars: {resp[:80].replace(chr(10), ' ')}"


async def download_and_verify(client: httpx.AsyncClient, jobs_list: list[Job]):
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    async def process_one(j: Job):
        if j.status != "complete":
            return
        result = getattr(j, "_result", {})

        if j.kind in ("image", "voice"):
            fname = result.get("filename", "")
            if not fname:
                j.verify_ok = False
                j.verify_note = "no filename in result"
                return
            try:
                r = await client.get(f"{BASE_URL}/files/{fname}", headers=HEADERS, timeout=60)
                r.raise_for_status()
                data = r.content
                j.file_bytes = len(data)
                out_path = OUT_DIR / f"{j.kind}_{j.name}_{fname}"
                out_path.write_bytes(data)
                j.file_path = out_path
                if j.kind == "image":
                    j.verify_ok, j.verify_note = verify_png(data, j.name)
                else:
                    j.verify_ok, j.verify_note = verify_wav(data, j.name)
            except Exception as e:
                j.verify_ok = False
                j.verify_note = f"download error: {e}"

        elif j.kind == "text":
            j.verify_ok, j.verify_note = verify_text_result(result, j.name)
            if j.verify_ok:
                txt_path = OUT_DIR / f"text_{j.name}.txt"
                txt_path.write_text(result["data"]["response"], encoding="utf-8")
                j.file_path = txt_path

    await asyncio.gather(*[process_one(j) for j in jobs_list])


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    # Build job list
    jobs_list: list[Job] = []

    for name, prompt in IMAGE_PROMPTS:
        jobs_list.append(Job("image", name, {
            "prompt": prompt, "steps": 15,
            "width": 512, "height": 512,
        }))

    for name, text, voice, speed, lang in VOICE_TEXTS:
        payload: dict = {"text": text, "voice": voice, "speed": speed}
        if lang:
            payload["lang_code"] = lang
        jobs_list.append(Job("voice", name, payload))

    for name, message in TEXT_MESSAGES:
        jobs_list.append(Job("text", name, {"message": message}))

    total = len(jobs_list)
    n_img  = sum(1 for j in jobs_list if j.kind == "image")
    n_voc  = sum(1 for j in jobs_list if j.kind == "voice")
    n_txt  = sum(1 for j in jobs_list if j.kind == "text")
    print(f"Submitting {total} jobs: {n_img} image + {n_voc} voice + {n_txt} text")
    print(f"Output dir: {OUT_DIR}\n")

    async with httpx.AsyncClient(timeout=httpx.Timeout(300)) as client:
        # Submit all at once
        t0 = time.monotonic()
        await submit_all(client, jobs_list)
        t_sub = time.monotonic()
        n_sub = sum(1 for j in jobs_list if j.status == "submitted")
        n_sub_fail = sum(1 for j in jobs_list if j.status == "submit_failed")
        print(f"Submitted {n_sub}/{total} in {t_sub - t0:.2f}s  ({n_sub_fail} submit failures)")

        if n_sub_fail:
            for j in jobs_list:
                if j.status == "submit_failed":
                    print(f"  SUBMIT FAIL [{j.kind}/{j.name}]: {j.error}")

        # Poll all concurrently
        print("Polling all jobs (this is the slow part for image)...")
        await poll_all(client, jobs_list, timeout=300)
        t_done = time.monotonic()

        # Download + verify
        print("Downloading and verifying outputs...")
        await download_and_verify(client, jobs_list)

    wall = t_done - t0
    completed  = [j for j in jobs_list if j.status == "complete"]
    failed     = [j for j in jobs_list if j.status == "failed"]
    timed_out  = [j for j in jobs_list if j.status == "timeout"]
    verified   = [j for j in completed if j.verify_ok]
    verify_fail= [j for j in completed if not j.verify_ok]

    # Per-kind breakdown
    print("\n" + "=" * 62)
    print("PIPELINE STRESS TEST RESULTS")
    print("=" * 62)

    for kind in ("image", "voice", "text"):
        kj = [j for j in jobs_list if j.kind == kind]
        kc = [j for j in kj if j.status == "complete"]
        kv = [j for j in kc if j.verify_ok]
        lats = [j.latency for j in kc]
        print(f"\n[{kind.upper()}]  {len(kv)}/{len(kj)} complete+verified", end="")
        if failed_k := [j for j in kj if j.status == "failed"]:
            print(f"  {len(failed_k)} failed", end="")
        print()
        if lats:
            lats_s = sorted(lats)
            p50 = lats_s[len(lats_s)//2]
            p90 = lats_s[int(len(lats_s)*0.9)]
            import statistics
            print(f"  latency  mean={statistics.mean(lats):.1f}s  min={min(lats):.1f}s  "
                  f"p50={p50:.1f}s  p90={p90:.1f}s  max={max(lats):.1f}s")
        for j in kj:
            icon = "OK  " if j.verify_ok else ("FAIL" if j.status == "complete" else j.status.upper()[:4])
            lat_str = f"{j.latency:.1f}s" if j.latency == j.latency else "   -"
            size_str = f"{j.file_bytes:>8,}b" if j.file_bytes else "        -"
            note = j.verify_note if j.verify_ok else (j.error or j.verify_note)
            print(f"  [{icon}] {j.name:<14} lat={lat_str}  {size_str}  {note[:70]}")

    print("\n" + "=" * 62)
    print(f"TOTAL  {len(verified)}/{total} passed full pipeline verification")
    print(f"  complete   : {len(completed)}")
    print(f"  verified   : {len(verified)}")
    print(f"  verify fail: {len(verify_fail)}")
    print(f"  job failed : {len(failed)}")
    print(f"  timed out  : {len(timed_out)}")
    print(f"  wall time  : {wall:.1f}s")
    print(f"  outputs in : {OUT_DIR}")

    if verify_fail:
        print("\nVerification failures:")
        for j in verify_fail:
            print(f"  {j.kind}/{j.name}: {j.verify_note}")
    if failed:
        print("\nJob failures:")
        for j in failed:
            print(f"  {j.kind}/{j.name}: {j.error}")

    return len(failed) + len(timed_out) + len(verify_fail)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
