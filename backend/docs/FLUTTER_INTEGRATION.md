# Flutter Integration Guide

Contract for calling the FastAPI backend from the Flutter app. **No Flutter code was
modified by the backend task** — this document is the handover spec for the Flutter team.

Key facts about the current app (from the reference repository):

- No HTTP client is currently in `pubspec.yaml` (no `http`/`dio`). One must be added
  by the Flutter team — a suggested snippet is included below.
- Detection is on-device (TFLite) and history is on-device (SQLite via `ScanRecord`:
  `disease_name`, `disease_id`, `confidence`, `crop_name`, `timestamp`). The backend
  never replaces either; it only adds optional online features.
- App languages are English (`en`), Bangla (`bn`), Urdu (`ur`). The backend additionally
  supports Arabic (`ar`) and auto-detects the language when none is sent.
- Labels look like `Tomato___Early_Blight`, `Invalid`, `Apple___healthy`. Sending the
  label pieces as `context.crop` / `context.disease` works as-is; `disease_id` is also
  accepted (the backend falls back to it when `disease` is absent).
- The Figma screens were inspected individually (15/15) — see
  `docs/FIGMA_INSPECTION_CHECKLIST.md`; the screen-by-screen gap analysis is in
  `docs/FIGMA_COMPARISON_REPORT.md`.
- ⚠️ Do **not** restrict backend context values to the Figma “Version 1” subset
  (4 crops / 19 classes on the Explore screen). The shipped app detects 67 classes over
  16 crops; the backend accepts any crop/disease strings within its length limits.

## What stays local vs. what needs the backend (per the Figma screens)

| Stays entirely on-device (offline) | Requires this backend (online) |
|---|---|
| Camera capture & gallery pick (Review Photo: 224×224 RGB) | **AI Plant Assistant chat** (`POST /api/v1/assistant/chat`) |
| On-device EfficientNet analysis (“Running Locally”) | — |
| Preliminary Result: Model Match Score, Top‑3 predictions | — |
| Diagnostic Report, Disease Guide (offline guide) | — |
| Scan History (local SQLite), Explore Crops guides | — |
| Profile & Settings (language ar/en, privacy, model status) | — |

Assistant-screen states to mirror in the UI (from “Key App States”): when the assistant
is unreachable show its offline card (“Open Offline Disease Guide”) — scanning, guides,
and history keep working. Result wording matters too: the app calls the score a
**Model Match Score / preliminary visual match**, “not a guaranteed agricultural
diagnosis”; the backend prompts the assistant the same way (informational only, never
claims images were uploaded or analyzed server-side).

## Base URL by environment

| Environment | Base URL |
|---|---|
| Android emulator | `http://10.0.2.2:8000` |
| iOS simulator / desktop / local web | `http://127.0.0.1:8000` |
| Physical phone on same Wi-Fi | `http://<your-pc-lan-ip>:8000` (run backend with `--host 0.0.0.0`) |
| Production | `https://your-production-host` (HTTPS required outside local dev) |

Keep the base URL in one place (e.g. a `--dart-define=API_BASE_URL=...` value or app
config) so environments can be switched without code changes. **Never** embed an AI
provider API key in the app — keys live only on the backend.

## Endpoints

| Method | Path | Use |
|---|---|---|
| GET | `/api/v1/health/live` | "Server reachable?" indicator (settings screen, pre-flight) |
| GET | `/api/v1/health/ready` | Readiness (503 if a required backend dependency is down) |
| GET | `/api/v1/health` | Overall status + per-check detail |
| POST | `/api/v1/assistant/chat` | Assistant chat |
| GET | `/docs` | Swagger UI (development aid; not needed by the app) |
| GET | `/openapi.json` | OpenAPI schema (for generating a Dart client, if desired) |

## Assistant chat

### Request

```json
{
  "message": "How can I treat early blight in tomatoes?",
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

| Field | Type | Required | Notes |
|---|---|---|---|
| `message` | string, 1–2000 chars | yes | Whitespace-only is rejected |
| `language` | `"en" \| "ar" \| "bn" \| "ur"` | no | Omit to auto-detect from the message script |
| `context.crop` | string ≤ 80 | no | e.g. `ScanRecord.cropName` |
| `context.disease` | string ≤ 120 | no | e.g. the display name of `ScanRecord.diseaseName` |
| `context.disease_id` | string ≤ 120 | no | `ScanRecord.diseaseId` (fallback label) |
| `context.confidence` | number 0.0–1.0 | no | `ScanRecord.confidence` / top `Prediction.confidence` (the “Model Match Score”) |
| `context.top_predictions` | array ≤ 3 of `{disease, disease_id?, confidence?}` | no | The Preliminary Result screen’s Top Model Predictions, highest first. `disease` ≤120 chars (non-empty), `disease_id` ≤120, `confidence` 0.0–1.0. Omit entirely with older app versions — fully backward-compatible |
| `conversation_history` | array ≤ 20 of `{role, content}` | no | `role` is `"user"` or `"assistant"`; each `content` ≤ 2000 chars |

Unknown fields are rejected with 422 — send only the fields above.

Arabic example:

```json
{
  "message": "كيف أعالج اللفحة المبكرة في الطماطم؟",
  "language": "ar",
  "context": { "crop": "Tomato", "disease": "Early Blight", "confidence": 0.94 }
}
```

### Response (200)

```json
{
  "success": true,
  "data": {
    "reply": "Early blight is a fungal disease...",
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

`language` echoes the language actually used for the reply (after auto-detection).
`provider` names the configured backend provider (`mock` locally, or
`openai_compatible`); the app may ignore it or show it in a debug/about view.
`suggested_questions` (additive field; older clients may ignore it) holds follow-up
chips for the assistant screen — localized and chosen from the diagnosis context
(disease / healthy / invalid / no-context). Tapping a chip sends it as the next
`message` with the same context and history. Replies always frame predictions as
preliminary visual matches / model predictions, are informational only, and never
claim the backend analyzed an image.

### Errors

All errors share one envelope: `{"success": false, "error": {"code": ..., "message": ...}}`
(validation errors also include `error.details[]` with `loc`/`msg`/`type`).

| HTTP | `error.code` | Suggested app behavior |
|---|---|---|
| 422 | `VALIDATION_ERROR` | Programming error — check the sent payload; show a generic message |
| 413 | `REQUEST_TOO_LARGE` | Trim history/message before retrying |
| 429 | `RATE_LIMITED` | Wait `Retry-After` seconds, then allow retry |
| 429 | `AI_PROVIDER_RATE_LIMITED` | Show "assistant busy, try again shortly"; keep offline content visible |
| 502 | `AI_PROVIDER_UNAVAILABLE` / `AI_PROVIDER_AUTH_FAILED` / `AI_PROVIDER_MALFORMED_RESPONSE` | Show offline disease info; offer retry |
| 504 | `AI_PROVIDER_TIMEOUT` | Show "assistant took too long"; offer retry |
| — | socket/timeout/DNS exception | Device offline → offline fallback (below) |

### Timeouts

The backend's default provider timeout is 30 s. Use a client timeout comfortably
above that (recommended: connect 10 s, receive 40 s) so a slow-but-valid reply is
not cut off. Treat a client-side timeout exactly like `AI_PROVIDER_TIMEOUT`.

## Offline behavior (important)

Detection and the built-in disease/treatment pages must keep working with **no
network at all**. Recommended UX:

1. Run detection locally exactly as today; never block the result screen on the network.
2. On the result screen, an "Ask assistant" action calls the backend in the background
   (passing the current `ScanRecord` as `context`). While loading, show the existing
   offline `DiseaseInfo` content.
3. On any failure (offline, timeout, 429, 5xx), keep showing the offline content and a
   one-line notice such as "Assistant unavailable offline — showing built-in guide."
   with a Retry button. Never lose or overwrite the scan result.

## Suggested Dart client (not applied — for the Flutter team)

This backend task did not modify Flutter sources. A minimal client the Flutter team
can drop in (requires adding `http` to `pubspec.yaml`) looks like:

```dart
// Suggested only — not part of the current app codebase.
import 'dart:convert';

import 'package:http/http.dart' as http;

class AssistantApiException implements Exception {
  AssistantApiException(this.code, this.message);
  final String code;
  final String message;
  @override
  String toString() => 'AssistantApiException($code): $message';
}

class AssistantApiService {
  AssistantApiService({required this.baseUrl, http.Client? client})
      : _client = client ?? http.Client();

  final String baseUrl; // e.g. http://10.0.2.2:8000 on the Android emulator
  final http.Client _client;

  Future<Map<String, dynamic>> fetchHealthLive() async {
    final res = await _client
        .get(Uri.parse('$baseUrl/api/v1/health/live'))
        .timeout(const Duration(seconds: 10));
    if (res.statusCode != 200) {
      throw AssistantApiException('HEALTH_CHECK_FAILED', 'Health check failed');
    }
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<String> chat({
    required String message,
    String? languageCode, // AppLanguage.code: 'en' | 'bn' | 'ur' (backend also: 'ar')
    String? crop,
    String? disease,
    double? confidence,
    // Preliminary Result Top-3, highest first:
    // [{'disease': 'Early Blight', 'confidence': 0.84}, ...]
    List<Map<String, Object?>> topPredictions = const [],
    List<Map<String, String>> history = const [],
  }) async {
    final res = await _client
        .post(
          Uri.parse('$baseUrl/api/v1/assistant/chat'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'message': message,
            if (languageCode != null) 'language': languageCode,
            'context': {
              if (crop != null) 'crop': crop,
              if (disease != null) 'disease': disease,
              if (confidence != null) 'confidence': confidence,
              if (topPredictions.isNotEmpty)
                'top_predictions': topPredictions,
            },
            'conversation_history': history,
          }),
        )
        .timeout(const Duration(seconds: 40)); // > backend provider timeout (30s)

    final body = jsonDecode(res.body) as Map<String, dynamic>;
    if (res.statusCode != 200 || body['success'] != true) {
      final error = (body['error'] as Map?) ?? const {};
      throw AssistantApiException(
        (error['code'] as String?) ?? 'UNKNOWN',
        (error['message'] as String?) ?? 'Assistant request failed',
      );
    }
    // body['data']['suggested_questions'] holds follow-up chips for the
    // assistant screen (localized, context-aware); render them under the reply.
    return (body['data'] as Map)['reply'] as String;
  }
}
```

Suggested integration points (Flutter team's decision):

- **Result screen**: "Ask assistant" button passing the displayed scan's
  crop/disease/confidence as context, with the offline `DiseaseInfo` shown beneath.
- **General chat screen** (new, optional): no context, history kept in memory and
  capped at the last 20 turns before sending.
- **Settings/About**: optional server-status row driven by `/api/v1/health/live`,
  purely informational.

## Security reminders for the mobile client

- Never ship provider API keys in the app; the backend holds them server-side.
- Use HTTPS for any non-local deployment (Android cleartext policy also blocks
  plain HTTP by default in release builds — local `10.0.2.2` dev needs a
  `network_security_config`/manifest exception, the Flutter team's call).
- Treat assistant replies as advice to be read alongside the built-in disease guide,
  not as a replacement diagnosis; chemical-treatment answers from the backend are
  intentionally general ("follow the local label") — keep the expert-consultation
  guidance visible in UI copy near treatment advice.

## Addendum: Scan-history metadata sync (implemented, v1.1)

Scan history remains on-device (SQLite) and works fully offline. When a backend URL is
configured the Flutter app also backs up **metadata only**:

- `POST /api/v1/scans/sync` - body `{device_id, scans: [...]}` (1-100 scans). Each scan:
  `client_scan_id` (1-80, `[A-Za-z0-9_.:-]`), `crop_name` (optional, <=80),
  `disease_name` (required, <=160), `disease_id` (optional, <=120), `confidence`
  (0.0-1.0, booleans rejected), `scanned_at` (ISO-8601, 2000..2100, normalized to UTC).
  Extra fields are rejected - `image_bytes` and `image_path` return 422. Response data:
  `{device_id, received, created, updated, scans: [{client_scan_id, server_id, status}]}`
  with `status: "created" | "updated"`. Upserts are idempotent on
  `(device_id, client_scan_id)` and scoped per device (8-64 chars `[A-Za-z0-9_-]`).
- `GET /api/v1/scans?device_id=...&limit=50&offset=0` - newest `scanned_at` first;
  `limit` 1-200; returns `{device_id, total, limit, offset, scans: [...]}` with metadata
  fields only.
- Both POST endpoints share one per-IP budget (30 req / 60 s default) and a 256 KiB
  body cap; GET routes are not rate-limited. `TRUST_PROXY_HEADERS=true` only behind a
  trusted TLS proxy.
- `DATABASE_URL` is SQLite-only (default `sqlite:///./data/plant_health.db`). When the
  store is unavailable: scan endpoints return `503 DATABASE_UNAVAILABLE`, `/health` is
  `degraded`, `/health/ready` is 503.

Implemented Flutter side (`app/lib/services/`): `DeviceIdentity` (SharedPreferences
`backend_device_id`, UUID v4), `ApiService` (health, `syncScans`), `ScanSyncStore`
(interface + IO/web DB implementations, DB schema v5 adds `client_scan_id`/`synced_at`
with `legacy-<id>` backfill), and `ScanSyncService` (batches of 100, mark synced only
after ack, never throws, in-flight sharing). Triggers: app start, after saving a scan,
and Settings -> Backend Sync (Sync Now / Check server / pending count / last sync).
Build with `--dart-define=BACKEND_BASE_URL=http://10.0.2.2:8000` (default, local
backend) or `https://<real-domain>` for public deployment. The local release allows
cleartext `http://`; the server URL can also be changed at runtime in
Settings -> Backend Sync (stored in SharedPreferences as `backend_base_url`).
