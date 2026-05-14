# OhGrtAPI

Three GPU-accelerated FastAPI services (image, voice, text) behind a unified gateway with synchronous and asynchronous (queue-backed) endpoints. Built with Docker Compose, Arq, and Redis.

![Landing page at http://localhost:8100/](docs/landing.png)

> The gateway serves a self-contained landing page at `/` with live status, copy-able cURL/Python/JS snippets, and three try-it widgets (paste your `X-API-Key` once, then synthesize voice / generate images / chat directly from the page). Programmatic clients still get the JSON metadata via content negotiation.

```
client ─▶ unified-api (8100) ─┬─▶ /image  (sync)  ─▶ img_to_text_api      (Stable Diffusion 1.5, CUDA fp16)
                              ├─▶ /voice  (sync)  ─▶ kokoro-tts-api       (Kokoro TTS, CUDA)
                              ├─▶ /text   (sync)  ─▶ langgraph_ollama_api (LangGraph + Ollama)
                              ├─▶ /*/jobs (async) ─▶ Redis ─▶ unified_worker (Arq) ─▶ same upstreams
                              ├─▶ /jobs/{id}      ─▶ Redis (status + result)
                              └─▶ /files/{name}   ─▶ outputs volume
```

## Services

| Container | Image | Port | What it does |
|---|---|---|---|
| `unified_api` | FastAPI gateway | **8100** (host) | Public entry point, sync + async routing |
| `unified_worker` | Arq worker | — | Pulls jobs off Redis, calls upstreams |
| `ohgrt_redis` | redis:7-alpine | — | Job queue + result store |
| `img_to_text_api` | Stable Diffusion 1.5 | 8001 (host) | Text→image, GPU fp16 |
| `kokoro_tts_api` | Kokoro TTS | 8002 (host) | Text→speech, GPU |
| `langgraph_ollama_api` | LangGraph + Ollama | 8003 (host) | Chat + tool-calling, talks to host Ollama |

The three model services are also exposed on the host for direct access; everyday clients should hit only `:8100`.

## Requirements

- Docker Desktop with WSL2 backend
- NVIDIA GPU + driver with CUDA 12.x support (RTX 50-series / Blackwell needs the cu128 PyTorch wheels — already wired in)
- An Ollama instance reachable from Docker (defaults to `host.docker.internal:11434`) with a tool-capable model (`llama3.2:3b`, `llama3.1:8b`, `qwen2.5:7b`, …)

## Exposing to other devices on the network

The Docker port mapping `8100:8000` already binds to all interfaces, so any device on the same Wi-Fi can reach the API at:

```
http://<your-laptop-ip>:8100
```

Find your laptop's LAN IP:

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -like "192.168.*"
```

Once exposed, **always set an API key** — see the next section. Without a key, anyone on the network can submit jobs, drain VRAM, and fill the outputs volume.

## Authentication

All work-doing endpoints (`/image/*`, `/voice/*`, `/text/*`, `/jobs/{id}`, `/files/{name}`) require an `X-API-Key` header when `API_KEY` is set. Open endpoints (no key needed): `/`, `/health`, `/docs`, `/openapi.json`.

The repo's `.env` (gitignored) holds the active key:

```dotenv
API_KEY=9MZBRcWO0vbi7psxCqI6UDJAfHGj84tzeE1L5aKo
```

Compose auto-reads `.env` and passes it through to the gateway. To rotate:

```powershell
# Generate a new key
$k = -join ((48..57)+(65..90)+(97..122) | Get-Random -Count 40 | %{[char]$_})
Set-Content -Path .env -Value "API_KEY=$k"
docker compose up -d --no-deps unified-api
```

To **disable auth** (back to open mode), empty the value:

```dotenv
API_KEY=
```

Calling with the key:

```powershell
$key = "9MZBRcWO0vbi7psxCqI6UDJAfHGj84tzeE1L5aKo"
curl.exe -X POST http://localhost:8100/voice/tts `
  -H "content-type: application/json" `
  -H "X-API-Key: $key" `
  -d '{"text":"hello"}' --output hi.wav
```

The benchmark script picks up the same key from `OHGRT_API_KEY` env var (or `--api-key` flag).

## Rate limiting

Per-IP rate limit on protected endpoints, Redis-backed (via `fastapi-limiter`).

```dotenv
RATE_LIMIT_PER_MINUTE=60   # default; set to 0 to disable
```

Going over the limit returns `429 Too Many Requests` with a `Retry-After` header. Open endpoints (`/`, `/health`, `/docs`) are not rate-limited.

The default 60/min/IP is comfortable for normal use but **the 100-job benchmark will trip it**. Disable while benchmarking:

```powershell
# .env
RATE_LIMIT_PER_MINUTE=0
docker compose up -d --no-deps unified-api
# run bench
# restore to 60 when done
```

## Quick start

```powershell
# 1. From the repo root
docker compose up -d --build

# 2. Pull a tool-capable model on the host Ollama (one-time, ~2 GB)
ollama pull llama3.2:3b

# 3. Open Swagger
start http://localhost:8100/docs
```

First boot is slow: the Stable Diffusion weights (~4 GB) and Kokoro weights are downloaded into the `hf_cache` volume. Subsequent starts are fast.

Verify the stack:

```powershell
curl http://localhost:8100/health
```

Open in a browser to see the **landing page** — live status, copy-able cURL/Python/JS samples, endpoint reference:

```
http://localhost:8100/
```

Programmatic clients (curl, httpx) keep getting JSON from the same URL — content negotiation switches based on `Accept`. `GET /info` always returns the JSON.

## Usage

### Sync — block until the result is ready

```powershell
# Voice → returns WAV
curl.exe -X POST http://localhost:8100/voice/tts `
  -H "content-type: application/json" `
  -d '{"text":"hello from kokoro"}' --output hi.wav

# Image → returns PNG
curl.exe -X POST http://localhost:8100/image/generate `
  -H "content-type: application/json" `
  -d '{"prompt":"a cat astronaut","steps":20}' --output cat.png

# Text → returns JSON
curl.exe -X POST http://localhost:8100/text/chat `
  -H "content-type: application/json" `
  -d '{"message":"Reply with: hi"}'
```

### Async — submit, poll, then download

```powershell
# 1. Submit
$job = (iwr http://localhost:8100/image/jobs -Method POST `
  -ContentType application/json `
  -Body '{"prompt":"a vintage typewriter","steps":18}' -UseBasicParsing).Content | ConvertFrom-Json
$id = $job.job_id

# 2. Poll (status: queued → in_progress → complete | failed | not_found)
iwr http://localhost:8100/jobs/$id -UseBasicParsing | % Content

# 3. Once complete, download
iwr "http://localhost:8100/files/$id.png" -OutFile result.png -UseBasicParsing
```

The same pattern works for `/voice/jobs` and `/text/jobs`. Text jobs return inline JSON in `result.data` instead of a `file_url`.

## Benchmark results (RTX 5070 Ti)

Measured on NVIDIA GeForce RTX 5070 Ti, CUDA 12.8, 1 worker, `max_jobs=4`. All jobs go through the async queue (`POST /<service>/jobs` → poll `/jobs/{id}`).

| Service | Throughput | Latency mean | min | p50 | p90 |
|---|---:|---:|---:|---:|---:|
| **voice** (Kokoro 82M) | **162 jobs/min** | 19.3 s | 1.7 s | 19.4 s | 33.9 s |
| **text** (Llama 3.2 3B) | **406 jobs/min** | 8.7 s | 2.7 s | 8.8 s | 13.6 s |
| **image** (SD 1.5, 20-step 512×512) | **35 jobs/min** | 45.1 s | 4.1 s | 45.4 s | 78.9 s |

**Compared to the previous test machine (RTX 5050 Laptop):**

| Service | RTX 5050 | RTX 5070 Ti | Gain |
|---|---:|---:|---:|
| voice | 127/min | **162/min** | +28% |
| text  | 136/min | **406/min** | +197% |
| image | 15/min  | **35/min**  | +139% |

**Image parameter shortcuts** (same GPU, async queue):

| Steps | Size | Throughput | vs default |
|---:|---|---:|---:|
| 20 | 512×512 | 35/min | baseline |
| 10 | 512×512 | 54/min | +56% |
| 20 | 384×384 | 46/min | +31% |
| 10 | 384×384 | **74/min** | **+113%** |

**Worker scaling** (text only — voice is model-bound and doesn't benefit):

| Workers | Text throughput |
|---:|---:|
| 1 | 406/min |
| 4 | **788/min** (+94%) |

**Pipeline stress test** — 20 image + 20 voice + 20 text submitted simultaneously, all verified:

| Service | Jobs | Passed | Wall time |
|---|---:|---:|---:|
| image | 20 | 20/20 | 30.7 s |
| voice | 20 | 20/20 | 31.7 s |
| text  | 20 | 20/20 | 35.8 s |
| **total** | **60** | **60/60** | **35.8 s** |

**1000-job stress test** — 1000 image + 970 voice + 1000 text (2970 total), all submitted concurrently:

| Service | Submitted | Verified | Throughput | Latency mean | Wall time |
|---|---:|---:|---:|---:|---:|
| image (SD 1.5, 15-step 512×512) | 1000 | 1000/1000 | 28.0/min | 721.5 s | — |
| voice (Kokoro) | 970 | 970/970 | 27.2/min | 1636.5 s | — |
| text (Llama 3.2 3B) | 1000 | 1000/1000 | 28.0/min | 1963.8 s | — |
| **total** | **2970** | **2970/2970** | — | — | **35.7 min** |

All 15 initially blank image outputs were repaired with `retry_failed.py`. Final disk usage: ~418 MB images + ~222 MB audio.

Full numbers, concurrency sweep, and scaling analysis: [docs/BENCHMARK.md](docs/BENCHMARK.md).

## How long-running tasks are handled

Briefly: every service has a sync and an async endpoint. The sync path blocks; the async path enqueues and returns a job id immediately. **See [docs/JOBS.md](docs/JOBS.md) for the full story** — timeouts, retention, scaling, failure modes, and the trade-offs you should know about before relying on this in anger.

The 90-second version:

- **Sync** (`/voice/tts`, `/image/generate`, `/text/chat`) — gateway holds the HTTP connection open while the upstream model runs. Fine for short tasks; bad for long ones since a network blip drops the result.
- **Async** (`/voice/jobs`, `/image/jobs`, `/text/jobs`) — gateway pushes the request to Redis (Arq queue), responds with `{job_id}` in <50 ms, and a separate `unified_worker` container picks it up. Output files land in a Docker volume; JSON results are kept in Redis for one hour.
- **Workers scale horizontally**: `docker compose up -d --scale unified-worker=4` (remove `container_name: unified_worker` from compose first).
- **Failures surface as `{"status":"failed","error":"..."}`** on `GET /jobs/{id}`. No automatic retries.

## Directory layout

```
OhGrtAPI\
├── README.md                 ← you are here
├── docker-compose.yml        ← all 6 services
├── docs\
│   ├── ARCHITECTURE.md       ← components + data flow
│   ├── API.md                ← endpoint reference
│   ├── JOBS.md               ← long-task / async deep dive
│   └── BENCHMARK.md          ← measured throughput / latency (RTX 5070 Ti)
├── bench\
│   ├── load.py               ← async queue load tester (N jobs, concurrency sweep)
│   ├── stress_pipeline.py    ← 60-job full pipeline verifier (image + voice + text)
│   ├── stress_1000.py        ← 3000-job stress test (1000 image + 970 voice + 1000 text)
│   ├── retry_failed.py       ← retry blank/corrupt image outputs from stress_1000
│   ├── usecase_test.py       ← 37 end-to-end use-case tests (requires running stack)
│   ├── sync_latency.py       ← direct sync endpoint latency measurements
│   ├── ratelimit_test.py     ← rate-limit 429 enforcement check
│   └── results\              ← CSV + log output from all runs
├── unified_api\              ← FastAPI gateway + Arq worker (same image)
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app\
│       ├── main.py           ← lifespan-managed Arq pool, router include
│       ├── config.py         ← env: IMAGE/VOICE/TEXT_API_URL, REDIS_HOST, OUTPUTS_DIR
│       ├── clients.py        ← async httpx wrappers per upstream
│       ├── storage.py        ← /outputs save + path-traversal guard
│       ├── jobs.py           ← enqueue, status (uses arq.jobs.Job)
│       ├── worker.py         ← WorkerSettings (image_job, voice_job, text_job)
│       └── routers\{image,voice,text,jobs}.py
├── img_to_text_api\          ← Stable Diffusion service
├── kokoro-tts-api\           ← Kokoro TTS service
└── langgraph_ollama_api\     ← LangGraph + Ollama service
```

## Common operations

```powershell
# Tail worker activity
docker logs -f unified_worker

# Scale workers (remove container_name from docker-compose.yml first)
docker compose up -d --scale unified-worker=4

# Swap the text model without rebuilding
$env:OLLAMA_MODEL="llama3.1:8b"
docker compose up -d --no-deps langgraph-ollama-api

# Wipe everything, including saved outputs
docker compose down -v
```

## Tests

48 unit tests covering auth, storage, routers (sync + async), Pydantic validation, content negotiation, file 404, path-traversal, and auth on/off. No GPU or Redis required — upstream HTTP and the Arq pool are mocked.

```powershell
# from the repo root
pip install -r unified_api\requirements-dev.txt
cd unified_api
pytest tests\ -v
```

End-to-end use-case test (37 tests, requires running stack):

```powershell
$env:OHGRT_BASE_URL = "http://localhost:8100"
$env:OHGRT_API_KEY  = "your-key"
python bench\usecase_test.py
```

Sub-second unit test run on a laptop. Add new tests under `unified_api/tests/`.

## Running the benchmark scripts

```powershell
# Always set these first
$env:OHGRT_BASE_URL = "http://localhost:8100"
$env:OHGRT_API_KEY  = "your-key-from-.env"

# Disable rate limit for bulk runs (.env → RATE_LIMIT_PER_MINUTE=0, then restart)
docker compose up -d --no-deps unified-api

# Async queue load test
python bench\load.py --service voice --count 100
python bench\load.py --service text  --count 100
python bench\load.py --service image --count 50 --poll-interval 2

# Full pipeline stress test (60 jobs, verifies every output file)
python bench\stress_pipeline.py

# Large-scale stress test (3000 jobs: 1000 image + 970 voice + 1000 text, ~36 min)
python bench\stress_1000.py

# Retry any blank/corrupt image outputs left by stress_1000
python bench\retry_failed.py

# Sync endpoint latency
python bench\sync_latency.py

# Rate limit enforcement
python bench\ratelimit_test.py
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components, network, data flow, where state lives
- [docs/API.md](docs/API.md) — endpoint reference (paths, bodies, status codes)
- [docs/JOBS.md](docs/JOBS.md) — long-task handling, timeouts, scaling, failure modes
- [docs/BENCHMARK.md](docs/BENCHMARK.md) — measured throughput / latency (RTX 5070 Ti, full run history)
