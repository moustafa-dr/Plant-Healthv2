# Phase 1 — Inspection Report & Phase 2 — Technical Plan

## Phase 1: Inspection findings

### Workspace
- The current workspace was **empty** (0 entries) before this task. There is no existing backend code to preserve or overwrite. The backend is therefore created under a new `backend/` folder, leaving room for the Flutter app to live alongside it later.

### Flutter reference — `hit1363/multi_crop_disease_detector_app`
- Flutter app, Material 3, `provider` state management. Screens: splash, home, camera, result,
  history, statistics, browse diseases, settings, about.
- Disease detection is **fully on-device**: `MLService` (`lib/services/ml_service_io.dart`) runs an
  EfficientNetB0 TFLite model (`assets/models/efficientnet_b0_20261121_130717.tflite`,
  224×224 raw 0–255 input, graph-baked normalization) and returns top-3 predictions.
- Labels: 67 classes in `Crop___Disease` format across 16 crops, plus a final `Invalid` class
  (`assets/labels/labels.txt`).
- Scan history is stored locally in SQLite (`ScanRecord`: `disease_name`, `disease_id`,
  `confidence` 0–1, `crop_name`, `timestamp`, image path/bytes).
- Disease/treatment explanations already exist offline from bundled JSON
  (`assets/data/disease_info.json`, `treatment_info.json`) via `DiseaseInfo`, localized with
  an `_en` fallback.
- App languages (`LanguageService`): **English (`en`), Bangla (`bn`), Urdu (`ur`)**.
- **No HTTP client dependency exists yet** (`pubspec.yaml` has no `http`/`dio`) and there is no
  existing API layer. The online assistant must be *added* by the Flutter team later —
  this backend task only defines the contract (see `docs/FLUTTER_INTEGRATION.md`).

### Model-training reference — `hit1363/An-Efficient-Multi-Crop-Leaf-Disease-Detection-System`
- Training/benchmarking repository only (dataset preparation, Keras training configs,
  quantization, notebooks). **No backend/API code.** The deployed artifact is the
  EfficientNetB0 float32 TFLite model consumed by the Flutter app.
- Conclusion: the backend must not retrain, re-host, or replace this model; inference stays
  on-device (per task constraints).

### Figma design
- The Figma URL (`ai-mobil-app`) could not be read programmatically (the page is a JavaScript
  shell with no accessible content and no Figma API token was provided). Backend-relevant
  features were instead derived from the Flutter screens/results flow, which mirror the design:
  scan → result (crop, disease, confidence) → disease details/treatment → history/statistics.
  The assistant integrates at the result screen ("ask about this result") and as a general
  agricultural chat. This limitation is recorded here rather than guessed around.

## Phase 2: Technical plan

### Architecture (implemented)
```
backend/
├── app/
│   ├── main.py                  # app factory, lifespan, CORS, exception handlers
│   ├── core/
│   │   ├── config.py            # Pydantic settings (.env)
│   │   ├── logging.py           # centralized logging setup
│   │   ├── exceptions.py        # AppError hierarchy + client-safe messages
│   │   └── middleware.py        # rate limiting + request-size limit (pure ASGI)
│   ├── api/v1/
│   │   ├── router.py
│   │   └── endpoints/           # health.py, assistant.py
│   ├── schemas/                 # health.py, assistant.py, common.py (error envelope)
│   ├── services/
│   │   ├── assistant_service.py # prompt building, language, provider call
│   │   ├── health_service.py    # dependency checks (never calls the AI provider)
│   │   └── ai_provider/         # base ABC, mock, OpenAI-compatible, factory
│   └── utils/language.py        # en/ar/bn/ur detection
├── tests/
├── docs/                        # FLUTTER_INTEGRATION.md, this report
├── .env.example
├── requirements.txt / requirements-dev.txt
└── README.md
```

### API endpoints (versioned under `/api/v1`)
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Overall status (200 even when degraded; body shows `degraded`) |
| GET | `/api/v1/health/ready` | Readiness (503 if a required configured dependency is down) |
| GET | `/api/v1/health/live` | Liveness only (process up) |
| POST | `/api/v1/assistant/chat` | AI assistant (context-aware, en/ar/bn/ur) |
| GET | `/docs`, `/openapi.json` | Swagger / OpenAPI (provided by FastAPI) |

### AI provider strategy
- Provider-independent `AIProvider` abstraction; routes/services never know which provider runs.
- Default `AI_PROVIDER=mock`: a deterministic, context-aware local provider for development/tests
  (no credentials, no internet).
- `AI_PROVIDER=openai_compatible`: any OpenAI-compatible chat-completions endpoint
  (OpenAI, OpenRouter, Groq, Ollama `/v1`, …) configured purely by env vars
  (`AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`). If no key is set it falls back to the mock provider.
- Provider failures (timeout / rate-limit / auth / downtime / malformed) are mapped to
  client-safe error codes; internal details and keys never reach the client.

### Dependencies
Runtime: `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`.
Dev/tests: `pytest` (using FastAPI's `TestClient`, no network or real credentials needed).

### Risks & mitigations
- **No authentication** (per spec: not required by the existing project): mitigated by strict
  input validation, per-IP rate limiting on the assistant endpoint, request-size limits, and
  keeping the architecture auth-ready (a dependency on the assistant router can be added later).
- **Provider cost/abuse**: rate limit + configurable timeouts/tokens; keys stay server-side.
- **Chemical-treatment advice safety**: the assistant system prompt requires general,
  label/regulation-based guidance and directing users to local experts; the mock provider
  follows the same policy.
- **Single-instance in-memory rate limiter**: documented limitation; swap for Redis only if the
  backend is ever scaled horizontally.
- **Figma unreadable**: noted above; revisit if a Figma token/export is provided.
