# Long-task / async job handling

This is the part most likely to bite you in production, so the answer is here in detail. The TL;DR is in the [README](../README.md#how-long-running-tasks-are-handled).

## Two endpoint flavors per service

| Style | Path examples | When to use |
|---|---|---|
| **Sync** | `POST /image/generate`, `POST /voice/tts`, `POST /text/chat` | Short tasks. Returns the binary or JSON inline. Simple to call, but the client must hold the connection open for the entire generation. |
| **Async** | `POST /image/jobs`, `POST /voice/jobs`, `POST /text/jobs` | Anything slow or anything you want to survive a flaky network. Returns `{job_id}` instantly; client polls `GET /jobs/{job_id}` and downloads via `GET /files/{name}` once `status == "complete"`. |

Both flavors share the same upstream services and the same model state — the queue is **only** for connection management and durability, not load balancing the GPU.

## What "long-running" means here

| Operation | Typical wall time on RTX 5050 |
|---|---|
| Voice (Kokoro, ~10 words) | 1–2 s |
| Text (Llama 3.2 3B, no tools) | 1–3 s |
| Text (with tool call → tool → model again) | 5–15 s |
| Image (SD 1.5, 20 steps, fp16) | 8–25 s |
| Image (SD 1.5, 50 steps) | 25–60 s |
| First request after container boot | +5–30 s for model load |

Anything below ~5 s is fine sync. Above that, async is safer because clients (browsers, mobile, retries-by-default HTTP libs) start dropping the connection.

## How the async path works

```
POST /image/jobs                        Worker loop (separate container)
   │                                          │
   │ payload validated by pydantic            │ blpop the queue (blocking pull from Redis)
   ▼                                          ▼
unified_api.routers.image.generate_async ─────► unified_worker:image_job
   │                                          │
   │ jobs.enqueue(pool, "image_job", payload) │ httpx POST → img_to_text_api
   │   ↳ uuid → Redis arq:queue:default       │ PNG bytes back
   │                                          │ storage.save(f"{job_id}.png", data)
   ▼                                          ▼
{"job_id":"…","status_url":"/jobs/…"}        Redis arq:result:{job_id}
                                              ↳ {kind, content_type, file_url, size}
```

Implementation references:
- `unified_api/app/jobs.py:18` — `enqueue()` generates the UUID and forwards to Arq with `_job_id=`
- `unified_api/app/jobs.py:25` — `status()` wraps `arq.jobs.Job(...).status()` and `.result()`
- `unified_api/app/worker.py` — the three job functions and `WorkerSettings`

## Job status states

`GET /jobs/{job_id}` returns one of:

| `status` | Meaning |
|---|---|
| `queued` | In Redis, no worker has picked it up yet |
| `deferred` | Scheduled for later (we don't use scheduling, so you shouldn't see this) |
| `in_progress` | A worker has it; clock is running |
| `complete` | Worker returned a value; `result` is included in the response |
| `failed` | Worker raised. `error` field has the exception string |
| `not_found` | Either never existed or was evicted past `keep_result` |

Workers also publish `result` for `complete` jobs — for image/voice that's `{kind, content_type, file_url, filename, size}`; for text it's `{kind: "json", data: {...}}`.

## Timeouts at every layer

This is the part that's easy to get wrong. Each hop has its own clock and the **shortest one wins**.

| Hop | Setting | Default | File |
|---|---|---|---|
| Client → unified_api | client's HTTP timeout | client-controlled | — |
| unified_api → upstream (sync) | httpx timeout | 600 s (image), 300 s (voice/text) | `unified_api/app/clients.py` |
| Job execution | Arq `job_timeout` | 600 s | `unified_api/app/worker.py:36` |
| Result retention | Arq `keep_result` | 3600 s (1 hour) | `unified_api/app/worker.py:37` |
| Worker concurrency | Arq `max_jobs` | 4 per worker | `unified_api/app/worker.py:38` |

Tuning recipe:
- Cranking up SD steps → bump `JOB_TIMEOUT` env var (the gateway and worker both read it; restart needed).
- Need clients to fetch results an hour later → bump `keep_result` in `worker.py` and rebuild the worker image.

## Concurrency

A single `unified_worker` container processes up to **`max_jobs = 4`** jobs concurrently (asyncio coroutines, not OS threads). Each job is mostly I/O-bound from the worker's perspective — the heavy lifting happens inside the model service container.

But the model services themselves are **single-replica** and process requests serially. So if you queue four image jobs, the worker will fire all four `httpx` POSTs to `img_to_text_api`, but the SD pipeline behind it processes them one at a time. The wall-clock benefit comes from voice + image + text being able to run truly in parallel (different model containers, different CUDA contexts).

To process more jobs in parallel:

```powershell
docker compose up -d --scale unified-worker=4
```

This gives you 4 worker containers × 4 concurrent jobs each = 16 in-flight jobs. The bottleneck is then the model services, not the queue.

## Failure handling — what happens when…

| Scenario | Result |
|---|---|
| Upstream model returns 5xx | `httpx.HTTPStatusError` raised → job marked `failed`, error in `result` |
| Upstream times out | `httpx.ReadTimeout` → job marked `failed` |
| Worker crashes mid-job | Arq's default retry kicks in (max attempts default = 5). On final failure, job is `failed`. |
| Redis goes down | Gateway's `enqueue` call raises 5xx; worker reconnects on Redis recovery. |
| Job timeout exceeded | Worker cancels the asyncio task; job is `failed` with timeout error. |
| Worker container restarted | In-progress jobs are reclaimed by Arq's job reservation system; a fresh worker re-runs them. |

There is no automatic backoff between retries beyond Arq's defaults — if your upstream is reliably broken, retries will burn through quickly.

## What we explicitly don't do (yet)

These are deliberate omissions, not oversights:

- **No webhooks / push notifications** — clients must poll `/jobs/{id}`. Arq supports custom on-complete hooks if you want to add this.
- **No job cancellation endpoint** — `Job.abort()` exists in Arq but isn't surfaced.
- **No backpressure / queue length limit** — the queue can grow unbounded.
- **No output cleanup** — files in the `outputs` volume accumulate forever. Run a cron, or `docker compose down -v` periodically. (Adding TTL-based cleanup would mean tracking creation time alongside `keep_result`.)
- **No per-user auth / rate limit** — anyone who can hit `:8000` can submit jobs. Put a reverse proxy with auth in front for anything beyond local use.
- **No streaming results** — even though SD and Ollama support intermediate-step streaming, we collect the full output and return it once. Streaming is incompatible with the job-result-in-Redis model anyway.

## Sync timeout strategy

Sync endpoints don't go through the queue. Their reliability depends entirely on the client and the network keeping the connection open. The gateway uses generous `httpx` timeouts (300 s for voice/text, 600 s for image) so the gateway side won't be the one to hang up first; the practical limit is whatever timeout the client library defaults to.

If you find yourself raising client timeouts past ~30 s, that's the signal to switch to the async endpoints — the queue gives you durable, restartable, observable execution for free.

## Worth knowing

- **`/files/{name}` is the only durable handle.** The job's `result.file_url` may disappear when `keep_result` lapses, but the file in `/outputs` stays until you delete it or the volume is removed. Save the `file_url` somewhere if you need long retention.
- **Job IDs are UUIDs we generate.** They're not Arq's internal id — we pass them via `_job_id=` so we can round-trip them as filenames.
- **Results in Redis are pickled.** Don't try to inspect them by hand with `redis-cli get`.
