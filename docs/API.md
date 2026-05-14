# API reference

Base URL: `http://localhost:8100` (the unified gateway).

The three model services are also reachable directly on `:8001`/`:8002`/`:8003` for debugging — production callers should always go through `:8100`.

Interactive docs: **http://localhost:8100/docs** (Swagger UI from FastAPI).

## Conventions

- All bodies are `application/json` unless noted.
- Sync endpoints either stream binary back (image/voice) or return JSON (text).
- Async endpoints all return `{"job_id": str, "status_url": "/jobs/{job_id}"}` immediately.
- Errors follow FastAPI defaults: 422 on body validation, 404 on missing resources, 502 when an upstream model service fails.

## Authentication

When `API_KEY` is set on the gateway (default in this repo), every work-doing endpoint requires:

```
X-API-Key: <your key>
```

| Endpoint | Auth |
|---|---|
| `GET /`, `GET /health`, `GET /docs`, `GET /openapi.json` | open |
| `POST /image/*`, `POST /voice/*`, `POST /text/*`, `GET /jobs/{id}`, `GET /files/{name}` | **requires `X-API-Key`** |

Wrong or missing key returns `401 {"detail":"invalid or missing X-API-Key"}`.

Set or rotate the key in `.env`; see [README.md → Authentication](../README.md#authentication).

## Rate limiting

Protected endpoints are rate-limited per **client IP** to `RATE_LIMIT_PER_MINUTE` requests per 60-second window (default 60). Going over returns:

```
HTTP/1.1 429 Too Many Requests
Retry-After: <seconds>
{"detail":"Too Many Requests"}
```

Disable for benchmarks with `RATE_LIMIT_PER_MINUTE=0`. See [README.md → Rate limiting](../README.md#rate-limiting).

---

## Health & meta

### `GET /`

Lists all endpoints and the upstream URLs the gateway is configured against.

```json
{
  "status": "running",
  "endpoints": {
    "image_sync":   "POST /image/generate",
    "image_async":  "POST /image/jobs",
    "voice_sync":   "POST /voice/tts",
    "voice_async":  "POST /voice/jobs",
    "text_sync":    "POST /text/chat",
    "text_async":   "POST /text/jobs",
    "job_status":   "GET /jobs/{job_id}",
    "file_download":"GET /files/{filename}"
  },
  "upstream": { "image": "...", "voice": "...", "text": "..." }
}
```

### `GET /health`

Probes each upstream's `/` endpoint with a 5 s timeout and reports back. Used to confirm the GPU is bound, the device is `cuda`, and the chosen model loaded.

```json
{
  "image": { "ok": true,  "info": { "device": "cuda", "dtype": "torch.float16", "gpu": "..." } },
  "voice": { "ok": true,  "info": { "device": "cuda", "gpu": "..." } },
  "text":  { "ok": true,  "info": { "status": "running" } }
}
```

If `ok` is `false`, the gateway can't reach that upstream — check `docker compose ps` and the relevant container's logs.

---

## Image (Stable Diffusion 1.5)

### `POST /image/generate` (sync)

Generates an image and streams the PNG back. Uses the DPMSolverMultistep scheduler (sharper detail in fewer steps than the default PNDM).

```jsonc
// request body
{
  "prompt": "a cat astronaut on the moon",     // required
  "negative_prompt": "blurry, low quality",    // optional; server has a sensible default. Send "" to disable.
  "steps": 25,                                  // optional, default 25, range 1-100
  "guidance_scale": 7.5,                        // optional, default 7.5, range 1.0-20.0
  "width": 512,                                 // optional, default 512, range 256-768
  "height": 512,                                // optional, default 512, range 256-768
  "seed": 42                                    // optional, omit for random; same seed + same params = identical output
}
```

> Higher `width`/`height` and more `steps` cost more time and VRAM. 512×512 at 20 steps is ~2 s on the RTX 5070 Ti; 768×768 at 40 steps is ~10 s. See [BENCHMARK.md](BENCHMARK.md) for measured numbers.

Response: `200 OK`, `Content-Type: image/png`, body is the PNG bytes.

Errors:
- `422` — body validation (e.g. missing `prompt`)
- `502` — upstream image service errored or timed out

### `POST /image/jobs` (async)

Same body as above. Enqueues the work and returns immediately.

```json
{ "job_id": "8d3f77b2…", "status_url": "/jobs/8d3f77b2…" }
```

When complete, `GET /jobs/{job_id}` includes:

```json
{
  "status": "complete",
  "result": {
    "kind": "binary",
    "content_type": "image/png",
    "file_url": "/files/8d3f77b2….png",
    "filename": "8d3f77b2….png",
    "size": 397504
  }
}
```

---

## Voice (Kokoro TTS)

### `POST /voice/tts` (sync)

Synthesizes a WAV file and streams it back.

```jsonc
{
  "text": "Hello world",   // required
  "voice": "af_heart",      // optional. Examples: af_heart, af_bella, am_adam, bf_emma. See Kokoro voice catalog.
  "speed": 1.0,             // optional, default 1.0, range 0.5-2.0
  "lang_code": "a"          // optional. 'a'=US-English (default), 'b'=UK, 'e'=Spanish, 'j'=Japanese, 'z'=Mandarin, etc.
}
```

Response: `200 OK`, `Content-Type: audio/wav`, 24 kHz mono.

> First call to a non-default `lang_code` lazy-loads the pipeline (~5 s extra); subsequent calls are cached.

> **Watch out:** unescaped `"` in the text breaks the JSON parser before it ever reaches Kokoro. Use `\"` for inline quotes.

### `POST /voice/jobs` (async)

Same body as above. Returns `{job_id, status_url}`. On `complete`, `result` follows the same `binary` shape as image jobs but with `content_type: "audio/wav"` and a `.wav` filename.

---

## Text (LangGraph + Ollama)

### `POST /text/chat` (sync)

Sends a single user message into a LangGraph state machine. A system prompt is injected automatically (see `langgraph_ollama_api/app/graph.py:8`) so the model answers concisely.

```jsonc
{ "message": "What is Redis?" }   // required
```

Response:

```json
{ "response": "Redis is an in-memory data store...", "tool_used": false }
```

`tool_used` is `true` only if the model invoked a bound tool during the turn.

> **Tool binding is opt-in.** The graph defines `get_current_time` but does **not** bind it by default — both Llama 3.1 / 3.2 over-trigger generic tools, returning the time even for unrelated questions. To enable tools, set `ENABLE_TOOLS=true` on the `langgraph-ollama-api` service in `docker-compose.yml` and restart that container. Add tools you actually want at `langgraph_ollama_api/app/tools.py:1`.

> **Model swap:** the upstream model is env-driven via `OLLAMA_MODEL` (default `llama3.2:3b`). Pull the model on the host first with `ollama pull <name>`, then `OLLAMA_MODEL=<name> docker compose up -d --no-deps langgraph-ollama-api`. No rebuild needed.

### `POST /text/jobs` (async)

Same body as above. On `complete`, `result` is:

```json
{
  "kind": "json",
  "data": { "response": "...", "tool_used": false }
}
```

There's no file to download for text jobs — everything you need is inline.

---

## Jobs

### `GET /jobs/{job_id}`

Looks up status (and result if available) in Redis.

```jsonc
{
  "job_id": "8d3f77b2…",
  "status": "queued | in_progress | complete | failed | not_found | deferred",
  "result": { ... }   // only present when status == "complete"
  "error":  "..."     // only present when status == "failed"
}
```

`not_found` means either the id was never enqueued or it was evicted past `keep_result` (default 1 hour after completion).

See [JOBS.md](JOBS.md) for status semantics and timing.

### `GET /files/{filename}`

Streams a file from the `outputs` volume. Filenames are validated against the volume root (no path traversal).

Response:
- `200 OK` — file bytes with the `Content-Type` guessed from the extension
- `404 Not Found` — file isn't in the volume

The `filename` is exactly what shows up in a job's `result.filename` (typically `{job_id}.png` or `{job_id}.wav`). Files persist after `keep_result` lapses; the only thing that goes away is the job record in Redis.
