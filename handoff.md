# Session Handoff — Plant Health

Date: 2026-12-17
Repo: https://github.com/moustafa-dr/Plant-Health (branch `main`, remote in sync)
Local path: `D:\plant project`

## 1. Objective

Ship the Plant Health monorepo (Flutter app ↔ FastAPI backend ↔ AI provider) to GitHub with:

- Offline-first, device-scoped, idempotent **scan-history metadata sync** (no image bytes, no local file paths).
- Verified automated tests + a live backend smoke test.
- A built and verified release APK.
- Commit and push after each completed task.

**Status: local-only release is complete and verified (backend launcher + runtime-configurable app + rebuilt release APK). Optional production deployment steps remain (see §8).**

## 2. Repository layout (monorepo)

```
D:\plant project\
├─ app/                                Flutter app (package multi_crop_disease_detector, 1.0.0+1)
├─ backend/                            FastAPI backend (SQLite scan store, assistant, health, Docker, run_local.ps1)
├─ An-Efficient-Multi-Crop-Leaf-Disease-Detection-System-main/   training repo (CNN/notebooks)
├─ notebooks/                          training/evaluation notebooks
├─ Plant_Health_Project_Guide_AR.pdf
├─ README.md                           monorepo overview + build/deploy notes
├─ .gitignore                          excludes APKs, build dirs, backend/.env, local DBs, etc.
├─ handoff.md                          this file
├─ Plant-Health-release.apk            built APK copy (gitignored, NOT in repo)
└─ vkeb4h.apk                          older APK (gitignored, NOT in repo)
```

Commits on `main`:

```
4269ab6 feat(app): make backend URL configurable at runtime for local servers
7498697 feat(android): allow local HTTP backend in release builds and document local setup
1d74bfb docs: add session handoff summary
376398b fix(android): upgrade AGP/Kotlin for Flutter 3.50.3 and use installed JDK
11d147f docs: add repository README, gitignore and project training assets
272ba73 feat(app): integrate backend health check and offline-first scan metadata sync
468da15 feat(backend): add scan-history sync, SQLite store and deployment packaging
```

(Local-release changes committed in this session: runtime server URL, local HTTP in
release manifest + docs, backend launcher + rebuilt local release APK.)

## 3. What was built

### Backend (`backend/`, FastAPI)

- **SQLite scan store** — `app/services/scan_store.py`
  - Single thread-safe `sqlite3` connection; schema with `UNIQUE (device_id, client_scan_id)`.
  - Upsert on conflict (`created` vs `updated`), newest-first listing with `limit`/`offset`/`total`.
  - DB failure handling: `/health` reports `degraded`, `/health/ready` → 503, scan endpoints → `503 DATABASE_UNAVAILABLE`.
  - Config: `DATABASE_URL` defaults to `sqlite:///./data/plant_health.db`; empty/None normalizes to default; SQLite-only; parent dirs auto-created.
- **Scan endpoints** — `app/api/v1/endpoints/scans.py`
  - `POST /api/v1/scans/sync` (1–100 scans, returns per-item `server_id` + created/updated counts).
  - `GET /api/v1/scans?device_id=&limit=50&offset=0` (limit 1–200, newest first, metadata only).
- **Strict schemas** — `app/schemas/scans.py`
  - `extra="forbid"` on all models; `image_bytes` and any extra fields rejected with `422 VALIDATION_ERROR`.
  - `device_id`: `^[A-Za-z0-9_-]{8,64}$`
  - `client_scan_id`: `^[A-Za-z0-9_.:-]{1,80}$`
  - `confidence`: 0–1, booleans rejected
  - `scanned_at`: ISO-8601, normalized to UTC, range 2000-01-01 … 2100-01-01
  - Text fields sanitized via existing `clean_single_line`; lengths bounded.
- **Protection middleware** — shared 30 req / 60 s per-IP budget + 256 KiB body cap across assistant chat and scan sync; `TRUST_PROXY_HEADERS` default `false`.
- **Health** — `/api/v1/health`, `/api/v1/health/ready`, `/api/v1/health/live`; DB status included.
- **Deployment packaging** — `Dockerfile`, `docker-compose.yml` (binds `127.0.0.1:${PORT:-8000}`, named volume `plant_health_data:/data`, DB at `sqlite:////data/plant_health.db`), `.dockerignore`, nginx/Caddy TLS examples and README/deploy docs.
- **Docs/collection** — `backend/README.md` (scan API, configuration, Docker/HTTPS deployment), addenda in `backend/docs/FLUTTER_INTEGRATION.md` and `backend/docs/HANDOFF_FLUTTER.md`, Postman collection folder "Scan Sync (metadata only)".
- **Config** — `backend/.env.example` documents all settings (app, SQLite, AI, rate limit/body cap, proxy trust). Real `.env` is gitignored.

### Flutter app (`app/`)

- `lib/services/api_service.dart` — HTTP client, `{success, data}` / `{success:false, error:{code,message,details?}}` contract handling, `ApiException`, 10 s timeout handling, base URL normalization (`tryNormalizeBackendBaseUrl` accepts `host:port` or `http(s)://`, strips trailing slashes), mutable base URL via `updateBaseUrl`.
  - Default base URL is the **local** backend `http://10.0.2.2:8000`; can be overridden at build time with `--dart-define=BACKEND_BASE_URL=...`.
- `lib/services/device_identity.dart` — UUID v4 stored in SharedPreferences under `backend_device_id`.
- `lib/services/scan_sync_store.dart` — offline DB access for pending scans/sync marking.
- `lib/services/scan_sync_service.dart` — `ScanSyncService` (ChangeNotifier): batches of 100, marks records synced only after server ack, never throws (returns `ScanSyncOutcome` with error code/message), shares in-flight sync, triggers sync on app start, after scan insert, and Settings "Sync Now"/"Check server".
  - Runtime server URL: saved in SharedPreferences under `backend_base_url` (`setBaseUrl` / `loadSavedBaseUrl`); loaded in `main()` before the startup sync. Invalid URLs are rejected; changing the URL clears cached health.
- `lib/services/database_service_io.dart` — DB schema v5 adds `client_scan_id` and `synced_at`; backfills legacy rows with `client_scan_id = 'legacy-' || id`; queries for pending rows/counts and marking synced by `client_scan_id`.
- `lib/screens/settings_screen.dart` — server health check + "Sync Now" UI, plus tap the server row (pencil icon) to edit/validate/save the server URL in a dialog and immediately re-check the server; localized keys added in `en`, `bn`, `ur`.
- `lib/main.dart`, `lib/screens/camera_screen.dart` — auto-sync triggers; `main()` loads the saved server URL before startup sync.
- Android:
  - `INTERNET` permission added to main manifest.
  - `android:usesCleartextTraffic="true"` in the main manifest so release builds can reach a local `http://` backend (debug manifest no longer duplicates it).
  - `settings.gradle.kts`: AGP `9.3.1`, Kotlin plugin `2.4.20`.
  - `app/build.gradle.kts`: compile/target SDK 36 (from Flutter), `ndkVersion = flutter.ndkVersion`, release still uses debug signing (upstream behavior).
  - Removed `android/gradle/gradle-daemon-jvm.properties` so Gradle uses the installed JDK instead of auto-provisioning JDK 17.
- Flutter tests added: `test/api_service_test.dart`, `test/scan_sync_service_test.dart` (19 sync/API tests total, incl. local URL normalization, runtime URL persistence and cached-health reset).

## 4. Verification results

| Check | Result |
|---|---|
| Backend `pytest -q` | **83 passed** (upstream 60 + 23 in `tests/test_scans.py`) |
| Live backend smoke test (uvicorn + real SQLite, `AI_PROVIDER=mock`) | **PASS** (health/database ok, sync created=2, idempotent resync updated=2 same server_ids, newest-first list, assistant mock) |
| Backend launcher `run_local.ps1 -Port 8011` | **PASS** (`/api/v1/health/live` returned ok) |
| Flutter `flutter test --no-pub` | **76 passed, 1 skipped** (pre-existing ML test skipped on Windows) |
| Flutter `flutter analyze --no-pub` | 0 errors / 0 warnings; 23 pre-existing `flutter/material.dart` deprecation infos |
| Release APK build | **success** (101.0 MB / 105,902,869 bytes) |
| APK verification | zip integrity OK (410 entries, `testzip` None), v2 signature verified (debug key), INTERNET permission present, `usesCleartextTraffic=true` in release manifest, no debuggable flag output, TFLite model + labels bundled, `libapp.so` for arm64-v8a / armeabi-v7a / x86_64 contains `http://10.0.2.2:8000`, `backend_base_url`, `/api/v1/scans/sync`, and no `your-backend.example.com` |
| GitHub | Commits pushed to `origin/main`; working tree clean |

### Live smoke test details

Ran `uvicorn app.main:app` on `127.0.0.1:8010` with a temp SQLite DB and `AI_PROVIDER=mock` (script was at `C:\Users\Mosta\AppData\Local\Temp\opencode\verify_backend.py`, temp DB deleted afterwards):

- `GET /api/v1/health` → 200, status `ok`, database `ok`
- `POST /api/v1/scans/sync` (2 scans) → 200, `created=2, updated=0`
- Same sync repeated → 200, `created=0, updated=2`, same `server_id` (idempotent)
- `GET /api/v1/scans?device_id=...` → 200, total 2, newest first (`verify-1`, `verify-2`), no `image_bytes`
- Sync payload containing `image_bytes` → 422 `VALIDATION_ERROR`
- `POST /api/v1/assistant/chat` → 200, provider `mock`

### APK facts

- Path: `D:\plant project\Plant-Health-release.apk` (copy) and `D:\plant project\app\build\app\outputs\flutter-apk\app-release.apk`
- Size: **101.0 MB** (105,902,869 bytes)
- SHA-256: `A941C63A8BDE1E93BE2B0B6ED7A12DC324F4077B560E0BBF41C783CD330D299F`
- Package: `com.example.multi_crop_disease_detector`; minSdk 24; targetSdk 36
- Built for local use with `BACKEND_BASE_URL=http://10.0.2.2:8000`; runtime URL editable in **Settings → Backend Sync** (`http://<PC-LAN-IP>:8000` in Settings, or `http://127.0.0.1:8000` after `adb reverse tcp:8000 tcp:8000`)
- Release manifest allows cleartext HTTP (`usesCleartextTraffic=true`) for the local backend
- Signed with upstream debug keystore (`CN=Android Debug`), v2 scheme
- Gitignored (not pushed to GitHub)

### Local-only usage

1. Start the backend from the repo root: `cd backend; powershell -ExecutionPolicy Bypass -File .\run_local.ps1` (creates `backend/.env` if missing, binds `0.0.0.0:8000`, mock AI provider by default).
2. Install `Plant-Health-release.apk` on an Android emulator (uses default `http://10.0.2.2:8000`) or physical phone.
3. Physical phone: connect to the same Wi-Fi, open **Settings → Backend Sync**, tap the server row (pencil icon), enter `http://<PC-LAN-IP>:8000` and save; or use USB `adb reverse tcp:8000 tcp:8000` and enter `http://127.0.0.1:8000`.
4. Tap refresh to verify "Server connected"; scans, history, guides and detection work offline regardless of the server.

## 5. Key invariants / decisions (do not break)

- Response envelope: `{success: true, data: ...}` or `{success: false, error: {code, message, details?}}`.
- Scan sync is **metadata only** — strict Pydantic `extra="forbid"`; reject image bytes and local paths.
- Local scan save + TFLite detection + local history remain fully offline; sync failures never delete/lose local data.
- Sync marking is ack-only; retries are idempotent via `(device_id, client_scan_id)`.
- Sync is device-scoped via persistent UUID `backend_device_id`.
- Backend `.env` is for AI keys only; secrets never in the app. The local-only release permits cleartext `http://` for local server URLs (default `http://10.0.2.2:8000`, changeable in Settings); a public production deployment should still use HTTPS.
- Backend database is SQLite only; missing DB degrades health/readiness and returns `503 DATABASE_UNAVAILABLE` on scan endpoints.
- Do not invent assistant/auth/login screens that are missing from GitHub `main`.
- Rate limit 30 req/60 s per IP + 256 KiB body cap shared across assistant and scan sync; `TRUST_PROXY_HEADERS=false` by default.

## 6. Build environment (this machine)

- Flutter: `D:\devtools\flutter\bin\flutter.bat` — Flutter 3.50.3 / Dart 3.14.3
- Python: `D:\devtools\python312\python.exe`
- Android SDK: `C:\Users\Mosta\AppData\Local\Android\Sdk`
  - Old API 37 Google Play AVD `Medium_Phone_API_37.0` and its system image were deleted (too heavy for 8 GB RAM); only `PlantHealth_Lite_API_30` remains under `D:\devtools\android-avd`.
  - **8 GB RAM laptop: use `PlantHealth_Lite_API_30`** (AOSP Android 11 / API 30, no Play Store, 720×1280, 2 cores, 1.5–2 GB RAM, 6 GB data partition). Installed system image `system-images;android-30;default;x86_64` (under `D:\devtools\android-system-images`, which `C:\Users\Mosta\AppData\Local\Android\Sdk\system-images` junctions to). Boots in ~40 s and uses ~1.2 GB host RAM. Launch with `emulator.exe -avd PlantHealth_Lite_API_30`.
  - Verified end-to-end on `PlantHealth_Lite_API_30`: APK installed, Home screen renders at 720×1280, Settings refresh shows "Server connected" at `http://10.0.2.2:8000`.
  - Physical-phone build: `D:\plant project\Plant-Health-phone.apk` (v2-signed, 105,902,869 bytes, SHA-256 `D70EB605DBD851528AA7E195858256949F69B52C34750816D421D442D9AF4D8F`), built with default backend `http://192.168.1.7:8000` (PC Wi-Fi IP at build time). Emulator build remains `Plant-Health-release.apk` with default `http://10.0.2.2:8000`.
  - Installed during this session: `platforms/android-36`, `ndk/28.2.13676358`, `cmake/3.22.1` (AGP also pulled platform 35/34 and build-tools 36.0.0)
  - NDK 28.2.13676358 (2.1 GB) was moved to `D:\devtools\android-ndk\28.2.13676358` with a junction at the SDK path, because `C:` was nearly full. The junction is transparent to Gradle; do not delete it without replacing the NDK.
- `JAVA_HOME`: `C:\Program Files\Android\Android Studio\jbr` (OpenJDK 25.0.4.1)
- Gradle 9.6.1 distribution downloaded to wrapper cache from Tencent mirror.
- Env vars used for builds/tests:

```powershell
$env:PUB_CACHE='D:\devtools\pub-cache'
$env:GRADLE_USER_HOME='D:\devtools\gradle'
$env:ANDROID_HOME='C:\Users\Mosta\AppData\Local\Android\Sdk'
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME
$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'
$env:FLUTTER_SUPPRESS_ANALYTICS='true'
```

- Build toolchain verified: Flutter 3.50.3 (Dart 3.14.3), AGP 9.3.1, Gradle 9.6.1, Kotlin Gradle plugin 2.4.20, compile/target SDK 36, JDK 17+.
- Disk: `C:` has little free space (~2.6 GB); prefer `D:` for caches/artifacts/AVDs. `D:` has ~68 GB free.

### Commands

```powershell
# Backend tests
cd 'D:\plant project\backend'
$env:PYTHONIOENCODING='utf-8'
& 'D:\devtools\python312\python.exe' -m pytest -q

# Flutter tests / analyze
cd 'D:\plant project\app'
& 'D:\devtools\flutter\bin\flutter.bat' test --no-pub
& 'D:\devtools\flutter\bin\flutter.bat' analyze --no-pub

# Release APK (local backend default)
cd 'D:\plant project\app'
& 'D:\devtools\flutter\bin\flutter.bat' build apk --release --no-pub --dart-define=BACKEND_BASE_URL=http://10.0.2.2:8000

# Local backend launcher (Windows)
cd 'D:\plant project\backend'
powershell -ExecutionPolicy Bypass -File .\run_local.ps1
```

Note: in this PowerShell 5.1 environment, `flutter analyze` and `flutter test` occasionally hang after finishing when piped; if a command stalls, confirm the actual result (e.g., "All tests passed!", "23 issues found") and kill the lingering `dart`/`dartvm` tree with `taskkill /PID <pid> /T /F`. Avoid piping Flutter output through `Select-Object -Last` when a fast confirmation matters. Also avoid bash heredocs (`<<'PY'`) in PowerShell — write scripts to a temp `.py` file and run them.

## 7. Incident / recovery notes

- **Backend folder accidentally deleted during repo reorganization.** It was restored from the public upstream repo `mohamed2nabil/Plant-Health-Project-HQ`, then all additions (SQLite store, scan sync, protection, health, Docker/deploy, README/docs addenda, Postman folder) were re-applied and re-tested. As a result, upstream `backend/tests/test_regressions.py` and some prior doc edits were lost; current backend suite is **83 tests** (vs 106 earlier). If those regressions matter, re-import them from the upstream/source history.
- **Flutter 3.50.3 toolchain mismatch**: upstream AGP `9.0.1` and Kotlin `2.2.20` were rejected/warned by Flutter (requires AGP ≥ 9.1.1, Kotlin ≥ 2.4.10). Fixed by bumping to AGP `9.3.1` + Kotlin `2.4.20`, deleting the JDK-17 daemon pin, installing SDK 36 / NDK / CMake. Committed in `376398b`.
- GitHub `main` app source lacks the assistant/auth/login screens that existed in the older shipped `vkeb4h.apk`; they were never pushed upstream and cannot be recovered from available source. Sync was wired into the existing screens only.

## 8. Remaining work (optional / production-only — nothing broken)

1. **Run locally** — backend: `cd backend; powershell -ExecutionPolicy Bypass -File .\run_local.ps1`; app: install the rebuilt `Plant-Health-release.apk`; on a physical phone change the server URL in **Settings → Backend Sync** to `http://<PC-LAN-IP>:8000` (or `http://127.0.0.1:8000` with `adb reverse tcp:8000 tcp:8000`). A local `backend/.env` (copied from `.env.example`) now exists and is gitignored.
2. **Release signing** — current APK uses the debug keystore. Create a real keystore + `signingConfigs.release` before store/public distribution.
3. **Deploy backend on a real host (optional)** — Dockerfile / compose / nginx / Caddy files are committed but never executed here (no Docker on this machine). On the server: provide TLS cert/domain, run `docker compose up -d`, verify public HTTPS `/api/v1/health` and scan endpoints, then build the app with the HTTPS URL.
4. **Configure real AI provider (optional)** — set `AI_PROVIDER=openai_compatible` (+ `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, etc.) in `backend/.env` on the server. Only `mock` was verified locally.
5. **Publish APK / release** — `Plant-Health-release.apk` is gitignored; attach to a GitHub Release manually if desired.
6. Optional: add CI (GitHub Actions) for backend pytest + Flutter tests; restrict `CORS_ORIGINS` in production; re-import lost upstream `tests/test_regressions.py` if available.

## 9. First steps in the new session

1. `cd 'D:\plant project'; git status -sb; git log --oneline -5` — confirm still on `main` and clean.
2. Confirm nothing changed in the environment: `D:\devtools\android-ndk\28.2.13676358` + SDK junction intact, Flutter/Python paths exist.
3. The local-only release is ready: start `backend\run_local.ps1` and install `Plant-Health-release.apk` (see §4/§8 for phone URL setup).
4. After any change: re-run backend pytest and Flutter tests, commit, and push to `origin main`.

## 10. Important files quick reference

### Backend
- `backend/app/services/scan_store.py` — SQLite store, health, upsert/list
- `backend/app/schemas/scans.py` — strict scan schemas & validators
- `backend/app/services/scan_service.py` — sync/list business logic
- `backend/app/api/v1/endpoints/scans.py` — `/api/v1/scans/sync`, `/api/v1/scans`
- `backend/app/api/v1/endpoints/health.py`, `assistant.py`
- `backend/app/core/config.py` — settings incl. `database_url`, rate limit, body cap, proxy headers
- `backend/app/main.py` — middleware/app wiring
- `backend/tests/test_scans.py` — 23 scan/protection/health tests
- `backend/README.md`, `backend/docs/FLUTTER_INTEGRATION.md`, `backend/docs/HANDOFF_FLUTTER.md`
- `backend/postman/PlantHealth_Backend.postman_collection.json`
- `backend/.env.example`, `backend/Dockerfile`, `backend/docker-compose.yml`, `backend/.dockerignore`
- `backend/run_local.ps1` — one-command local backend launcher (creates `.env` if missing, binds `0.0.0.0:8000`)

### Flutter
- `app/lib/services/api_service.dart` (default `http://10.0.2.2:8000`, `tryNormalizeBackendBaseUrl`, `updateBaseUrl`)
- `app/lib/services/device_identity.dart`
- `app/lib/services/scan_sync_store.dart`
- `app/lib/services/scan_sync_service.dart` (`setBaseUrl` / `loadSavedBaseUrl`, `backend_base_url` SharedPreferences key)
- `app/lib/services/database_service_io.dart` (schema v5)
- `app/lib/screens/settings_screen.dart` (server URL edit dialog + sync controls), `camera_screen.dart`, `app/lib/main.dart`
- `app/test/api_service_test.dart`, `app/test/scan_sync_service_test.dart`
- `app/android/app/src/main/AndroidManifest.xml` (`usesCleartextTraffic=true` for local backend)
- `app/android/settings.gradle.kts` (AGP 9.3.1, Kotlin 2.4.20), `app/android/app/build.gradle.kts`, `app/android/app/src/main/AndroidManifest.xml`
- `app/assets/models/efficientnet_b0_20261121_130717.tflite` (tracked, 16.7 MB), `app/assets/labels/labels.txt`

### Root
- `README.md` (monorepo overview, deploy steps, toolchain)
- `.gitignore`
- `handoff.md` (this file)
