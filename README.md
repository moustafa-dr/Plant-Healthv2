# Plant Health

Offline-first multi-crop plant leaf disease detection system: a Flutter mobile app with on-device TensorFlow Lite inference, an AI Plant Assistant chat screen, a FastAPI backend for health probes / AI assistant / scan-history metadata sync, and the model-training codebase.

## What's included

| Path | Description |
|---|---|
| `app/` | Flutter app (`multi_crop_disease_detector`). On-device EfficientNet-B0 TFLite detection (**67 classes / 16 crops + `Invalid`**), local SQLite scan history, offline disease & treatment encyclopedia, PDF reports (LTR & RTL), **AI Plant Assistant** chat, **4 languages** (`en`, `ar`, `bn`, `ur` with RTL for Arabic & Urdu), **45% confidence / `Invalid` scan filter**, and optional **metadata-only** backend sync. |
| `backend/` | FastAPI backend (Python 3.10+): health probes, AI Plant Assistant (`mock` default or OpenAI-compatible with pooled HTTP client), SQLite-backed idempotent scan-history sync, Urdu/Arabic/Bangla/English script detection, rate-limiting & body-size middleware (proxy-safe `X-Forwarded-For`), Docker + Nginx/Caddy configs. See [`backend/README.md`](backend/README.md). |
| `An-Efficient-Multi-Crop-Leaf-Disease-Detection-System-main/` | Model training, evaluation, comparison, and quantization code that produced the 67-class EfficientNet-B0 TFLite model. |
| `notebooks/` | `plant-health-notebook.ipynb` (PlantVillage + PlantDoc fine-tuning & calibration experiments). |
| `Plant_Health_Project_Guide_AR.pdf` | Arabic project overview guide. |

## Architecture

```text
Flutter App (offline-first)
  ├─ On-device TFLite (EfficientNet-B0, 224×224, 67 classes)  [always offline]
  ├─ Local SQLite history + offline disease/treatment guides   [always offline]
  ├─ 45% confidence + Invalid filter (skips junk from history/sync)
  └─ HTTP(S) client ──▶ FastAPI Backend
                          ├─ GET  /api/v1/health, /health/live, /health/ready
                          ├─ POST /api/v1/assistant/chat  (AI Plant Assistant)
                          ├─ POST /api/v1/scans/sync      (metadata only, idempotent)
                          ├─ GET  /api/v1/scans           (per device, newest first)
                          └─ SQLite scan store (DATABASE_URL)
```

- **Offline-first & private:** Detection, history, statistics, PDF reports, and disease guides work with zero internet. Image bytes and local file paths never leave the phone; AI API keys never leave `backend/.env`.

---

## Simple Quick Start (Linux & Windows)

### Prerequisites
- **Python 3.10+** (for the backend)
- **Flutter SDK 3.50+** + **Android SDK** + **JDK 17+** (for building/running the app)

---

### Step 1 — Start the Backend

#### On Linux
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp -n .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
If you use `ufw` firewall on Linux and want your phone to connect over Wi-Fi, allow port `8000` on your local network:
```bash
sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp
```

#### On Windows (PowerShell)
**One-command launcher** (creates `.env` automatically and binds `0.0.0.0:8000`):
```powershell
cd backend
powershell -ExecutionPolicy Bypass -File .\run_local.ps1
```
Or manually:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
*(Allow Python through Windows Firewall if prompted.)*

#### Verify the backend is running
- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive API docs (Swagger UI): `http://127.0.0.1:8000/docs`
- By default `AI_PROVIDER=mock` requires **no API key**. To use a real LLM (OpenAI, OpenRouter, Groq, Ollama), edit `backend/.env`:
  ```env
  AI_PROVIDER=openai_compatible
  AI_API_KEY=your-key-here
  AI_BASE_URL=https://api.openai.com/v1
  AI_MODEL=gpt-4o-mini
  ```

---

### Step 2 — Run or Build the App for Your Phone

First, find your PC's Wi-Fi IP address:
- **Linux:** `ip -4 addr show | grep "inet "` (e.g. `192.168.1.18`)
- **Windows:** `ipconfig` → look for **IPv4 Address** under Wi-Fi (e.g. `192.168.1.7`)

#### Option A — Build & Install on a Physical Android Phone (Recommended)

**Linux:**
```bash
cd app
flutter pub get
flutter build apk --release --dart-define=BACKEND_BASE_URL=http://<YOUR-PC-IP>:8000
cp build/app/outputs/flutter-apk/app-release.apk ../Plant-Health-phone.apk
```

**Windows (PowerShell):**
```powershell
cd app
flutter pub get
flutter build apk --release --dart-define=BACKEND_BASE_URL=http://<YOUR-PC-IP>:8000
Copy-Item build\app\outputs\flutter-apk\app-release.apk ..\Plant-Health-phone.apk -Force
```

**Install the APK on your phone (pick one):**
1. **Via USB (with USB Debugging enabled):**
   ```bash
   adb install -r Plant-Health-phone.apk
   ```
2. **Over Wi-Fi (no cable needed):**
   From the repository root, start a temporary download server:
   - Linux: `python3 -m http.server 8080 --bind 0.0.0.0`
   - Windows: `python -m http.server 8080 --bind 0.0.0.0`
   Open `http://<YOUR-PC-IP>:8080/Plant-Health-phone.apk` on your phone, download, and install (allow **Install unknown apps** if prompted). Stop the server (`Ctrl+C`) once downloaded.

**Connect & test on your phone:**
1. Open the app → **Settings → Backend Sync** → tap the refresh icon → confirm **Server connected**.
   *(If your PC's IP changes later, tap the pencil icon and enter the new `http://<YOUR-PC-IP>:8000` — no rebuild needed.)*
2. **USB-only alternative (if Wi-Fi blocks device-to-device traffic):** run `adb reverse tcp:8000 tcp:8000` on your PC, then set the server URL in **Settings → Backend Sync** to `http://127.0.0.1:8000`.
3. Scan a leaf from **Home**, view results (or tap **Ask AI Assistant**), switch languages (`English`, `العربية`, `বাংলা`, `اردو`), and tap any past scan in **History** to reopen its full report.

#### Option B — Run on an Android Emulator
The app defaults to `http://10.0.2.2:8000` (Android emulator's alias for your PC's `localhost`):
```bash
cd app
flutter pub get
flutter run
```
For laptops with 8 GB RAM, use a lightweight AOSP Android 11 (API 30) AVD (no Play Store, 720×1280, 2 cores, 1.5 GB RAM):
```bash
sdkmanager "system-images;android-30;default;x86_64"
echo no | avdmanager create avd -n PlantHealth_Lite_API_30 -k "system-images;android-30;default;x86_64" -d pixel_2 --force
```

---

## Running Automated Tests

#### Backend (Linux & Windows)
```bash
cd backend
# Linux:   .venv/bin/pytest -q
# Windows: .\.venv\Scripts\python -m pytest -q
```
Expected: **88 passed** (health, assistant, scan sync, providers, errors, and regression tests).

#### Flutter App (Linux & Windows)
```bash
cd app
flutter test
flutter analyze --no-pub
```
- **83** unit/widget tests cover API contracts, offline-first sync, AI Assistant UI, Arabic/Bangla/Urdu/English localization parity, 45% confidence & `Invalid` filtering, disease data integrity, and responsive layouts.
- *(Note: `test/ml_service_test.dart` requires the native TFLite shared library, which is bundled in Android APKs and skipped/unavailable on desktop hosts without `libtensorflowlite_c`.)*

---

## Production Deployment (Docker + HTTPS)

1. Point a domain at your server (ports `80`/`443` open).
2. Configure and start the backend:
   ```bash
   cd backend
   cp .env.example .env   # set AI_PROVIDER, AI_API_KEY, and CORS_ORIGINS
   docker compose up -d --build
   ```
   Binds `127.0.0.1:8000` and persists SQLite on the `plant_health_data` volume (`/data/plant_health.db`).
3. Put Nginx or Caddy in front using `backend/deploy/nginx.conf.example` or `backend/deploy/Caddyfile.example`.
4. Build the release APK with your HTTPS URL and a real release signing keystore:
   ```bash
   cd app
   flutter build apk --release --dart-define=BACKEND_BASE_URL=https://api.yourdomain.com
   ```

See [`backend/README.md`](backend/README.md), [`backend/docs/FLUTTER_INTEGRATION.md`](backend/docs/FLUTTER_INTEGRATION.md), and [`backend/docs/HANDOFF_FLUTTER.md`](backend/docs/HANDOFF_FLUTTER.md) for full API details.

## Notes
- Release builds currently use the debug signing keystore and `usesCleartextTraffic="true"` for local Wi-Fi testing; configure a release keystore and HTTPS before store publication.
- Verified toolchain: Flutter `3.50.3` (Dart `3.14.3`), AGP `9.3.1`, Gradle `9.6.1`, Kotlin `2.4.20`, compile/target SDK `36`, JDK `17+`, Python `3.12`/`3.14`.
