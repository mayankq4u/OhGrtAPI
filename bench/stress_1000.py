"""
1000-per-service pipeline stress test.
Submits 1000 image + 1000 voice + 1000 text jobs concurrently (3000 total),
polls every job to completion, downloads and verifies every binary output,
and prints a detailed per-service pipeline health report.

Estimated wall time on RTX 5070 Ti: ~28-30 min (image is the bottleneck).
Disk usage: ~480 MB images + ~190 MB audio = ~670 MB in _test_outputs/stress_1000/

Usage:
  python bench/stress_1000.py
"""
from __future__ import annotations
import asyncio, hashlib, itertools, json, os, struct, sys, time, statistics
from dataclasses import dataclass, field
from pathlib import Path
import httpx

BASE_URL = os.getenv("OHGRT_BASE_URL", "http://localhost:8100")
API_KEY  = os.getenv("OHGRT_API_KEY", "")
HEADERS  = {"X-API-Key": API_KEY} if API_KEY else {}
OUT_DIR  = Path(__file__).parent.parent / "_test_outputs" / "stress_1000"

SUBMIT_CONCURRENCY   = 150   # simultaneous submit requests (stay under httpx pool)
POLL_CONCURRENCY     = 100   # simultaneous /jobs/{id} requests
DOWNLOAD_CONCURRENCY = 80    # simultaneous /files/{name} requests
POLL_INTERVAL        = 2.0   # seconds between re-polls per job
POLL_TIMEOUT         = 2400  # 40 min — covers worst-case image queue depth
PROGRESS_INTERVAL    = 30    # seconds between progress prints

# ── Payload generators ────────────────────────────────────────────────────────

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

_VOICE_SENTENCES = [
    "The quick brown fox jumps over the lazy dog near the old oak tree.",
    "Artificial intelligence is reshaping industries across the entire globe.",
    "Every sunrise brings a new opportunity to make a positive difference.",
    "The ocean is a vast and mysterious world full of undiscovered wonders.",
    "Technology bridges the gap between human imagination and real achievement.",
    "A single spark of creativity can ignite an entire revolution of ideas.",
    "Mountains teach us patience, strength, and the value of steady progress.",
    "Music is the universal language that connects all people across cultures.",
    "The stars above remind us that our universe is infinitely vast and beautiful.",
    "Knowledge is the most powerful tool any person can ever possess.",
    "Rain falls gently on the rooftop, creating a peaceful and calming rhythm.",
    "Innovation requires courage, persistence, and a willingness to fail forward.",
    "Time spent in nature restores the mind and rejuvenates the weary soul.",
    "Every great journey begins with the decision to take the very first step.",
    "Science reveals the hidden patterns that govern our extraordinary universe.",
    "Kindness given freely always returns to the giver in unexpected ways.",
    "Books open doorways to worlds that exist beyond the limits of experience.",
    "The rising sun paints the horizon in brilliant shades of gold and orange.",
    "Curiosity is the engine that drives every meaningful human discovery forward.",
    "Small acts of courage repeated daily build extraordinary character over time.",
    "The forest whispers ancient secrets to those who pause long enough to listen.",
    "Dreams are the blueprints of tomorrow's most remarkable achievements.",
    "History repeats itself for those who refuse to study its deepest lessons.",
    "Every problem contains within it the seed of its own perfect solution.",
    "Laughter is the shortest distance between two hearts in the entire world.",
    "The mind is like a garden: what you plant there determines what grows.",
    "Patience and persistence together can move even the most immovable mountains.",
    "Space exploration represents the boldest chapter in all of human history.",
    "A warm cup of coffee on a cold morning is one of life's simplest pleasures.",
    "The butterfly effect reminds us that every small action has lasting consequences.",
    "Great art speaks directly to the soul without needing to explain itself.",
    "The tallest trees grow from the smallest and most humble of all seeds.",
    "Rivers carve canyons not through strength alone but through endless persistence.",
    "Learning a new skill unlocks new ways of seeing the world around you.",
    "Silence can be the loudest and most powerful form of communication.",
    "The night sky is a canvas painted with ten thousand years of human stories.",
    "Every setback is a setup for an even more spectacular comeback tomorrow.",
    "Wisdom comes not from avoiding mistakes but from learning deeply from them.",
    "The greatest gift you can give another person is your full attention.",
    "Technology without ethics is a ship sailing without any compass at all.",
    "Words have the power to heal wounds that medicine cannot even reach.",
    "A sunset is nature's daily reminder that endings can be breathtakingly beautiful.",
    "The universe is under no obligation to make sense to any of us.",
    "Perseverance is not a sprint but a steady and deliberate daily marathon.",
    "Every cloud formation tells a different story about the weather above.",
    "The rhythm of waves against the shore is Earth's oldest and finest lullaby.",
    "Imagination is the only superpower that every single human being possesses.",
    "Growth requires leaving behind the comfort zones that once felt like safety.",
    "The most profound truths are often expressed in the simplest possible words.",
    "A compass always points north even when you yourself feel completely lost.",
    "Deep work produces results that shallow effort could never hope to match.",
    "The universe began with a single point smaller than a grain of sand.",
    "Empathy is the bridge that turns strangers into neighbors and friends.",
    "Excellence is not a destination you arrive at but a habit you practice daily.",
    "The humble candle does not curse the darkness; it simply chooses to shine.",
    "Collaboration amplifies individual effort into something far greater than the sum.",
    "What you do in private is the true measure of your deepest character.",
    "Even the mightiest rivers start as a single drop of falling mountain rain.",
    "The best view always comes after the hardest and longest climb up.",
    "A single good book can permanently change the trajectory of a whole life.",
    "Balance is not something found; it is something consciously created each day.",
    "The universe rewards those who dare to ask the boldest and biggest questions.",
    "Every language is a different window through which the world can be seen.",
    "Failure is not the opposite of success; it is an essential part of it.",
    "The pen and the paintbrush are mightier than any weapon ever forged.",
    "Connection is the fundamental currency of a rich and meaningful human life.",
    "What we fear most often guards the greatest treasure we seek inside.",
    "Sunlight filtering through autumn leaves is one of nature's finest paintings.",
    "A question asked with genuine curiosity opens more doors than any answer.",
    "The present moment is the only place where real life ever actually happens.",
    "Resilience is the art of rising again each time the world knocks you down.",
    "Every algorithm begins as a simple idea scribbled on the back of a napkin.",
    "The deepest ocean trenches hide creatures never yet seen by human eyes.",
    "A library is a time machine that can take you anywhere and any when.",
    "The wind carries seeds of possibility to places the tree could never walk.",
    "Gratitude transforms ordinary moments into extraordinary and lasting memories.",
    "Every invention in history was once called impossible by someone somewhere.",
    "The moon pulls the tides; great teachers pull out what is best in us.",
    "Data is the new soil from which the trees of intelligence can grow.",
    "A single well-placed word at the right moment can change everything.",
    "The architect of your future is the person you see in the mirror each morning.",
    "Quantum mechanics reveals that reality is stranger than any fiction ever written.",
    "A compass needle always knows its purpose; how well do we know ours?",
    "Every culture on Earth has looked up at the same stars and wondered why.",
    "The smallest kindness ripples outward in ways we can never fully trace.",
    "Speed is not the measure of true progress; direction and intent are.",
    "Dawn arrives not because the darkness surrendered but because light persisted.",
    "The universe has been telling its story for fourteen billion patient years.",
    "Mastery is ten thousand hours of falling and rising and falling again.",
    "A single tree gives shelter to a hundred creatures without asking anything.",
    "The edge of the map is where the most interesting territories begin.",
    "Consciousness remains the deepest mystery that science has yet to fully unlock.",
    "Every recipe is a letter written to the future from a loving past.",
    "The heart of a city beats loudest in its smallest and oldest alleyways.",
    "Truth is a compass that must be recalibrated as new knowledge arrives.",
    "Every photograph is a frozen second that refuses to be forgotten or lost.",
    "Bravery is not the absence of fear but the decision to move despite it.",
]

_VOICE_CONFIGS = [
    ("af_heart", 1.0,  None),
    ("af_bella", 0.9,  None),
    ("am_adam",  1.0,  None),
    ("af_heart", 1.1,  None),
    ("af_bella", 1.0,  "b"),
    ("am_adam",  0.85, None),
    ("af_heart", 1.2,  None),
    ("af_bella", 1.0,  None),
    ("am_adam",  0.95, None),
    ("af_heart", 1.0,  "b"),
]

_TEXT_TOPICS = [
    "machine learning", "deep learning", "neural networks", "computer vision",
    "natural language processing", "reinforcement learning", "transfer learning",
    "Docker containers", "Kubernetes", "microservices", "serverless architecture",
    "REST APIs", "GraphQL", "WebSockets", "gRPC",
    "Redis", "PostgreSQL", "MongoDB", "Cassandra",
    "TCP/IP networking", "TLS encryption", "OAuth2", "JWT tokens",
    "Git version control", "CI/CD pipelines", "DevOps practices", "SRE",
    "CUDA GPU computing", "FPGA acceleration", "edge computing", "cloud computing",
    "asymptotic complexity", "binary search trees", "hash tables", "linked lists",
    "message queues", "event-driven architecture", "CQRS pattern", "event sourcing",
    "CAP theorem", "eventual consistency", "distributed consensus", "Raft algorithm",
    "image compression", "audio codecs", "video streaming", "CDN networks",
    "rate limiting", "load balancing", "circuit breakers", "service meshes",
]

_TEXT_TEMPLATES = [
    "What is {}? Answer in 2 sentences.",
    "Explain {} to a software engineer in 2 sentences.",
    "What problem does {} solve? Answer in 2 sentences.",
    "How does {} work at a high level? 2 sentences.",
    "What are the main benefits of {}? 2 sentences.",
    "When should you use {}? 2 sentences.",
    "What is the core concept behind {}? 2 sentences.",
    "How is {} different from a typical approach? 2 sentences.",
    "Give a one-line definition of {} then one use case.",
    "What does a developer need to know about {}? 2 sentences.",
    "Why was {} invented? 2 sentences.",
    "What are the trade-offs of {}? 2 sentences.",
    "Summarize {} in plain English in 2 sentences.",
    "What does {} look like in practice? 2 sentences.",
    "What should a beginner know about {}? 2 sentences.",
    "How does {} improve system reliability? 2 sentences.",
    "What makes {} challenging to implement? 2 sentences.",
    "How does {} scale under high load? 2 sentences.",
    "What is a common misconception about {}? 2 sentences.",
    "What is the relationship between {} and performance? 2 sentences.",
]


def build_image_jobs() -> list[dict]:
    out = []
    for i, (subject, style) in enumerate(itertools.product(_IMG_SUBJECTS, _IMG_STYLES)):
        out.append({
            "name": f"img_{i:04d}",
            "payload_index": i,
            "payload": {
                "prompt": f"{subject}, {style}",
                "steps": 15,
                "width": 512,
                "height": 512,
            }
        })
    return out[:1000]


def build_voice_jobs() -> list[dict]:
    out = []
    for i, (sentence, (voice, speed, lang)) in enumerate(
            itertools.product(_VOICE_SENTENCES, _VOICE_CONFIGS)):
        payload: dict = {"text": sentence, "voice": voice, "speed": speed}
        if lang:
            payload["lang_code"] = lang
        out.append({"name": f"vox_{i:04d}", "payload": payload})
    return out[:1000]


def build_text_jobs() -> list[dict]:
    out = []
    for i, (topic, template) in enumerate(
            itertools.product(_TEXT_TOPICS, _TEXT_TEMPLATES)):
        out.append({
            "name": f"txt_{i:04d}",
            "payload": {"message": template.format(topic)},
        })
    return out[:1000]


# ── Job record ────────────────────────────────────────────────────────────────

@dataclass
class Job:
    kind: str
    name: str
    payload: dict
    job_id: str = ""
    submit_t: float = 0.0
    complete_t: float = 0.0
    status: str = "pending"
    error: str = ""
    verify_ok: bool = False
    verify_note: str = ""
    file_bytes: int = 0
    filename: str = ""
    payload_index: int | None = None
    _result: dict = field(default_factory=dict, repr=False)

    @property
    def latency(self) -> float:
        return self.complete_t - self.submit_t if self.complete_t and self.submit_t else float("nan")


# ── Submit ────────────────────────────────────────────────────────────────────

async def submit_all(client: httpx.AsyncClient, jobs: list[Job]):
    PATHS = {"image": "/image/jobs", "voice": "/voice/jobs", "text": "/text/jobs"}
    sem = asyncio.Semaphore(SUBMIT_CONCURRENCY)

    async def _one(j: Job):
        async with sem:
            j.submit_t = time.monotonic()
            for attempt in range(3):
                try:
                    r = await client.post(f"{BASE_URL}{PATHS[j.kind]}",
                                          json=j.payload, headers=HEADERS, timeout=30)
                    r.raise_for_status()
                    j.job_id = r.json()["job_id"]
                    j.status = "submitted"
                    return
                except Exception as e:
                    err = repr(e)
                    if attempt < 2:
                        await asyncio.sleep(1)
                    else:
                        j.status = "submit_failed"
                        j.error = err

    await asyncio.gather(*[_one(j) for j in jobs])


# ── Poll ──────────────────────────────────────────────────────────────────────

async def poll_all(client: httpx.AsyncClient, jobs: list[Job]):
    sem = asyncio.Semaphore(POLL_CONCURRENCY)

    async def _one(j: Job):
        if j.status != "submitted":
            return
        deadline = time.monotonic() + POLL_TIMEOUT
        while time.monotonic() < deadline:
            async with sem:
                try:
                    r = await client.get(f"{BASE_URL}/jobs/{j.job_id}",
                                         headers=HEADERS, timeout=10)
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
            await asyncio.sleep(POLL_INTERVAL)
        j.status = "timeout"

    await asyncio.gather(*[_one(j) for j in jobs])


# ── Progress reporter ─────────────────────────────────────────────────────────

async def progress_reporter(jobs: list[Job], stop: asyncio.Event):
    t0 = time.monotonic()
    while not stop.is_set():
        await asyncio.sleep(PROGRESS_INTERVAL)
        if stop.is_set():
            break
        elapsed = time.monotonic() - t0
        by_kind: dict[str, dict[str, int]] = {}
        for j in jobs:
            k = by_kind.setdefault(j.kind, {"done": 0, "total": 0, "failed": 0})
            k["total"] += 1
            if j.status in ("complete", "failed", "timeout"):
                k["done"] += 1
            if j.status in ("failed", "timeout"):
                k["failed"] += 1
        parts = []
        for kind in ("image", "voice", "text"):
            d = by_kind.get(kind, {})
            parts.append(f"{kind} {d.get('done',0)}/{d.get('total',0)}"
                         + (f"[{d.get('failed',0)} fail]" if d.get("failed") else ""))
        total_done = sum(d["done"] for d in by_kind.values())
        total_all  = sum(d["total"] for d in by_kind.values())
        print(f"  [{elapsed:5.0f}s] {total_done}/{total_all}  |  {' | '.join(parts)}")


# ── Download + verify ─────────────────────────────────────────────────────────

def _verify_png(data: bytes) -> tuple[bool, str]:
    if data[:4] != b'\x89PNG':
        return False, f"bad magic {data[:4].hex()}"
    if len(data) < 2048:
        return False, f"too small {len(data)}b"
    return True, f"{len(data):,}b sha={hashlib.sha256(data).hexdigest()[:10]}"


def _verify_wav(data: bytes) -> tuple[bool, str]:
    if len(data) < 44 or data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        return False, f"bad RIFF/WAVE header"
    if len(data) < 1024:
        return False, f"too small {len(data)}b"
    riff_sz = struct.unpack_from('<I', data, 4)[0]
    return True, f"{len(data):,}b RIFF={riff_sz}"


def _verify_text(result: dict) -> tuple[bool, str]:
    if result.get("kind") != "json":
        return False, f"kind={result.get('kind')}"
    resp = result.get("data", {}).get("response", "")
    if len(resp) < 10:
        return False, f"short response: {repr(resp)}"
    return True, f"{len(resp)}chars"


async def download_and_verify(client: httpx.AsyncClient, jobs: list[Job]):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(DOWNLOAD_CONCURRENCY)

    async def _one(j: Job):
        if j.status != "complete":
            return
        if j.kind == "text":
            j.verify_ok, j.verify_note = _verify_text(j._result)
            return
        fname = j._result.get("filename", "")
        if not fname:
            j.verify_ok, j.verify_note = False, "no filename"
            return
        j.filename = fname
        async with sem:
            try:
                r = await client.get(f"{BASE_URL}/files/{fname}",
                                     headers=HEADERS, timeout=60)
                r.raise_for_status()
                data = r.content
                j.file_bytes = len(data)
                (OUT_DIR / fname).write_bytes(data)
                if j.kind == "image":
                    j.verify_ok, j.verify_note = _verify_png(data)
                else:
                    j.verify_ok, j.verify_note = _verify_wav(data)
            except Exception as e:
                j.verify_ok, j.verify_note = False, f"download: {e}"

    await asyncio.gather(*[_one(j) for j in jobs])


# ── Reporting ─────────────────────────────────────────────────────────────────

def percentile(vals: list[float], p: float) -> float:
    if not vals:
        return float("nan")
    s = sorted(vals)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def report(jobs: list[Job], wall: float):
    total = len(jobs)
    print("\n" + "=" * 68)
    print("STRESS TEST — 1000 x IMAGE + 1000 x VOICE + 1000 x TEXT")
    print("=" * 68)

    grand_ok = grand_fail = grand_verify_fail = 0

    for kind in ("image", "voice", "text"):
        kj       = [j for j in jobs if j.kind == kind]
        complete = [j for j in kj if j.status == "complete"]
        verified = [j for j in complete if j.verify_ok]
        failed   = [j for j in kj if j.status == "failed"]
        timed    = [j for j in kj if j.status == "timeout"]
        vfail    = [j for j in complete if not j.verify_ok]
        lats     = [j.latency for j in complete]

        grand_ok         += len(verified)
        grand_fail       += len(failed) + len(timed)
        grand_verify_fail+= len(vfail)

        print(f"\n[{kind.upper()}]")
        print(f"  submitted  : {len(kj)}")
        print(f"  complete   : {len(complete)}")
        print(f"  verified   : {len(verified)}  {'OK' if len(verified)==len(kj) else 'ISSUES FOUND'}")
        if failed:  print(f"  failed     : {len(failed)}")
        if timed:   print(f"  timed out  : {len(timed)}")
        if vfail:   print(f"  verify fail: {len(vfail)}")
        if lats:
            print(f"  throughput : {len(complete)/wall*60:.1f} jobs/min")
            print(f"  latency    : mean={statistics.mean(lats):.1f}s  "
                  f"min={min(lats):.1f}s  "
                  f"p50={percentile(lats,.5):.1f}s  "
                  f"p90={percentile(lats,.9):.1f}s  "
                  f"p99={percentile(lats,.99):.1f}s  "
                  f"max={max(lats):.1f}s")
        if kind in ("image", "voice"):
            sizes = [j.file_bytes for j in verified if j.file_bytes]
            if sizes:
                print(f"  file size  : mean={statistics.mean(sizes)/1024:.0f}KB  "
                      f"min={min(sizes)/1024:.0f}KB  max={max(sizes)/1024:.0f}KB  "
                      f"total={sum(sizes)/1024/1024:.0f}MB")
        # show first 5 failures/verify-fails
        for j in (failed + timed + vfail)[:5]:
            print(f"  ! {j.name}: {j.error or j.verify_note}")

    print("\n" + "=" * 68)
    total_done = grand_ok + grand_fail + grand_verify_fail
    print(f"TOTAL  {grand_ok}/{total} fully verified")
    print(f"  complete+verified : {grand_ok}")
    print(f"  verify failures   : {grand_verify_fail}")
    print(f"  job failures      : {grand_fail}")
    print(f"  wall time         : {wall:.1f}s  ({wall/60:.1f} min)")
    print(f"  outputs saved to  : {OUT_DIR}")
    print("=" * 68)
    return grand_fail + grand_verify_fail


# ── Manifest ──────────────────────────────────────────────────────────────────

def save_manifest(jobs: list[Job]):
    manifest = {
        j.name: {
            "job_id": j.job_id,
            "filename": j.filename,
            "verify_ok": j.verify_ok,
            "verify_note": j.verify_note,
            "payload_index": j.payload_index,
            "payload": j.payload,
        }
        for j in jobs if j.kind == "image"
    }
    path = OUT_DIR / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2))
    print(f"Manifest saved: {path}  ({len(manifest)} image entries)")


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    print("Building job payloads...")
    img_specs  = build_image_jobs()
    vox_specs  = build_voice_jobs()
    txt_specs  = build_text_jobs()

    all_jobs = (
        [Job("image", s["name"], s["payload"],
             payload_index=s.get("payload_index")) for s in img_specs] +
        [Job("voice", s["name"], s["payload"]) for s in vox_specs] +
        [Job("text",  s["name"], s["payload"]) for s in txt_specs]
    )
    print(f"3000 jobs ready: {len(img_specs)} image + {len(vox_specs)} voice + {len(txt_specs)} text")
    print(f"Output dir: {OUT_DIR}\n")

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10, read=120, write=30, pool=None),
        limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
    ) as client:
        # Submit all 3000 at once
        t0 = time.monotonic()
        print("Submitting all 3000 jobs...")
        await submit_all(client, all_jobs)
        t_sub = time.monotonic()
        n_ok   = sum(1 for j in all_jobs if j.status == "submitted")
        n_fail = sum(1 for j in all_jobs if j.status == "submit_failed")
        print(f"Submitted {n_ok}/3000 in {t_sub-t0:.2f}s  ({n_fail} submit failures)")
        for j in all_jobs:
            if j.status == "submit_failed":
                print(f"  SUBMIT FAIL [{j.kind}/{j.name}]: {j.error}")

        # Poll with live progress
        print(f"\nPolling (poll_interval={POLL_INTERVAL}s, timeout={POLL_TIMEOUT}s)...")
        print("  Image est. ~28 min | Voice est. ~6 min | Text est. ~2.5 min\n")
        stop_evt = asyncio.Event()
        reporter_task = asyncio.create_task(
            progress_reporter(all_jobs, stop_evt)
        )
        await poll_all(client, all_jobs)
        stop_evt.set()
        await reporter_task
        t_polled = time.monotonic()
        print(f"\nAll polls done in {t_polled-t0:.1f}s")

        # Download + verify
        print("Downloading and verifying outputs...")
        await download_and_verify(client, all_jobs)

    save_manifest(all_jobs)
    wall = time.monotonic() - t0
    return report(all_jobs, wall)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
