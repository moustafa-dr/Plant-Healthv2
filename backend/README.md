# Plant Health — Backend

FastAPI backend that adds **online services only** to the Flutter plant-disease app:
health monitoring, a context-aware AI assistant, and optional **scan-history metadata
sync**. The existing on-device TensorFlow Lite detection (EfficientNetB0, 67 classes)
and the app's local SQLite scan history remain **unchanged and fully offline** — nothing
in this backend replaces them, and sync is offline-first (failures leave the on-device
queue intact for a later retry).

- Flutter reference: https://github.com/hit1363/multi_crop_disease_detector_app
- Model-training reference: https://github.com/hit1363/An-Efficient-Multi-Crop-Leaf-Disease-Detection-System
- Flutter integration contract: [`docs/FLUTTER_INTEGRATION.md`](docs/FLUTTER_INTEGRATION.md)
- Inspection & planning report: [`docs/INSPECTION_REPORT.md`](docs/INSPECTION_REPORT.md)
- Figma screenshots (15/15 visually inspected): [`docs/FIGMA_INSPECTION_CHECKLIST.md`](docs/FIGMA_INSPECTION_CHECKLIST.md)
- Figma-vs-backend gap analysis: [`docs/FIGMA_COMPARISON_REPORT.md`](docs/FIGMA_COMPARISON_REPORT.md)

## Project structure

```
backend/
├── app/
│   ├── main.py                  # app factory, lifespan, CORS, exception handlers
│   ├── core/                    # config, database URL helpers, exceptions, middleware
│   ├── api/v1/                  # versioned routes: health, assistant, scans
│   ├── schemas/                 # Pydantic request/response models
│   ├── services/
│   │   ├── assistant_service.py # prompt building + provider call
│   │   ├── health_service.py    # dependency checks (never calls the AI provider)
│   │   ├── scan_store.py        # SQLite scan-history store (metadata only)
│   │   ├── scan_service.py      # idempotent, device-scoped scan sync logic
│   │   └── ai_provider/         # base interface, mock, OpenAI-compatible, factory
│   └── utils/                   # language detection, input sanitization
├── deploy/                      # nginx / Caddy TLS reverse-proxy examples
├── tests/                       # pytest suite (mocked providers, no network)
├── docs/                        # Flutter integration guide + inspection reports
├── postman/                     # Postman collection + local environment
├── Dockerfile
├── docker-compose.yml           # backend + persistent SQLite volume
├── .env.example
├── requirements.txt             # runtime dependencies
├── requirements-dev.txt         # + pytest
└── README.md
```

## Quick start (local development)

Requires Python 3.10+.

```bash
cd backend
python -m venv .venv

# Windows
.\.venv\Scripts\activate
# macOS/Linux
# source .venv/bin/activate

pip install -r requirements-dev.txt
copy .env.example .env        # Windows  (macOS/Linux: cp .env.example .env)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Windows shortcut that creates `.env` if missing and starts on `0.0.0.0:8000`:

```powershell
powershell -ExecutionPolicy Bypass -File .\run_local.ps1
```

Then open:

- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json
- Health: http://127.0.0.1:8000/api/v1/health/live
- Root health aliases: http://127.0.0.1:8000/health (also `/health/live`, `/health/ready`)

No configuration is required to run: with the default `AI_PROVIDER=mock` the assistant
answers locally and deterministically, with no API key and no internet access. Synced
scan metadata is stored in SQLite at `DATABASE_URL` (default
`sqlite:///./data/plant_health.db`; parent folders are created automatically).

## Run the tests

```bash
python -m pytest
```

The suite uses FastAPI's `TestClient` and mocked providers — it needs no real
credentials and no network access.

## API reference

All endpoints are versioned under `/api/v1`. Interactive documentation is available at
`/docs`; everything below is also described in the Flutter integration guide.

### GET /api/v1/health/live — liveness

Process-only probe; never depends on external services.

```json
{"status": "ok", "service": "Plant Health Backend",
 "version": "1.0.0", "timestamp": "2026-12-08T09:47:15.279728Z"}
```

### GET /api/v1/health — overall health

HTTP 200 even when a configured dependency is down; check `status`
(`ok` / `degraded`) and the per-check `checks` object. `status` is `degraded` when the
SQLite scan store is unavailable.

```json
{
  "status": "ok",
  "service": "Plant Health Backend",
  "version": "1.0.0",
  "timestamp": "2026-12-08T09:47:15.325736Z",
  "checks": {
    "api": {"status": "ok"},
    "database": {"status": "ok", "detail": "SQLite scan store ready."},
    "ai_provider": {"status": "ok", "detail": "provider=mock"}
  }
}
```

### GET /api/v1/health/ready — readiness

Same body as `/health`, but returns **503** when the SQLite scan store is unavailable.
The AI provider's availability never affects readiness, and the check never creates a
missing database file.

### POST /api/v1/assistant/chat — AI assistant

```jsonc
// Request
{
  "message": "How can I treat early blight in tomatoes?",
  "language": "en",                    // optional: en | ar | bn | ur (auto-detected if omitted)
  "context": {                         // optional; mirrors the app's ScanRecord/Prediction
    "crop": "Tomato",
    "disease": "Early Blight",
    "disease_id": "tomato_early_blight",
    "confidence": 0.84,                // 0.0–1.0 ("Model Match Score")
    "top_predictions": [               // optional Top-3 from the Preliminary Result screen
      { "disease": "Early Blight", "confidence": 0.84 },
      { "disease": "Septoria Leaf Spot", "confidence": 0.11 },
      { "disease": "Target Spot", "confidence": 0.03 }
    ]
  },
  "conversation_history": []           // optional, max 20 turns of {role: user|assistant, content}
}
```

```jsonc
// Response (200)
{
  "success": true,
  "data": {
    "reply": "Based on the preliminary on-device visual match (confidence 84%), your Tomato may be affected by \"Early Blight\"....",
    "language": "en",
    "provider": "mock",
    "suggested_questions": [
      "What causes it?",
      "How can I prevent it?",
      "What symptoms should I look for?"
    ]
  }
}
```

Limits: message and each history turn ≤ 2000 characters; history ≤ 20 turns;
request body ≤ 256 KiB (configurable). Unknown JSON fields are rejected.

### POST /api/v1/scans/sync — sync on-device scan history (metadata only)

Upserts a batch of scan records for one opaque, app-generated device identifier.
Records are **idempotent** per `(device_id, client_scan_id)` — resending the same
`client_scan_id` updates the metadata and returns `status: "updated"` with the same
`server_id`. **Only detection metadata is accepted**; image bytes and local file paths
are rejected with `422 VALIDATION_ERROR` (`extra_forbidden`).

```jsonc
// Request (1–100 scans)
{
  "device_id": "3f2c9a1e-7b4d-4c8e-9a10-5d6e7f8a9b0c",   // 8–64 chars: [A-Za-z0-9_-]
  "scans": [
    {
      "client_scan_id": "1734343200000-4821",              // 1–80 chars: [A-Za-z0-9_.:-]
      "crop_name": "Tomato",                               // optional, ≤ 80
      "disease_name": "Tomato___Early_Blight",             // required, ≤ 160
      "disease_id": "tomato_early_blight",                 // optional, ≤ 120
      "confidence": 0.91,                                  // 0.0–1.0 (booleans rejected)
      "scanned_at": "2026-12-16T10:00:00.000Z"             // ISO-8601, 2000-01-01..2100-01-01, stored UTC
    }
  ]
}
```

```jsonc
// Response (200)
{
  "success": true,
  "data": {
    "device_id": "3f2c9a1e-7b4d-4c8e-9a10-5d6e7f8a9b0c",
    "received": 1,
    "created": 1,
    "updated": 0,
    "scans": [
      { "client_scan_id": "1734343200000-4821", "server_id": 1, "status": "created" }
    ]
  }
}
```

Limits: 1–100 scans per call; fields are strictly validated (`extra="forbid"`);
single-line strings have whitespace collapsed. Protected by the same shared per-IP
rate limit and 256 KiB size cap as the assistant endpoint.

### GET /api/v1/scans — list synced scan history for a device

Query: `device_id` (required, same pattern), `limit` (1–200, default 50), `offset`
(≥ 0, default 0). Returns one device's scans **newest `scanned_at` first** as metadata
only (`server_id`, `client_scan_id`, `crop_name`, `disease_name`, `disease_id`,
`confidence`, `scanned_at`, `received_at`) plus `total`. Read-only, not rate-limited.

When the SQLite store is unavailable, scan endpoints return `503 DATABASE_UNAVAILABLE`,
`/api/v1/health` reports `degraded`, and `/api/v1/health/ready` returns `503`.

## AI provider configuration

Providers are selected by environment variable only — no code changes, and routes never
know which provider is active. **API keys exist only on this backend; the Flutter app
must never contain a provider key.**

| Variable | Default | Meaning |
|---|---|---|
| `AI_PROVIDER` | `mock` | `mock` or `openai_compatible` |
| `AI_API_KEY` | *(unset)* | Secret key for the provider (server-side only) |
| `AI_BASE_URL` | `https://api.openai.com/v1` | API base URL |
| `AI_MODEL` | `gpt-4o-mini` | Model name |
| `AI_TIMEOUT_SECONDS` | `30` | Per-request provider timeout |
| `AI_MAX_TOKENS` | `800` | Max reply tokens |
| `AI_TEMPERATURE` | `0.3` | Sampling temperature |

**Mock provider (default):** deterministic and context-aware; answers in English,
Arabic, Bangla, or Urdu using the detection context; needs no key/network. Ideal for
local development and tests.

**OpenAI-compatible provider:** point `AI_BASE_URL`/`AI_MODEL`/`AI_API_KEY` at any
chat-completions endpoint — OpenAI, OpenRouter, Groq, a local Ollama server
(`http://localhost:11434/v1`), etc. If `AI_PROVIDER=openai_compatible` but no key is
set, the backend logs a warning and falls back to the mock provider.

Example (`.env`):

```ini
AI_PROVIDER=openai_compatible
AI_API_KEY=sk-your-real-key-here
AI_BASE_URL=https://api.openai.com/v1
AI_MODEL=gpt-4o-mini
```

Provider failures are mapped to client-safe errors (see below); provider response
bodies and credentials are never forwarded to the client.

## Configuration reference

All settings come from the environment / `.env` (see `.env.example` for the annotated
list): `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `HOST`, `PORT`, `CORS_ORIGINS`
(comma-separated; `"*"` for local dev — restrict in production), `LOG_LEVEL`,
`DATABASE_URL` (SQLite only; default `sqlite:///./data/plant_health.db`; empty/unset
normalizes to the default; non-SQLite schemes are rejected at startup), the `AI_*`
provider settings above, and the protection settings `RATE_LIMIT_REQUESTS` (default 30,
shared per IP across the assistant and scan-sync endpoints),
`RATE_LIMIT_WINDOW_SECONDS` (default 60), `MAX_REQUEST_BYTES` (default 262144), and
`TRUST_PROXY_HEADERS` (default `false`; set `true` only behind a trusted TLS reverse
proxy so rate limits key on `X-Forwarded-For`).

## Errors

Every error uses one envelope:

```json
{"success": false, "error": {"code": "AI_PROVIDER_TIMEOUT",
                              "message": "The assistant took too long to respond. Please try again."}}
```

| HTTP | Code | Meaning |
|---|---|---|
| 413 | `REQUEST_TOO_LARGE` | Body exceeds `MAX_REQUEST_BYTES` |
| 422 | `VALIDATION_ERROR` | Invalid/missing fields (`error.details[]` lists `loc`/`msg`/`type` only) |
| 429 | `RATE_LIMITED` | Per-IP rate limit exceeded on a protected endpoint (see `Retry-After` header) |
| 503 | `DATABASE_UNAVAILABLE` | SQLite scan store is temporarily unavailable (scan endpoints only) |
| 429 | `AI_PROVIDER_RATE_LIMITED` | Upstream provider rate-limited the request |
| 502 | `AI_PROVIDER_UNAVAILABLE` | Provider unreachable/down |
| 502 | `AI_PROVIDER_AUTH_FAILED` | Provider rejected credentials (details kept server-side) |
| 502 | `AI_PROVIDER_MALFORMED_RESPONSE` | Provider returned an unusable response |
| 504 | `AI_PROVIDER_TIMEOUT` | Provider exceeded `AI_TIMEOUT_SECONDS` |
| 404 / 405 | `NOT_FOUND` / `METHOD_NOT_ALLOWED` | Routing errors |
| 500 | `INTERNAL_ERROR` | Unexpected server error (generic message only) |

Clients should treat any assistant failure as "assistant unavailable" and fall back to
the app's built-in offline disease/treatment content — detection is never affected.

## Security notes

- All input is validated with Pydantic (strict schemas, length caps, unknown-field
  rejection) and sanitized (control characters stripped).
- Per-IP rate limiting and a hard request-size cap protect both POST endpoints
  (`/api/v1/assistant/chat` and `/api/v1/scans/sync`) with one shared request budget.
  Read-only `GET` routes (health, scan listing) are not rate-limited.
- Scan sync accepts metadata only: image bytes and device file paths are rejected by
  the strict schema and never stored. Records are scoped by an app-generated device id;
  there is no cross-device listing.
- No authentication is implemented (the existing project requires none); the API is
  structured so an auth dependency can be added to routers later without changing
  routes or schemas.
- Secrets come only from environment variables and are never logged or returned.
- CORS defaults allow any origin for local development (`CORS_ORIGINS=*`); set explicit
  origins in production.

## Limitations

- The rate limiter is in-memory per process (correct for a single instance; swap the
  middleware's store for Redis if ever scaled horizontally).
- Persistence is limited to synced scan-history metadata in SQLite (single instance,
  WAL mode, one connection). The app's scan history remains authoritative on-device;
  there is no auth layer, so the device id acts as an unguessable namespace rather
  than an access-control boundary.
- With the mock provider, answers are template-based guidance, not a generative model.
- The online Figma URL is JavaScript-only and could not be read programmatically;
  the 15 exported screenshots in `docs/figma-reference/` were later provided and
  visually inspected 15/15 (see `docs/FIGMA_INSPECTION_CHECKLIST.md`).

## Production (HTTPS, Docker)

The public deployment is: **Flutter app → HTTPS reverse proxy → backend container →
persistent SQLite volume + AI provider (server-side key only)**.

1. Provide a real domain with an A/AAAA record pointing at the server and open ports
   80/443. Replace `api.example.com` in `deploy/nginx.conf.example` (TLS certs) or
   `deploy/Caddyfile.example` (automatic TLS).
2. On the server (Docker + Compose plugin required):
   ```bash
   cd backend
   cp .env.example .env            # set AI_PROVIDER / AI_API_KEY / CORS_ORIGINS etc.
   docker compose up -d --build
   curl http://127.0.0.1:8000/api/v1/health/ready
   ```
   The container listens only on `127.0.0.1:${PORT:-8000}` and keeps SQLite at
   `sqlite:////data/plant_health.db` on the named volume `plant_health_data`, so synced
   scan metadata survives container recreation. `TRUST_PROXY_HEADERS=true` is set in
   Compose for the reverse proxy.
3. Put nginx or Caddy in front of `127.0.0.1:8000` and verify
   `https://api.example.com/api/v1/health`.
4. Build the Flutter release with the real HTTPS URL:
   ```bash
   flutter build apk --release --dart-define=BACKEND_BASE_URL=https://api.example.com
   ```
   For local use, the default is `http://10.0.2.2:8000` and the release allows
   cleartext `http://`; the server URL can also be changed at runtime in
   **Settings -> Backend Sync** (e.g. `http://<PC-LAN-IP>:8000`).
5. To use a real AI provider later, change `AI_PROVIDER=openai_compatible` (plus
   `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`) in the backend `.env` only and restart —
   never put provider keys in the app.

> The Docker image/Compose files and proxy examples are provided as deployment
> packaging; they were not executed in the authoring environment (Docker was absent).

## Flutter integration

See [`docs/FLUTTER_INTEGRATION.md`](docs/FLUTTER_INTEGRATION.md) for base URLs per
environment, request/response examples in English and Arabic, timeout guidance,
error handling, and a suggested (not applied) Dart client. For the complete handoff
(exact verified schemas, full EN/AR examples, Postman collection), see
[`docs/HANDOFF_FLUTTER.md`](docs/HANDOFF_FLUTTER.md) and `postman/`. The app's client
implementation lives in `app/lib/services/api_service.dart` and
`app/lib/services/scan_sync_service.dart` (scan-sync endpoints added; metadata only).
