# Plant Health Backend — Flutter Handoff Package

**Audience:** Flutter integration team · **Backend version:** 1.0.0 · **API prefix:** `/api/v1`
**Related docs:** `docs/FLUTTER_INTEGRATION.md` (contract + suggested Dart client) ·
`docs/FIGMA_INSPECTION_CHECKLIST.md` · `docs/FIGMA_COMPARISON_REPORT.md` · `postman/` (tests)

> ⚠️ **Provider status (read first):** the backend runs with `AI_PROVIDER=mock` by default.
> Responses therefore say `"provider": "mock"` and are deterministic, template-based
> guidance generated locally — **this is not a real generative-AI integration**, and no
> internet or API key is needed to develop against it. To use a real provider later,
> only the backend `.env` changes (see §10); the Flutter contract does not change.
> On-device plant detection (TFLite), diagnosis reports, disease guides, and scan
> history stay **100% local** in the app — the backend only adds the online assistant.

---

## 1. Run the backend locally (exact commands)

Prerequisites: Python 3.10+. From the repository's `backend/` folder:

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

No `.env` edits are required for local development (mock provider is the default).
Verify it is up:

```bash
curl http://127.0.0.1:8000/api/v1/health/live
```

Swagger UI: `http://127.0.0.1:8000/docs` · OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

Run the backend test suite (offline, no credentials): `python -m pytest` → **60 passed**.

## 2. Base URLs for Flutter

| Environment | Base URL |
|---|---|
| Android emulator | `http://10.0.2.2:8000` |
| iOS simulator / desktop / local web | `http://127.0.0.1:8000` |
| Physical phone (same Wi-Fi) | `http://<PC-LAN-IP>:8000` (server bound to `0.0.0.0`, as above) |
| Production | `https://<your-host>` (HTTPS required) |

The app defaults to `http://10.0.2.2:8000` and can also change the base URL at
runtime in **Settings -> Backend Sync** (stored as `backend_base_url`); the release
manifest allows cleartext `http://` for local servers. **Never embed an AI provider
API key in the app** — keys live only in the backend `.env`.

## 3. Endpoints (complete list — there are no others)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health/live` | Liveness only ("is the server process up?") — settings/status indicator |
| GET | `/api/v1/health/ready` | Readiness — 200, or 503 if a configured dependency is down |
| GET | `/api/v1/health` | Overall status + per-check detail (200 even when `degraded`) |
| POST | `/api/v1/assistant/chat` | AI Plant Assistant (the only feature the app must call) |
| GET | `/docs`, `/openapi.json` | Swagger/OpenAPI (development aids, not called by the app) |

Health checks **never** depend on the external AI provider being reachable.

## 4. Exact schemas (verified against the running app's OpenAPI)

### Request — `POST /api/v1/assistant/chat`

| Field | Type | Required | Constraints |
|---|---|---|---|
| `message` | string | **yes** | 1–2000 chars; whitespace-only rejected |
| `language` | `"en" \| "ar" \| "bn" \| "ur"` or null | no | Omit/null → auto-detected from the message script (Arabic→`ar`, Bengali→`bn`, else `en`) |
| `context` | object or null | no | See `DetectionContext` below; omit entirely for a general question |
| `conversation_history` | array | no (default `[]`) | max **20** items of `{role, content}`; `role` ∈ `"user"\|"assistant"`; `content` 1–2000 chars |

`DetectionContext` (all fields optional; unknown fields are rejected with 422):

| Field | Type | Constraints |
|---|---|---|
| `crop` | string \| null | ≤ 80 chars |
| `disease` | string \| null | ≤ 120 chars |
| `disease_id` | string \| null | ≤ 120 chars (fallback label if `disease` absent) |
| `confidence` | number \| null | 0.0–1.0 inclusive (the "Model Match Score") |
| `top_predictions` | array | max **3**, see below |

`TopPrediction`: `{ disease: string (required, 1–120, non-empty), disease_id: string|null (≤120), confidence: number|null (0.0–1.0) }`

Global: unknown JSON fields anywhere → `422 VALIDATION_ERROR`; request body ≤ **256 KiB**
(`413 REQUEST_TOO_LARGE`). Strings are trimmed and control characters stripped server-side.

### Response (200) — success envelope

```json
{
  "success": true,
  "data": {
    "reply": "string",
    "language": "en | ar | bn | ur (language actually used)",
    "provider": "mock | openai_compatible",
    "suggested_questions": ["string", ...]
  }
}
```

### Error envelope (all errors, all endpoints)

```json
{ "success": false, "error": { "code": "AI_PROVIDER_TIMEOUT", "message": "The assistant took too long to respond. Please try again." } }
```

Validation errors additionally carry `error.details[]` = `[{loc, msg, type}]` (no input values echoed).

## 5. Complete examples (captured verbatim from the running backend, mock provider)

### 5.1 English — with diagnosis context + Top‑3

Request:
```json
{
  "message": "Explain this diagnosis in simple language. Should I remove the spotted leaves?",
  "language": "en",
  "context": {
    "crop": "Tomato",
    "disease": "Early Blight",
    "disease_id": "tomato_early_blight",
    "confidence": 0.84,
    "top_predictions": [
      { "disease": "Early Blight", "confidence": 0.84 },
      { "disease": "Septoria Leaf Spot", "confidence": 0.11 },
      { "disease": "Target Spot", "confidence": 0.03 }
    ]
  },
  "conversation_history": []
}
```

Response (200) — note the preliminary-match framing, the other Top‑3 matches, and the chips:
```json
{
  "success": true,
  "data": {
    "reply": "Based on the preliminary on-device visual match (confidence 84%), your Tomato may be affected by \"Early Blight\". A practical plan:\n1) Confirm in the field: look for the symptoms described on the disease page (spots, lesions, wilting, or discoloration) and check neighboring plants.\n2) Cultural steps: remove and destroy heavily infected leaves (do not compost them), avoid wetting the foliage when watering, improve airflow/pruning, and clean tools between plants.\n3) Biological/low-risk options: neem-based or microbial products sold locally for this disease may help slow spread when applied early.\n4) Chemical control: only if needed, use a fungicide/bactericide registered locally for Tomato and this disease, strictly following the label dose, safety intervals, and protective equipment.\n5) Prevention next season: rotate crops, use certified seed/seedlings, space plants well, and monitor weekly so problems are caught early.\nIf the disease spreads fast or you are unsure, take samples to a local agriculture expert before spraying.\nOther preliminary visual matches: Septoria Leaf Spot (11%), Target Spot (3%). These are model predictions, not confirmed diagnoses.",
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

### 5.2 Arabic — with diagnosis context + Top‑3 (العربية)

Request:
```json
{
  "message": "اشرح لي هذا التشخيص بلغة بسيطة. هل أزيل الأوراق المبقعة؟",
  "language": "ar",
  "context": {
    "crop": "Tomato",
    "disease": "Early Blight",
    "confidence": 0.84,
    "top_predictions": [
      { "disease": "Early Blight", "confidence": 0.84 },
      { "disease": "Septoria Leaf Spot", "confidence": 0.11 }
    ]
  }
}
```

Response (200):
```json
{
  "success": true,
  "data": {
    "reply": "بناءً على الفحص المحلي على الجهاز (الثقة 84%)، يبدو أن Tomato مصاب بـ«Early Blight». إليك خطة عملية:\n١) تحقّق في الحقل: ابحث عن الأعراض المذكورة في صفحة المرض (بقع أو آفات أو ذبول أو تغيّر لون) وافحص النباتات المجاورة.\n٢) إجراءات زراعية: أزل الأوراق شديدة الإصابة وأتلفها (لا تضعها في السماد)، وتجنّب تبليل الأوراق عند الري، وحسّن التهوية والتقليم، ونظّف الأدوات بين النباتات.\n٣) خيارات بيولوجية منخفضة المخاطر: منتجات النيم أو المنتجات الميكروبية المتوفرة محليًا لهذا المرض قد تساعد في إبطاء الانتشار عند استخدامها مبكرًا.\n٤) المكافحة الكيميائية: عند الحاجة فقط، استخدم مبيدًا فطريًا أو بكتيريًا مسجلًا محليًا لهذا المحصول والمرض، مع الالتزام الصارم بتعليمات الملصق (الجرعة، فترة الأمان قبل الحصاد، ومعدات الوقاية).\n٥) الوقاية في الموسم القادم: تدوير المحاصيل، واستخدام بذور/شتول معتمدة، ومسافات زراعة مناسبة، ومراقبة أسبوعية للاكتشاف المبكر.\nإذا انتشر المرض بسرعة أو لم تكن متأكدًا، خذ عينات إلى خبير زراعي محلي قبل الرش.\nتطابقات بصرية أولية أخرى: Septoria Leaf Spot (11%). هذه تنبؤات نموذج وليست تشخيصات مؤكدة.",
    "language": "ar",
    "provider": "mock",
    "suggested_questions": [
      "ما أسباب هذا المرض؟",
      "كيف يمكنني الوقاية منه؟",
      "ما الأعراض التي أبحث عنها؟"
    ]
  }
}
```

Omitting `language` also works: an Arabic-script message auto-detects to `ar`
(verified). Sending `language: "ar"` explicitly is recommended when the UI language
is Arabic, so follow-ups stay Arabic even if the user types English.

### 5.3 Minimal / backward-compatible request (older app versions)

No `top_predictions`, no `disease_id` — still fully valid:
```json
{
  "message": "How can I treat early blight in tomatoes?",
  "language": "en",
  "context": { "crop": "Tomato", "disease": "Early Blight", "confidence": 0.94 },
  "conversation_history": []
}
```

### 5.4 Health example (verbatim shape)

```json
{
  "status": "ok",
  "service": "Plant Health Backend",
  "version": "1.0.0",
  "timestamp": "2026-12-08T11:23:56.917238Z",
  "checks": {
    "api": { "status": "ok" },
    "database": { "status": "not_configured", "detail": "No backend database configured (scan history stays on-device)." },
    "ai_provider": { "status": "ok", "detail": "provider=mock" }
  }
}
```

## 6. How to send Top‑3 predictions

From the Preliminary Result screen, the app already has the model's top‑3
(`Prediction.label` like `Tomato___Early_Blight`, `Prediction.confidence` 0–1, highest first):

1. Split each label on `___` → `crop` = part 1 (underscores→spaces), `disease` = part 2
   (the existing `DiseaseInfo.fallback` logic already does this).
2. Build `top_predictions` in the model's order (do **not** re-sort):
   `[{disease, confidence}, ...]` — include `disease_id` only if you have a stable
   normalized id (e.g. the app's existing `_normalizeId(label)` output).
3. Also set top-level `context.disease` / `context.confidence` (and `disease_id` if
   available) from the **first** prediction — the assistant treats these as the current
   diagnosis and the list as alternatives.
4. Rules enforced by the API: max 3 entries; each `disease` non-empty ≤120 chars;
   each `confidence` within 0.0–1.0 → otherwise `422 VALIDATION_ERROR` with the exact
   `loc` (e.g. `body.context.top_predictions.0.confidence`). Omit the field entirely if
   you only have one prediction.
5. Do **not** restrict values to the Figma “Version 1” subset (4 crops/19 classes) —
   the shipped model has 67 classes over 16 crops, and the backend accepts any
   crop/disease strings within the length limits.

Dart mapping sketch (full suggested client in `FLUTTER_INTEGRATION.md`):
```dart
final topPredictions = predictions.take(3).map((p) {
  final parts = p.label.split('___');
  final disease = parts.length > 1 ? parts.last.replaceAll('_', ' ') : p.label;
  return {'disease': disease, 'confidence': p.confidence};
}).toList();
```

## 7. How to display and handle `suggested_questions`

- Render `data.suggested_questions` as tappable chips under the assistant reply
  (exactly the Figma assistant-screen pattern). They are localized to the reply
  language and chosen from the diagnosis kind:
  disease chips EN: *What causes it? / How can I prevent it? / What symptoms should I
  look for?* · AR: *ما أسباب هذا المرض؟ / كيف يمكنني الوقاية منه؟ / ما الأعراض التي
  أبحث عنها؟* (healthy/invalid/no-context have their own localized sets).
- On tap: send the chip text as the next `message`, with the **same** `context`
  (including Top‑3) and append both turns to `conversation_history`
  (`{role:"user",content:<previous question>}`, `{role:"assistant",content:<previous reply>}`).
  Cap what you send at the last **20** turns and 2000 chars each (API-enforced).
- The field is additive: older builds may ignore it. Never hardcode chip texts in the
  app — always render what the server returns (wording may differ with a real provider).
- Keep the informational disclaimer visible near the chat (Figma: “AI responses are
  informational and do not replace a certified agronomist”) — replies are framed as
  preliminary visual matches, and chemical advice is intentionally general
  (“follow the local label; consult a local expert”).

## 8. Offline behavior and AI-provider failure handling

**Offline-first rule:** scanning/diagnosis/guides/history never touch the network.
Only the assistant needs internet. Recommended flow: run detection locally → show
offline `DiseaseInfo` immediately → call the assistant in the background → on any
failure keep showing the offline guide with a one-line notice + Retry
(Figma “AI Assistant Offline” card: *“Open Offline Disease Guide”*).

| Situation | HTTP / signal | `error.code` | App behavior |
|---|---|---|---|
| No internet / DNS / socket error | client exception | — | Offline card + Retry; local features unaffected |
| Slow provider | client timeout (set receive ≥40 s; server provider timeout defaults to 30 s) | `504 AI_PROVIDER_TIMEOUT` | “Assistant took too long” + Retry |
| App sending too fast (server limit 30/min/IP) | 429 + `Retry-After` header | `RATE_LIMITED` | Wait the header value, then allow Retry |
| Provider busy | 429 | `AI_PROVIDER_RATE_LIMITED` | “Assistant busy” + keep offline guide visible |
| Provider down/unreachable | 502 | `AI_PROVIDER_UNAVAILABLE` | Offline card + Retry |
| Provider credentials rejected (server-side config issue) | 502 | `AI_PROVIDER_AUTH_FAILED` | Same generic UX — details never reach the app |
| Provider returned garbage | 502 | `AI_PROVIDER_MALFORMED_RESPONSE` | Same generic UX + Retry |
| Bad payload from the app | 422 | `VALIDATION_ERROR` (+`details[]`) | Developer error: fix payload; show generic message |
| Oversized payload (>256 KiB, or >2000-char turns) | 413 / 422 | `REQUEST_TOO_LARGE` / `VALIDATION_ERROR` | Trim history/message, then retry |

Error messages returned to the app are always client-safe and generic — never stack
traces, provider payloads, or keys. Health endpoints stay green/red independently of
provider outages, so a status indicator can use `/health/live` (cheap) or
`/health/ready` (503 when a configured backend dependency is down; body still returned).

## 9. Postman package (`backend/postman/`)

| File | Import as |
|---|---|
| `PlantHealth_Backend.postman_collection.json` | Collection (Health · Assistant EN/AR · backward-compat · history · expected-422 examples, with assertion scripts) |
| `PlantHealth_Local.postman_environment.json` | Environment `Plant Health - Local` (`baseUrl` variable) |

Usage: start the server (§1) → Postman → Import both files → select the environment →
set `baseUrl` (`http://127.0.0.1:8000` desktop; `http://10.0.2.2:8000` Android-emulator
testing) → run requests. Equivalent non-Postman check:
`curl -X POST http://127.0.0.1:8000/api/v1/assistant/chat -H "Content-Type: application/json" -d @request.json`

## 10. Real AI provider (later, backend-only change)

Set in the backend `.env` only — Flutter code and this contract do not change:
```ini
AI_PROVIDER=openai_compatible
AI_API_KEY=<server-side-secret>
AI_BASE_URL=https://api.openai.com/v1   # or any OpenAI-compatible endpoint
AI_MODEL=gpt-4o-mini
AI_TIMEOUT_SECONDS=30
```
If `AI_PROVIDER=openai_compatible` with no key, the backend logs a warning and falls
back to the mock provider. Until then, **do not present mock replies as real AI output**
in the UI; `data.provider` tells you which engine answered.

## 11. Verification performed for this handoff

- Schemas above were read from the running app's `/openapi.json` (all field names,
  enums, min/max constraints cross-checked against `app/schemas/assistant.py`).
- §5 examples are verbatim responses captured from the running backend
  (EN/AR Top‑3, health, 422 for `confidence: 1.2`, and `504 AI_PROVIDER_TIMEOUT`
  via a stub provider).
- Existing docs (`README.md`, `FLUTTER_INTEGRATION.md`) cross-checked against the
  implementation; the one stale statement (Figma readability) was corrected — the
  online Figma URL is JS-only, while the 15 exported screenshots in
  `docs/figma-reference/` were visually inspected (see checklist doc).
- Full suite: `python -m pytest` → **60 passed**, no network/credentials required.

## 12. Known limitations

- Mock provider answers are templates, not generative AI (see banner above).
- Rate limiting is per-process in-memory (single-instance assumption).
- No authentication or persistence by design (scan history stays in on-device SQLite;
  assistant is public but rate-limited and size-capped).
- Assistant replies are informational guidance to read alongside the built-in offline
  disease guide — not a confirmed diagnosis.

## 13. Addendum: Scan sync + deployment (v1.1)

- New endpoints: `POST /api/v1/scans/sync` and `GET /api/v1/scans` (see
  `FLUTTER_INTEGRATION.md` addendum and the "Scan Sync (metadata only)" Postman folder).
  Schemas are strict (`extra="forbid"`); metadata only. SQLite store (stdlib `sqlite3`,
  one connection, WAL for files) at `DATABASE_URL`; default
  `sqlite:///./data/plant_health.db`. Store failure => `503 DATABASE_UNAVAILABLE` on
  scan endpoints, `/api/v1/health` `degraded`, `/api/v1/health/ready` 503.
- `/api/v1/health` `database` check now reports `ok` with detail
  `SQLite scan store ready.` (previously `not_configured`).
- Protection middleware now covers both POST routes with a shared per-IP budget and
  256 KiB cap; `TRUST_PROXY_HEADERS` (default false) uses `X-Forwarded-For` when true.
- Production packaging: `Dockerfile`, `docker-compose.yml` (binds `127.0.0.1:8000`,
  named volume `plant_health_data:/data`, sets `TRUST_PROXY_HEADERS=true`), and TLS
  proxy examples in `deploy/nginx.conf.example` and `deploy/Caddyfile.example`.
  Replace `api.example.com`, then build the app with
  `--dart-define=BACKEND_BASE_URL=https://api.example.com`.
- Real AI provider remains a backend-only `.env` change (`AI_PROVIDER=openai_compatible`
  plus `AI_API_KEY` / `AI_BASE_URL` / `AI_MODEL`).
- Verification: backend `pytest` 83 passed (60 previous + 23 scan-sync/protection
  tests); Flutter `flutter test` 72 passed / 1 skipped (ML service test on Windows);
  `flutter analyze` clean apart from pre-existing Flutter 3.50 deprecation infos.
  Docker packaging was authored but not built/run here (Docker unavailable).
  The GitHub `main` app source has no assistant/auth/login screens (older than the
  shipped APK); backend assistant endpoint and scan sync are wired into existing
  screens.
