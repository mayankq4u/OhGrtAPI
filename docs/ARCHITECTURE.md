# Architecture

## Container topology

```
              ┌────────────────────────────────────────────────────────────────┐
              │                       Docker network                           │
              │                                                                │
host:8100 ───▶│  unified_api  ──┬─ http://img-to-text-api:8000  (8001 on host) │
              │                 ├─ http://kokoro-tts-api:8000   (8002 on host) │
              │                 ├─ http://langgraph-ollama-api:8000 (8003 …)   │
              │                 └─ redis://redis:6379                          │
              │                                                                │
              │  unified_worker ─── same upstreams ─── redis://redis:6379      │
              │                                                                │
              │  ohgrt_redis (queue + result store)                            │
              │                                                                │
              │  Volumes: hf_cache, redis_data, outputs                        │
              └────────────────────────────────────────────────────────────────┘
                                            │
                                            └── extra_hosts: host.docker.internal
                                                              ↳ host's Ollama (11434)
```

All inter-service URLs use Docker Compose service names as DNS. The host port mappings (`8001`/`8002`/`8003`) exist for direct testing of an individual model service and aren't used by the gateway.

## Components

### `unified_api` — FastAPI gateway
Sole public entry point. Three routers (`image`, `voice`, `text`) plus a `jobs` router for status and file download. On startup creates a single `arq.connections.ArqRedis` pool (lifespan-managed); each request reuses it. No model code lives here — it just proxies.

Files: `unified_api/app/`
- `main.py` — app construction, lifespan, router includes, `/`, `/health`
- `routers/image.py`, `voice.py`, `text.py` — sync and async pairs per service
- `routers/jobs.py` — `GET /jobs/{id}`, `GET /files/{name}` with path-traversal guard
- `clients.py` — thin async `httpx` wrappers per upstream, with per-call timeouts
- `jobs.py` — `enqueue()` / `status()` helpers using `arq.jobs.Job`
- `storage.py` — write into the outputs volume, validate filenames on read

### `unified_worker` — Arq worker
Same Docker image as the gateway, started with `arq app.worker.WorkerSettings`. Picks tasks off Redis and HTTP-calls the same upstream services the gateway uses. Saves binary results into the shared `outputs` volume; returns a small JSON dict with `file_url` (for image/voice) or `data` (for text). The worker does not load any models itself.

Files: `unified_api/app/worker.py`
- `image_job(ctx, payload, job_id)` — POSTs to image API, writes `{job_id}.png`
- `voice_job(ctx, payload, job_id)` — POSTs to voice API, writes `{job_id}.wav`
- `text_job(ctx, payload, job_id)` — POSTs to text API, returns JSON inline
- `WorkerSettings` — `job_timeout=600`, `keep_result=3600`, `max_jobs=4`

### `ohgrt_redis` — Redis 7
Job queue and result store. Persistence enabled via the `redis_data` volume (default `appendonly` off, but data survives container recreation in practice). Not exposed on the host — accessible only on the Docker network.

### Three model services
Existed before the unified layer; left mostly untouched.

- `img_to_text_api/` — Stable Diffusion 1.5 in fp16 on CUDA. PyTorch installed from the cu128 index so Blackwell (sm_120) GPUs work.
- `kokoro-tts-api/` — Kokoro TTS. CUDA when available, otherwise CPU. System deps include `espeak-ng`, `libsndfile1`, `ffmpeg`.
- `langgraph_ollama_api/` — LangGraph state machine (`agent → tools → END`) bound to a tool-capable Ollama model. URL and model name are env-driven (`OLLAMA_BASE_URL`, `OLLAMA_MODEL`); container reaches the host Ollama via `host.docker.internal`.

## Data flow

### Sync request — image example

```
client ──POST /image/generate──▶ unified_api
                                      │ async httpx POST
                                      ▼
                                 img_to_text_api  (model already in VRAM)
                                      │ PNG bytes
                                      ▼
client ◀──── StreamingResponse ── unified_api
```

Total wall time ≈ generation time + ~50 ms gateway overhead.

### Async request — image example

```
client ──POST /image/jobs──────▶ unified_api
                                      │ enqueue_job("image_job", payload, _job_id=uuid)
                                      ▼
client ◀──── {"job_id":"…"} ──── unified_api  (returns in <50 ms)

                                 redis     ◀── unified_worker polls
                                              │
                                              │ httpx POST → img_to_text_api → PNG
                                              │ write /outputs/{uuid}.png
                                              ▼
                                 redis (result: {kind, file_url, size})

client ──GET /jobs/{id}────────▶ unified_api ──Job(id).status()──▶ redis
client ──GET /files/{id}.png──▶ unified_api ──read /outputs────▶ FileResponse
```

The polling client and the worker are completely decoupled. The worker can crash mid-job (the job is then retried by Arq based on its retry policy — currently default, see `WorkerSettings`).

## State

| State | Lives in | Lifetime |
|---|---|---|
| Job queue | Redis (`arq:queue:*`) | Until consumed |
| Job results (JSON metadata) | Redis (`arq:result:*`) | `keep_result = 3600 s` |
| Binary outputs (PNG/WAV) | `outputs` Docker volume | Until volume removed |
| HuggingFace model weights | `hf_cache` Docker volume | Until volume removed |
| Redis AOF/RDB | `redis_data` Docker volume | Until volume removed |

Removing volumes (`docker compose down -v`) wipes everything: queued jobs, completed job records, generated files, and downloaded model weights. The first start after that triggers a model re-download.

## Configuration surface

All gateway/worker config flows through env vars (see `unified_api/app/config.py`):

| Var | Default | Used by |
|---|---|---|
| `IMAGE_API_URL` | `http://img-to-text-api:8000` | `clients.call_image` |
| `VOICE_API_URL` | `http://kokoro-tts-api:8000` | `clients.call_voice` |
| `TEXT_API_URL` | `http://langgraph-ollama-api:8000` | `clients.call_text` |
| `REDIS_HOST` | `redis` | Arq pool, worker |
| `REDIS_PORT` | `6379` | Arq pool, worker |
| `OUTPUTS_DIR` | `/outputs` | `storage.save`, `storage.path_for` |
| `JOB_TIMEOUT` | `600` (sec) | `WorkerSettings.job_timeout` |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | `langgraph_ollama_api/app/config.py` |
| `OLLAMA_MODEL` | `llama3.2:3b` | `langgraph_ollama_api/app/config.py` |

## Why a gateway + worker instead of one monolithic process?

Three reasons:

1. **VRAM isolation.** Stable Diffusion alone holds ~3 GB of fp16 weights; Kokoro another GB. If they shared a process, one OOM kills both. Separate containers means an OOM in SD doesn't take down voice synthesis.
2. **Independent scaling.** The worker has zero model state — you can scale it (`--scale unified-worker=N`) without spinning up additional GPU contexts. The model services stay as one replica each.
3. **Re-use the existing services.** They were already working and tested. Wrapping them with a gateway + worker is additive; nothing in the model containers had to change.
