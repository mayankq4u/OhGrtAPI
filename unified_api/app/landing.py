"""
Self-contained HTML landing page served at GET / when the client accepts text/html.
No external runtime dependencies (no CDN, no fonts) so it works on a closed LAN.
"""

LANDING_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OhGrt Unified API</title>
<style>
  :root {
    --bg: #fafafa;
    --fg: #1a1a1a;
    --muted: #6b7280;
    --border: #e5e7eb;
    --card: #ffffff;
    --code-bg: #0f172a;
    --code-fg: #e2e8f0;
    --accent: #2563eb;
    --ok: #16a34a;
    --bad: #dc2626;
    --warn: #d97706;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; }
  body {
    background: var(--bg); color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    line-height: 1.55; font-size: 15px;
  }
  .wrap { max-width: 980px; margin: 0 auto; padding: 36px 24px 80px; }
  header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 28px; }
  h1 { font-size: 24px; margin: 0; letter-spacing: -0.01em; }
  h2 { font-size: 18px; margin: 32px 0 10px; letter-spacing: -0.01em; }
  h3 { font-size: 15px; margin: 18px 0 8px; }
  p, li { margin: 6px 0; }
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; }
  .muted { color: var(--muted); }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 10px;
    padding: 18px 22px; margin: 14px 0;
  }
  .grid3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 14px; }
  @media (max-width: 720px) { .grid3 { grid-template-columns: 1fr; } }
  .pill {
    display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px;
    background: #eef2ff; color: #3730a3; border: 1px solid #c7d2fe; font-weight: 500;
  }
  .pill.ok { background: #dcfce7; color: #166534; border-color: #86efac; }
  .pill.bad { background: #fee2e2; color: #991b1b; border-color: #fca5a5; }
  .pill.warn { background: #fef3c7; color: #92400e; border-color: #fcd34d; }
  table { width: 100%; border-collapse: collapse; font-size: 14px; margin: 8px 0; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
  th { font-weight: 600; color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }
  code { font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; font-size: 13px;
         background: #f3f4f6; padding: 1px 5px; border-radius: 4px; }
  pre {
    background: var(--code-bg); color: var(--code-fg); border-radius: 8px;
    padding: 14px 16px; margin: 8px 0; overflow-x: auto;
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
    font-size: 13px; line-height: 1.5; position: relative;
  }
  pre code { background: transparent; padding: 0; color: inherit; }
  .copy {
    position: absolute; top: 8px; right: 8px;
    background: rgba(255,255,255,0.08); color: #cbd5e1; border: 1px solid rgba(255,255,255,0.12);
    padding: 3px 8px; border-radius: 5px; font-size: 11px; cursor: pointer;
    font-family: inherit;
  }
  .copy:hover { background: rgba(255,255,255,0.15); }
  .copy.copied { background: rgba(34,197,94,0.2); color: #86efac; border-color: rgba(34,197,94,0.4); }
  .tabs { display: flex; gap: 4px; margin-bottom: 0; border-bottom: 1px solid var(--border); }
  .tab {
    padding: 6px 12px; border: 1px solid transparent; border-bottom: none;
    border-radius: 6px 6px 0 0; cursor: pointer; font-size: 13px; color: var(--muted);
    background: transparent;
  }
  .tab.active { color: var(--fg); border-color: var(--border); background: var(--card); margin-bottom: -1px; }
  .panel { display: none; }
  .panel.active { display: block; }
  .meta { display: flex; gap: 18px; flex-wrap: wrap; font-size: 13px; color: var(--muted); }
  .meta span strong { color: var(--fg); font-weight: 600; }
  .footer { margin-top: 40px; padding-top: 20px; border-top: 1px solid var(--border); color: var(--muted); font-size: 13px; }

  /* Try-it widgets */
  .try input[type=text], .try input[type=number], .try textarea {
    display: block; width: 100%; padding: 8px 10px;
    border: 1px solid var(--border); border-radius: 6px;
    font-family: inherit; font-size: 14px; line-height: 1.4;
    margin: 6px 0;
  }
  .try textarea { resize: vertical; min-height: 56px; }
  .try input:focus, .try textarea:focus { outline: 2px solid var(--accent); outline-offset: -1px; border-color: var(--accent); }
  .try .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .try .row > label { font-size: 12px; color: var(--muted); display: inline-flex; gap: 6px; align-items: center; }
  .try .row > label input { width: 70px; margin: 0; }
  .btn {
    background: var(--accent); color: white; border: none; border-radius: 6px;
    padding: 7px 14px; font-size: 13px; cursor: pointer; font-weight: 500;
  }
  .btn:hover:not(:disabled) { filter: brightness(1.07); }
  .btn:disabled { background: #94a3b8; cursor: not-allowed; }
  .btn.secondary { background: transparent; color: var(--accent); border: 1px solid var(--accent); }
  .result { margin-top: 12px; min-height: 4px; }
  .result audio, .result img { max-width: 100%; display: block; margin-top: 6px; border-radius: 6px; }
  .result img { border: 1px solid var(--border); }
  .result.err { color: var(--bad); font-size: 13px; }
  .result.muted-text { color: var(--muted); font-size: 13px; font-style: italic; }
  .result pre { white-space: pre-wrap; word-break: break-word; }
  .key-row { display: flex; gap: 8px; align-items: stretch; flex-wrap: wrap; }
  .key-row input { flex: 1; min-width: 240px; }
</style>
</head>
<body>
<div class="wrap">

  <header>
    <h1>OhGrt Unified API</h1>
    <span id="status" class="pill">checking...</span>
  </header>

  <p class="muted">
    A single endpoint front for image generation (Stable Diffusion 1.5),
    voice synthesis (Kokoro TTS), and text chat (LangGraph + Ollama).
    Sync responses for short tasks, async job queue for everything else.
  </p>

  <div class="grid3">
    <div class="card">
      <h3>Image</h3>
      <p class="muted">Stable Diffusion 1.5, GPU fp16, DPMSolverMultistep sampler.<br>
      Returns PNG. Supports <code>negative_prompt</code>, <code>seed</code>, <code>width</code>, <code>height</code>.</p>
    </div>
    <div class="card">
      <h3>Voice</h3>
      <p class="muted">Kokoro 82M, 24 kHz mono. Multiple voices and languages
      via <code>voice</code> + <code>lang_code</code>.</p>
    </div>
    <div class="card">
      <h3>Text</h3>
      <p class="muted">LangGraph state machine, Ollama-backed.
      System prompt baked in; tool binding opt-in.</p>
    </div>
  </div>

  <h2>Live status</h2>
  <div class="card">
    <div id="health" class="meta">
      <span>loading <code>GET /health</code>...</span>
    </div>
  </div>

  <h2>Try it</h2>
  <div class="card try">
    <div class="key-row">
      <input id="api-key-input" type="text" autocomplete="off" placeholder="Paste your X-API-Key here">
      <button class="btn secondary" id="save-key-btn">Save in browser</button>
      <button class="btn secondary" id="clear-key-btn">Clear</button>
    </div>
    <p class="muted" style="font-size:12px;margin:6px 0 0">Stored only in this browser's localStorage. Required for the widgets below; the page itself stays open.</p>
  </div>

  <div class="grid3 try">
    <div class="card">
      <h3>Voice</h3>
      <textarea id="try-voice-text" rows="2">Hello from the unified API.</textarea>
      <div class="row">
        <label>voice <input id="try-voice-voice" type="text" value="af_heart"></label>
        <label>speed <input id="try-voice-speed" type="number" step="0.1" min="0.5" max="2.0" value="1.0"></label>
      </div>
      <button class="btn" id="try-voice-btn">Synthesize</button>
      <div class="result" id="try-voice-result"></div>
    </div>

    <div class="card">
      <h3>Image</h3>
      <textarea id="try-image-prompt" rows="2">a cat astronaut on the moon, photorealistic</textarea>
      <div class="row">
        <label>steps <input id="try-image-steps" type="number" min="1" max="50" value="20"></label>
        <label>seed <input id="try-image-seed" type="number" placeholder="random"></label>
      </div>
      <button class="btn" id="try-image-btn">Generate</button>
      <div class="result" id="try-image-result"></div>
    </div>

    <div class="card">
      <h3>Text</h3>
      <textarea id="try-text-msg" rows="2">In one sentence, what is Redis?</textarea>
      <button class="btn" id="try-text-btn">Send</button>
      <div class="result" id="try-text-result"></div>
    </div>
  </div>

  <h2>Authentication</h2>
  <p>Every <em>work-doing</em> endpoint requires <code>X-API-Key</code>.
     Open without a key: <code>/</code>, <code>/health</code>, <code>/docs</code>, <code>/openapi.json</code>.</p>
  <pre><button class="copy" data-target="auth-curl">Copy</button><code id="auth-curl">curl -H "X-API-Key: &lt;your-api-key&gt;" %BASE%/health</code></pre>

  <h2>Rate limit</h2>
  <p><code>60</code> requests / minute / IP on protected endpoints.
     Going over returns <code>429 Too Many Requests</code> with a <code>Retry-After</code> header.
     Set <code>RATE_LIMIT_PER_MINUTE=0</code> to disable for benchmarks.</p>

  <h2>Endpoints</h2>
  <table>
    <thead><tr><th>Path</th><th>Method</th><th>Mode</th><th>Body</th><th>Returns</th></tr></thead>
    <tbody>
      <tr><td><code>/image/generate</code></td><td>POST</td><td>sync</td>
          <td><code>prompt, negative_prompt, steps, width, height, seed, guidance_scale</code></td><td><code>image/png</code></td></tr>
      <tr><td><code>/image/jobs</code></td><td>POST</td><td>async</td>
          <td>same</td><td><code>{job_id, status_url}</code></td></tr>
      <tr><td><code>/voice/tts</code></td><td>POST</td><td>sync</td>
          <td><code>text, voice, speed, lang_code</code></td><td><code>audio/wav</code></td></tr>
      <tr><td><code>/voice/jobs</code></td><td>POST</td><td>async</td>
          <td>same</td><td><code>{job_id, status_url}</code></td></tr>
      <tr><td><code>/text/chat</code></td><td>POST</td><td>sync</td>
          <td><code>message</code></td><td><code>{response, tool_used}</code></td></tr>
      <tr><td><code>/text/jobs</code></td><td>POST</td><td>async</td>
          <td>same</td><td><code>{job_id, status_url}</code></td></tr>
      <tr><td><code>/jobs/{id}</code></td><td>GET</td><td>—</td><td>—</td>
          <td><code>{status, result?}</code></td></tr>
      <tr><td><code>/files/{name}</code></td><td>GET</td><td>—</td><td>—</td><td>binary file</td></tr>
    </tbody>
  </table>
  <p class="muted">Full reference: <a href="/docs">interactive Swagger UI</a> &middot; <a href="/openapi.json">OpenAPI JSON</a></p>

  <h2>Sync — block until done</h2>
  <div class="tabs" data-tabs="sync">
    <button class="tab active" data-tab="sync-curl">cURL</button>
    <button class="tab" data-tab="sync-python">Python</button>
    <button class="tab" data-tab="sync-js">JavaScript</button>
  </div>
  <div class="panel active" data-panel="sync-curl">
<pre><button class="copy" data-target="sync-curl-code">Copy</button><code id="sync-curl-code"># Voice -> hello.wav
curl -X POST %BASE%/voice/tts \
  -H "Content-Type: application/json" \
  -H "X-API-Key: &lt;your-api-key&gt;" \
  -d '{"text":"hello world","voice":"af_heart"}' \
  --output hello.wav

# Image -> picture.png
curl -X POST %BASE%/image/generate \
  -H "Content-Type: application/json" \
  -H "X-API-Key: &lt;your-api-key&gt;" \
  -d '{"prompt":"a cat astronaut","steps":25,"seed":42}' \
  --output picture.png

# Text -> JSON
curl -X POST %BASE%/text/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: &lt;your-api-key&gt;" \
  -d '{"message":"In one sentence, what is Redis?"}'</code></pre>
  </div>
  <div class="panel" data-panel="sync-python">
<pre><button class="copy" data-target="sync-py-code">Copy</button><code id="sync-py-code">import httpx

BASE = "%BASE%"
HEADERS = {"X-API-Key": "&lt;your-api-key&gt;"}

# Voice
r = httpx.post(f"{BASE}/voice/tts", json={"text": "hello"}, headers=HEADERS, timeout=120)
open("hello.wav", "wb").write(r.content)

# Image
r = httpx.post(f"{BASE}/image/generate",
               json={"prompt": "a cat astronaut", "steps": 25, "seed": 42},
               headers=HEADERS, timeout=600)
open("picture.png", "wb").write(r.content)

# Text
r = httpx.post(f"{BASE}/text/chat",
               json={"message": "In one sentence, what is Redis?"},
               headers=HEADERS, timeout=120)
print(r.json()["response"])</code></pre>
  </div>
  <div class="panel" data-panel="sync-js">
<pre><button class="copy" data-target="sync-js-code">Copy</button><code id="sync-js-code">const BASE = "%BASE%";
const headers = {
  "Content-Type": "application/json",
  "X-API-Key": "&lt;your-api-key&gt;",
};

// Voice -> Blob
const wav = await fetch(`${BASE}/voice/tts`, {
  method: "POST", headers,
  body: JSON.stringify({ text: "hello" }),
}).then(r =&gt; r.blob());

// Image -> Blob
const png = await fetch(`${BASE}/image/generate`, {
  method: "POST", headers,
  body: JSON.stringify({ prompt: "a cat astronaut", steps: 25, seed: 42 }),
}).then(r =&gt; r.blob());

// Text -> JSON
const text = await fetch(`${BASE}/text/chat`, {
  method: "POST", headers,
  body: JSON.stringify({ message: "What is Redis?" }),
}).then(r =&gt; r.json());
console.log(text.response);</code></pre>
  </div>

  <h2>Async — submit, poll, fetch</h2>
  <p class="muted">Same payloads as sync, posted to <code>/{service}/jobs</code>.
     The gateway returns a <code>job_id</code> immediately; a separate worker container does the work
     and writes the result. Poll <code>GET /jobs/{id}</code> until <code>status === "complete"</code>,
     then download from <code>file_url</code> (image/voice) or read <code>result.data</code> (text).</p>

  <div class="tabs" data-tabs="async">
    <button class="tab active" data-tab="async-curl">cURL</button>
    <button class="tab" data-tab="async-python">Python</button>
    <button class="tab" data-tab="async-js">JavaScript</button>
  </div>
  <div class="panel active" data-panel="async-curl">
<pre><button class="copy" data-target="async-curl-code">Copy</button><code id="async-curl-code">KEY=&lt;your-api-key&gt;

# 1. submit
JOB=$(curl -s -X POST %BASE%/image/jobs \
  -H "Content-Type: application/json" -H "X-API-Key: $KEY" \
  -d '{"prompt":"a vintage typewriter","steps":25}' | jq -r .job_id)
echo "job: $JOB"

# 2. poll until complete
while true; do
  S=$(curl -s -H "X-API-Key: $KEY" %BASE%/jobs/$JOB | jq -r .status)
  echo "status: $S"; [ "$S" = "complete" ] &amp;&amp; break; sleep 1
done

# 3. download
curl -H "X-API-Key: $KEY" %BASE%/files/$JOB.png -o result.png</code></pre>
  </div>
  <div class="panel" data-panel="async-python">
<pre><button class="copy" data-target="async-py-code">Copy</button><code id="async-py-code">import httpx, time

BASE = "%BASE%"
HEADERS = {"X-API-Key": "&lt;your-api-key&gt;"}

# 1. submit
job = httpx.post(f"{BASE}/image/jobs",
                 json={"prompt": "a vintage typewriter", "steps": 25},
                 headers=HEADERS).json()
print("submitted", job["job_id"])

# 2. poll
while True:
    s = httpx.get(f"{BASE}/jobs/{job['job_id']}", headers=HEADERS).json()
    if s["status"] == "complete":
        break
    if s["status"] == "failed":
        raise RuntimeError(s.get("error"))
    time.sleep(1)

# 3. download
r = httpx.get(f"{BASE}{s['result']['file_url']}", headers=HEADERS)
open("result.png", "wb").write(r.content)</code></pre>
  </div>
  <div class="panel" data-panel="async-js">
<pre><button class="copy" data-target="async-js-code">Copy</button><code id="async-js-code">const BASE = "%BASE%";
const headers = {
  "Content-Type": "application/json",
  "X-API-Key": "&lt;your-api-key&gt;",
};

// 1. submit
const { job_id } = await fetch(`${BASE}/image/jobs`, {
  method: "POST", headers,
  body: JSON.stringify({ prompt: "a vintage typewriter", steps: 25 }),
}).then(r =&gt; r.json());

// 2. poll
let res;
while (true) {
  res = await fetch(`${BASE}/jobs/${job_id}`, { headers }).then(r =&gt; r.json());
  if (res.status === "complete") break;
  if (res.status === "failed") throw new Error(res.error);
  await new Promise(r =&gt; setTimeout(r, 1000));
}

// 3. download
const blob = await fetch(`${BASE}${res.result.file_url}`, { headers }).then(r =&gt; r.blob());</code></pre>
  </div>

  <div class="footer">
    Interactive playground: <a href="/docs">/docs</a>
    &middot; raw spec: <a href="/openapi.json">/openapi.json</a>
    &middot; programmatic info: <code>GET /</code> with <code>Accept: application/json</code>
  </div>
</div>

<script>
const $ = (sel) =&gt; document.querySelector(sel);
const $$ = (sel) =&gt; Array.from(document.querySelectorAll(sel));

// Inject the live base URL into all code samples (server-rendered placeholder %BASE%)
const BASE = window.location.origin;
$$("code").forEach(c =&gt; { c.innerHTML = c.innerHTML.replaceAll("%BASE%", BASE); });

// Tabs
$$(".tabs").forEach(group =&gt; {
  const id = group.dataset.tabs;
  group.querySelectorAll(".tab").forEach(btn =&gt; {
    btn.addEventListener("click", () =&gt; {
      group.querySelectorAll(".tab").forEach(b =&gt; b.classList.toggle("active", b === btn));
      $$(`.panel[data-panel^="${id}-"]`).forEach(p =&gt;
        p.classList.toggle("active", p.dataset.panel === btn.dataset.tab));
    });
  });
});

// Copy buttons
$$(".copy").forEach(btn =&gt; {
  btn.addEventListener("click", async () =&gt; {
    const target = document.getElementById(btn.dataset.target);
    if (!target) return;
    try {
      await navigator.clipboard.writeText(target.innerText);
      btn.textContent = "Copied";
      btn.classList.add("copied");
      setTimeout(() =&gt; { btn.textContent = "Copy"; btn.classList.remove("copied"); }, 1500);
    } catch (_) { /* ignore */ }
  });
});

// API key management
const KEY_STORAGE = "ohgrt-api-key";
const keyInput = $("#api-key-input");
keyInput.value = localStorage.getItem(KEY_STORAGE) || "";
$("#save-key-btn").addEventListener("click", () =&gt; {
  localStorage.setItem(KEY_STORAGE, keyInput.value.trim());
  flash($("#save-key-btn"), "Saved");
});
$("#clear-key-btn").addEventListener("click", () =&gt; {
  localStorage.removeItem(KEY_STORAGE);
  keyInput.value = "";
  flash($("#clear-key-btn"), "Cleared");
});
function flash(btn, text) {
  const orig = btn.textContent; btn.textContent = text;
  setTimeout(() =&gt; { btn.textContent = orig; }, 1200);
}
function getKey() {
  return (keyInput.value || localStorage.getItem(KEY_STORAGE) || "").trim();
}

// Try-it widgets
async function callJson(path, body) {
  const key = getKey();
  if (!key) throw new Error("Set your API key first");
  const r = await fetch(BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-API-Key": key },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); if (j.detail) detail = j.detail; } catch (_) {}
    throw new Error(detail);
  }
  return r;
}

function setBusy(btn, busy, busyText) {
  if (busy) { btn.dataset.orig = btn.textContent; btn.textContent = busyText; btn.disabled = true; }
  else { btn.textContent = btn.dataset.orig || btn.textContent; btn.disabled = false; }
}
function setResult(el, opts) {
  el.className = "result" + (opts.cls ? " " + opts.cls : "");
  el.innerHTML = "";
  if (opts.text) { const p = document.createElement("div"); p.textContent = opts.text; el.appendChild(p); }
  if (opts.node) el.appendChild(opts.node);
}

$("#try-voice-btn").addEventListener("click", async () =&gt; {
  const btn = $("#try-voice-btn"), out = $("#try-voice-result");
  setResult(out, { cls: "muted-text", text: "Synthesizing..." });
  setBusy(btn, true, "Working...");
  try {
    const text = $("#try-voice-text").value.trim();
    const voice = $("#try-voice-voice").value.trim() || "af_heart";
    const speed = parseFloat($("#try-voice-speed").value) || 1.0;
    const r = await callJson("/voice/tts", { text, voice, speed });
    const blob = await r.blob();
    const audio = document.createElement("audio");
    audio.controls = true; audio.src = URL.createObjectURL(blob);
    setResult(out, { node: audio });
  } catch (e) {
    setResult(out, { cls: "err", text: "Error: " + e.message });
  } finally { setBusy(btn, false); }
});

$("#try-image-btn").addEventListener("click", async () =&gt; {
  const btn = $("#try-image-btn"), out = $("#try-image-result");
  setResult(out, { cls: "muted-text", text: "Generating (can take 10-30s)..." });
  setBusy(btn, true, "Working...");
  try {
    const prompt = $("#try-image-prompt").value.trim();
    const steps = parseInt($("#try-image-steps").value, 10) || 20;
    const seedVal = $("#try-image-seed").value;
    const body = { prompt, steps };
    if (seedVal !== "") body.seed = parseInt(seedVal, 10);
    const r = await callJson("/image/generate", body);
    const blob = await r.blob();
    const img = document.createElement("img");
    img.src = URL.createObjectURL(blob); img.alt = prompt;
    setResult(out, { node: img });
  } catch (e) {
    setResult(out, { cls: "err", text: "Error: " + e.message });
  } finally { setBusy(btn, false); }
});

$("#try-text-btn").addEventListener("click", async () =&gt; {
  const btn = $("#try-text-btn"), out = $("#try-text-result");
  setResult(out, { cls: "muted-text", text: "Thinking..." });
  setBusy(btn, true, "Working...");
  try {
    const message = $("#try-text-msg").value.trim();
    const r = await callJson("/text/chat", { message });
    const j = await r.json();
    const pre = document.createElement("pre"); pre.textContent = j.response || JSON.stringify(j, null, 2);
    setResult(out, { node: pre });
  } catch (e) {
    setResult(out, { cls: "err", text: "Error: " + e.message });
  } finally { setBusy(btn, false); }
});

// Live status
async function loadHealth() {
  const badge = $("#status");
  const panel = $("#health");
  try {
    const r = await fetch(BASE + "/health");
    const j = await r.json();
    const ok = j.image?.ok &amp;&amp; j.voice?.ok &amp;&amp; j.text?.ok;
    badge.textContent = ok ? "all services up" : "degraded";
    badge.className = "pill " + (ok ? "ok" : "warn");
    panel.innerHTML = "";
    const row = (label, info) =&gt; {
      const span = document.createElement("span");
      const status = info?.ok ? "OK" : "DOWN";
      const cls = info?.ok ? "ok" : "bad";
      const detail = info?.info ? `device=${info.info.device || "?"}` : "—";
      span.innerHTML = `&lt;strong&gt;${label}&lt;/strong&gt; &lt;span class="pill ${cls}"&gt;${status}&lt;/span&gt; &lt;span class="muted"&gt;${detail}&lt;/span&gt;`;
      panel.appendChild(span);
    };
    row("image", j.image);
    row("voice", j.voice);
    row("text",  j.text);
  } catch (e) {
    badge.textContent = "unreachable";
    badge.className = "pill bad";
    panel.textContent = "Failed to reach /health: " + e.message;
  }
}
loadHealth();
setInterval(loadHealth, 30000);
</script>
</body>
</html>
"""
