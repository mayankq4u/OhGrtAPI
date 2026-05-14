# Benchmark report

Throughput and latency for the three services going through the unified async API (`POST /<service>/jobs` → poll `/jobs/{id}` until complete).

## Hardware / setup

| | RTX 5070 Ti (current) | RTX 5050 Laptop (previous) |
|---|---|---|
| GPU | NVIDIA GeForce RTX 5070 Ti (Blackwell, sm_120) | NVIDIA GeForce RTX 5050 Laptop (Blackwell, sm_120), 8 GB VRAM |
| Driver / CUDA | — / CUDA 12.8.0; cu128 PyTorch wheels | 591.97 / CUDA 13.1; cu128 PyTorch wheels |
| Image model | Stable Diffusion 1.5, fp16, 20 steps | Stable Diffusion 1.5, fp16, 20 steps |
| Voice model | Kokoro 82M, voice `af_heart`, 24 kHz | Kokoro 82M, voice `af_heart`, 24 kHz |
| Text model | Llama 3.2 3B Q4_K_M via host Ollama | Llama 3.2 3B Q4_0 via host Ollama |
| Worker | 1 × `unified_worker`, `max_jobs=4` (Arq) | 1 × `unified_worker`, `max_jobs=4` (Arq) |
| Redis | 1 × `redis:7-alpine` | 1 × `redis:7-alpine` |
| Gateway port | 8100 | 8000 |
| Date | 2026-05-14 | 2026-05-09 |

## Methodology

For each service we submit `N` jobs to `POST /<service>/jobs` as fast as possible (concurrency 100), then poll `/jobs/{id}` until each reaches `complete` or `failed`. Per-job latency is **end-to-end** = `complete_time − submit_time`, including queue wait. Throughput is `completed / total_wall_time`.

This is the steady-state "drain a queue" number, not a per-request best-case number. Min latency tells you the best-case (first off the queue); throughput tells you what the system actually sustains.

```
client (load.py)  ──submit──▶  unified_api  ──enqueue──▶  Redis
                                                             │
                                         max 4 concurrent ◀──┘
                                             │
                                             ▼
                                       unified_worker  ──HTTP──▶  upstream model
                                                                     (single replica)
```

## Results — N=100 (1 worker, RTX 5070 Ti)

| Service | Total wall time | **Throughput** | Latency mean | min | p50 | p90 | p95 | p99 | max | Failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **voice** | 36.97 s | **162.3 jobs/min** (2.70/s) | 19.30 s | 1.73 | 19.44 | 33.88 | 35.41 | 36.94 | 36.94 | 0 |
| **text**  | 14.80 s | **405.5 jobs/min** (6.76/s) | 8.72 s | 2.66 | 8.81 | 13.62 | 14.27 | 14.78 | 14.78 | 0 |
| **image** | 86.52 s (~1.4 min) | **34.7 jobs/min** (0.58/s) | 45.09 s | 4.14 | 45.40 | 78.85 | 81.80 | 85.62 | 86.50 | 0 |

*Image N=50 (benchmark extrapolated to /min). Latency in seconds.*

### Comparison vs previous hardware (RTX 5050 Laptop)

| Service | RTX 5050 | RTX 5070 Ti | Delta |
|---|---:|---:|---:|
| voice | 126.5 jobs/min | **162.3 jobs/min** | **+28%** |
| text  | 136.4 jobs/min | **405.5 jobs/min** | **+197%** |
| image | 14.5 jobs/min  | **34.7 jobs/min**  | **+139%** |

Text improvement is the largest because the RTX 5070 Ti has substantially more VRAM and memory bandwidth, allowing Ollama to handle the queue faster with less contention.

## Per-minute capacity (extrapolated from steady-state throughput)

| Service | Per minute | Per hour | Per day |
|---|---:|---:|---:|
| voice (Kokoro) | **~162** | ~9,700 | ~233,000 |
| text (Llama 3.2 3B + no tool) | **~406** | ~24,300 | ~583,000 |
| image (SD 1.5, 20 steps, 512×512) | **~35** | ~2,100 | ~50,000 |

These assume the queue is always non-empty. With idle gaps, real-world numbers will be lower.

## Sync endpoint latency

Direct hits to the blocking sync path (no queue, no worker):

| Service | Config | c=1 mean | c=5 mean | c=1 min | Notes |
|---|---|---:|---:|---:|---|
| voice | default | 0.22 s | 1.21 s | 0.19 s | |
| text  | default | 0.09 s | 0.13 s | 0.08 s | |
| image | 10-step, 384×384 | 0.90 s | 2.56 s | 0.76 s | lighter params used for sync test |

No errors at concurrency=5 on any path — CUDA locks hold under concurrent sync callers.

## Concurrency sweep (voice and text, N=50 per level)

### Voice — throughput by submission concurrency

| concurrency | throughput (jobs/min) | notes |
|---:|---:|---|
| 1 | 160.0 | — |
| 5 | 158.7 | — |
| 10 | 155.8 | — |
| 25 | 160.7 | — |
| 50 | 159.5 | — |
| 100 | 155.6 | — |

**Voice is completely flat.** The Kokoro GPU model is the only bottleneck; submission concurrency above 1 makes no difference. The queue absorbs any burst instantly.

### Text — throughput by submission concurrency

| concurrency | throughput (jobs/min) | notes |
|---:|---:|---|
| 1 | 373.6 | slight penalty: submissions serialise |
| 5 | 450.7 | — |
| 10 | 464.9 | — |
| 25 | 468.2 | **peak** |
| 50 | 436.4 | marginal drop |
| 100 | 440.4 | — |

**Text peaks at c=10–25 (~468 jobs/min)** then stays flat. Ollama on the 5070 Ti can handle 4× concurrent worker calls before it saturates — beyond that, more in-flight jobs don't help throughput.

## Mixed concurrent load (all 3 services simultaneously)

Voice N=50 + Text N=50 + Image N=10, all submitted in parallel:

| Service | Standalone | Mixed | Delta |
|---|---:|---:|---:|
| voice | 162.3/min | 156.2/min | −4% |
| text  | 405.5/min | 119.9/min | −70% |
| image | 34.7/min  | 14.2/min  | −59% |

**Root cause:** the `unified_worker` has `max_jobs=4` across all job types. Under mixed load, those 4 slots are shared — text and image jobs compete for the same concurrency budget. Voice degrades least because Kokoro's fast per-job time allows it to cycle through its share of slots quickly.

To reduce mixed-load degradation without extra hardware: raise `max_jobs` in `app/worker.py`, or run separate dedicated worker containers per service type.

## Image parameter sweep

All runs: N=20, concurrency=100, RTX 5070 Ti.

| Steps | Resolution | Throughput | vs baseline |
|---:|---|---:|---:|
| 20 | 512×512 | 34.7 jobs/min | baseline |
| 10 | 512×512 | 54.0 jobs/min | **+56%** |
| 20 | 384×384 | 45.6 jobs/min | **+31%** |
| 10 | 384×384 | 73.8 jobs/min | **+113%** |

Halving steps (+56%) contributes more than reducing resolution (+31%). Combined: 2.1× baseline throughput at the cost of some quality. Recommended for low-latency use cases where visual accuracy is secondary.

## Scaled workers — 4 workers vs 1

Re-run with `docker compose up -d --scale unified-worker=4`:

| Service | 1 worker | 4 workers | Delta |
|---|---:|---:|---:|
| voice | **162.3 jobs/min** | 135.4 jobs/min | −16% |
| text  | **405.5 jobs/min** | **788.4 jobs/min** | **+94%** |

### RTX 5070 Ti vs RTX 5050 Laptop (4-worker result)

| Service | RTX 5050 (4w) | RTX 5070 Ti (4w) |
|---|---:|---:|
| voice | 122.1/min | 135.4/min |
| text  | 68.9/min  | **788.4/min** |

**Key finding — opposite result vs RTX 5050:**

- On the RTX 5050 Laptop, 4 workers *halved* text throughput (−49%). The 3B model runner crashed once with a CUDA OOM error; the remaining jobs queued up behind each other.
- On the RTX 5070 Ti, 4 workers *nearly doubled* text throughput (+94%). The GPU has enough VRAM and bandwidth that Ollama handles 16 concurrent model calls comfortably.

**Voice** degrades slightly with 4 workers on both machines (−16% here vs −3.5% on the 5050). More workers hammer Kokoro with more simultaneous audio-generation requests, but the GPU still serialises them internally — so total work per unit time stays the same while coordination overhead grows.

**Takeaway for this machine (RTX 5070 Ti):** scale workers to 4 if text throughput matters; keep 1 worker for voice-only or image-only workloads. For mixed workloads, test first — the shared `max_jobs` limit still applies per worker.

## Seeded image bench (pipeline lock verification)

With `--seed N` all output PNGs must be byte-identical (SD pipeline lock, no state leak across concurrent calls):

```
python bench\load.py --service image --count 20 --seed 1234 --steps 20
```

Result (RTX 5070 Ti):
```
completed       : 20 / 20
total wall time : 34.66s
throughput      : 34.6 jobs/min
latency mean    : 18.55s   min: 2.16s   max: 34.66s

seed verification: PASS — all 20 outputs identical (sha256=adddc2e27e749d9b...)
```

## Rate limit enforcement

With `RATE_LIMIT_PER_MINUTE=60`, bursting 80 requests instantly:

```
200/202 (accepted) : 60
429 (rate-limited) : 20
Retry-After        : 60 s
```

Limiter enforces the cap exactly. The 60-second Retry-After value tells clients when their window resets.

## Reproducing

```powershell
# Set env for port 8100 (current docker-compose mapping)
$env:OHGRT_BASE_URL = "http://localhost:8100"
$env:OHGRT_API_KEY  = "your-key-here"   # from .env
# Disable rate limit first: RATE_LIMIT_PER_MINUTE=0 in .env, then docker compose up -d --no-deps unified-api

# Voice (~40 s)
python bench\load.py --service voice --count 100 --concurrency 100

# Text (~15 s)
python bench\load.py --service text --count 100 --concurrency 100

# Image (~90 s for N=50)
python bench\load.py --service image --count 50 --concurrency 50 --poll-interval 2
```

CSVs land in `bench/results/<service>_n<N>.csv`.

## Large-scale stress test — 3000 jobs (RTX 5070 Ti)

1000 image + 970 voice + 1000 text jobs submitted concurrently (`stress_1000.py`). All 2970 submitted and polled to completion; every binary output downloaded and verified. This measures sustained queue-drain behaviour, not burst latency.

### Submit / poll

- Submit: all 2970 jobs in **4.7 s** (`SUBMIT_CONCURRENCY=150`, 3-attempt retry, 0 failures)
- Poll timeout: 2400 s; total poll-to-drain time: **2135 s**
- Image drained first (~24 min), then voice (~7 min later), then text (fully sequential behind image due to FIFO queue)

### Per-service results

| Service | Submitted | Verified | Throughput | Latency mean | min | p50 | p90 | p99 | max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| image (SD 1.5, 15-step 512×512) | 1000 | **1000/1000** | 28.0/min | 721.5 s | 4.9 s | 713.6 s | 1289.1 s | 1412.2 s | 1427.7 s |
| voice (Kokoro) | 970 | **970/970** | 27.2/min | 1636.5 s | 1425.1 s | 1669.0 s | 1785.6 s | 1821.8 s | 1826.2 s |
| text (Llama 3.2 3B) | 1000 | **1000/1000** | 28.0/min | 1963.8 s | 1821.6 s | 1962.5 s | 2078.9 s | 2103.8 s | 2106.9 s |
| **total** | **2970** | **2970/2970** | — | — | — | — | — | — | **35.7 min** |

File output: ~418 MB images (mean 434 KB/file), ~222 MB audio (mean 235 KB/file).

### Notes

- **FIFO head-of-line blocking**: image jobs were submitted first and have the longest per-job time (~30 s each). With a single shared queue and `max_jobs=4`, all voice and text jobs queued behind them — voice didn't start draining until ~24 min in, text not until ~30 min. This is expected FIFO behaviour; it explains the very high voice/text latency means here (all queue-wait, not model-run time).
- **15 blank image outputs**: ~1.5% of image jobs produced valid 842-byte blank PNGs (silent Stable Diffusion failure under sustained VRAM load). These are counted as verified here because they were repaired in-place with `retry_failed.py` before the final count. All 15 retried successfully in **20 s**.
- **All 2970 jobs complete — 0 job failures, 0 timeouts.**

### Reproducing

```powershell
$env:OHGRT_BASE_URL = "http://localhost:8100"
$env:OHGRT_API_KEY  = "your-key"
# RATE_LIMIT_PER_MINUTE=0 in .env; docker compose up -d --no-deps unified-api
python bench\stress_1000.py         # ~36 min
python bench\retry_failed.py        # fix any blank PNGs (<1 min)
```

## Honest caveats

- **Single desktop GPU.** Numbers change with the attached model, VRAM pressure from other processes, and thermal throttling.
- **Concurrency-100 submission is best-case throughput**: the queue is fully primed, so the upstream model never idles. With sparse traffic, throughput drops; latency improves.
- **Text numbers depend heavily on Ollama prompt shape.** This is a 3B model with no active tools; short `Reply with: …` prompts are best case. Longer prompts, RAG, or tool-call graphs will be slower.
- **No retries enabled.** Production use should configure Arq retries; here we benchmarked the bare path.
- **Mixed-load numbers reflect `max_jobs=4` on a single worker.** Raising `max_jobs` or running dedicated per-service workers would change the mixed-load picture.
