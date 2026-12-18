# Project State (updated: 2026-12-18 15:59 +02:00)

## Goal
Multi-crop plant leaf disease detection monorepo (`moustafa-dr/Plant-Health`): offline-first Flutter app (on-device EfficientNet-B0 TFLite, 67 classes / 16 crops, SQLite history, PDF reports, AI Plant Assistant chat) + FastAPI backend (SQLite metadata sync, AI assistant, health probes, protection middleware).

## Plan file
`handoff.md` (repo root) | Current phase: All 4 collaboration phases implemented & verified; ready for GitHub push and on-device testing of rebuilt APK.

## Done
- Live E2E phone-to-backend verification on Wi-Fi (`192.168.1.4` → `192.168.1.18:8000`, 3 scans synced to SQLite) | verified live
- Phase 1: Wire AI Plant Assistant screen (`POST /api/v1/assistant/chat`) into Flutter (`HomeScreen` + `ResultScreen`) | `419e5f3`
- Phase 2: Add Arabic (`ar`) UI localization + RTL support + RTL PDF export | `92dd0b4`
- Phase 3: Add 45% confidence threshold & `Invalid` scan filter (blocks DB/sync, warning + Retake banner, stats exclusion) | `e46796e`
- Phase 4: Backend fixes (Urdu auto-detect, pooled `httpx.AsyncClient`, rightmost `X-Forwarded-For`, `test_regressions.py`) + Flutter UI fixes (taskbar clearance, tappable History → Result, gallery-mode CameraScreen lifecycle) | `4bda6ca`
- Rebuilt `Plant-Health-phone.apk` (106.2 MB, `BACKEND_BASE_URL=http://192.168.1.18:8000`) | verified build

## In progress
- None (working tree clean; 5 local commits including this state file need `git push origin main` with user's GitHub credentials).

## Next (in order)
1. Push local commits to GitHub: `cd /home/omar/Desktop/mustafa-mehat/Plant-Health && git push origin main` (requires PAT or SSH key).
2. Install rebuilt `Plant-Health-phone.apk` on physical phone and test AI Assistant chat, Arabic RTL UI, 45% confidence/`Invalid` gating, and History tap-to-view.
3. Optional: configure real `AI_PROVIDER=openai_compatible` + `AI_API_KEY` in `backend/.env` (currently `mock`), and set up release signing keystore / HTTPS production deploy.

## Decisions made (and why)
- `minValidConfidence = 0.45`: filters noisy/non-leaf predictions (e.g., `0.05` seen in live test) out of SQLite history and backend sync while still showing a Retake banner on `ResultScreen`.
- Arabic (`ar`) UI keeps `disease_info.json`/`treatment_info.json` body falling back to English under Arabic section headers (avoids machine-translating ~500 KB agronomy data; AI Assistant replies natively in Arabic).
- `X-Forwarded-For` uses rightmost IP (`parts[-1]`): prevents client header spoofing behind a single trusted reverse proxy (nginx/Caddy).
- `ufw` rule added on Kali for `192.168.1.0/24` → TCP `8000` so phone on same Wi-Fi reaches local backend.

## Known issues / blockers / UNVERIFIED
- `git push origin main` failed in agent shell (no GitHub PAT or SSH key configured).
- `app/test/ml_service_test.dart` fails on Linux host (missing native `libtensorflowlite_c.so`); Android APK bundles TFLite `.so`.
- Rebuilt `Plant-Health-phone.apk` (with Phases 1–4) has not yet been manually tested on the physical phone (UNVERIFIED on device).
- Real external LLM (`AI_PROVIDER=openai_compatible`) is UNVERIFIED live (running `mock`).

## How to run / test
- Backend tests: `cd backend && .venv/bin/pytest -q` (last run: **88 passed** in 0.87s)
- Backend server: `cd backend && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000` (currently running)
- Flutter tests: `cd app && PATH="/home/omar/flutter/bin:$PATH" flutter test test/api_service_test.dart test/app_localizations_test.dart test/assistant_screen_test.dart test/disease_data_test.dart test/language_button_test.dart test/prediction_filter_test.dart test/scan_sync_service_test.dart test/ui_interaction_smoke_test.dart test/widget_test.dart` (last run: **83 passed**; `flutter analyze --no-pub`: 0 errors, 0 warnings)
- Build phone APK: `cd app && ANDROID_HOME=/home/omar/Android/Sdk JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 PATH="/home/omar/flutter/bin:$PATH" flutter build apk --release --dart-define=BACKEND_BASE_URL=http://192.168.1.18:8000`

## Key files
- `app/lib/screens/assistant_screen.dart`: AI Plant Assistant chat UI (`POST /api/v1/assistant/chat`)
- `app/lib/models/assistant_models.dart`: Assistant request/response models
- `app/lib/models/prediction.dart`: `minValidConfidence = 0.45`, `isInvalid`, `isReliable`
- `app/lib/services/api_service.dart`: Health, scan sync, and assistant HTTP client
- `app/lib/services/app_localizations.dart`: `en`, `ar`, `bn`, `ur` strings + RTL directionality
- `backend/app/utils/language.py`: Script detection (`en`/`ar`/`bn`/`ur`)
- `backend/app/core/middleware.py`: Rate limit, body cap, rightmost `X-Forwarded-For`
- `backend/app/services/ai_provider/openai_compatible_provider.py`: Pooled `httpx.AsyncClient`
- `backend/tests/test_regressions.py`: Regression tests for Urdu, XFF, pooling, streaming 413

## Git
- Branch: `main` (ahead of `origin/main` by 5 commits after committing this file)
- Last code commit: `4bda6ca fix: backend Urdu detection/XFF/HTTP pooling and Flutter taskbar/history/camera bugs`
- Working tree: clean
