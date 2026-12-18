# multi_crop_disease_detector

Flutter mobile application for detecting plant diseases using an EfficientNetB0 TensorFlow Lite model with on-device inference.

The model and labels it ships are exported from the companion training repository: [An-Efficient-Multi-Crop-Leaf-Disease-Detection-System](https://github.com/hit1363/An-Efficient-Multi-Crop-Leaf-Disease-Detection-System).

##  Features

### Core Functionality
- **Real-time Disease Detection**: Use camera to capture leaf images and get instant diagnosis
- **Multi-Crop Support**: Detects 67 classes across 16 crops (Tomato, Potato, Corn, Apple, Grape, Banana, Mango, Rice, Sugarcane, Wheat, etc.)
- **Offline Inference**: All processing happens on-device using TensorFlow Lite
- **High Accuracy**: 87.1% test accuracy with an EfficientNetB0 model
- **Fast Performance**: Fully on-device float32 inference, no network round trip

### User Features
- **Scan History**: SQLite database stores all previous scans with timestamps
- **Treatment Recommendations**: Detailed treatment guides (cultural, chemical, biological)
- **Disease Information**: Comprehensive disease descriptions and symptoms
- **Statistics Dashboard**: Track scans by crop, disease frequency, and success rates
- **Image Gallery**: Pick images from gallery for analysis
- **Search & Filter**: Filter history by crop type and search by disease name

### Technical Features
- **Material Design 3**: Modern UI with custom theme
- **Camera Integration**: Live preview with flash control and camera switching
- **Image Preprocessing**: Validation, quality checks, and optimization
- **Result Confidence**: Top-3 predictions with confidence scores
- **Responsive Design**: Optimized for phones and tablets

## Backend sync (optional, offline-first)

Detection, history, guides, and statistics stay fully on-device and work offline.
When a backend is configured, the app also syncs **scan metadata only** (crop name,
disease name/id, confidence, scan time) to it:

- Each local scan gets a stable `client_scan_id` (database schema v5 adds
  `client_scan_id` and `synced_at`; existing rows are backfilled as `legacy-<id>`).
- Pending scans upload in batches of 100 via `POST /api/v1/scans/sync` with an opaque
  UUID v4 `device_id` stored in SharedPreferences.
- Sync runs in the background on app start and after each saved scan, and manually from
  **Settings → Backend Sync → Sync Now** (which also shows server status and the pending
  count). Only server-acknowledged scans are marked synced; failures keep the queue
  for a later retry.
- Image bytes and local file paths are never sent to the backend.

The app is configured for a **local** backend. The default server URL is
`http://10.0.2.2:8000` (Android emulator -> host machine), and release builds allow
cleartext `http://` for local servers.

Change the server URL without rebuilding: **Settings → Backend Sync → tap the server
row** (pencil icon) and enter `http://<PC-LAN-IP>:8000` for a phone on the same Wi-Fi
(or `http://127.0.0.1:8000` after `adb reverse tcp:8000 tcp:8000`). The URL is
persisted on the device; tap the refresh icon to check the server.

The default can also be overridden at build time:

```bash
flutter build apk --release --dart-define=BACKEND_BASE_URL=http://10.0.2.2:8000
# Public deployment over HTTPS:
flutter build apk --release --dart-define=BACKEND_BASE_URL=https://api.yourdomain.com
```

Never put an AI provider API key in the app; keys live only in the backend `.env`.
See `../backend/docs/FLUTTER_INTEGRATION.md` or the backend `README.md` for the API
contract and deployment steps.

> Note: this source tree is the GitHub `main` branch. The previously built APK on the
> other machine contained additional assistant/auth screens that were never pushed to
> GitHub; they are not present here. Backend sync is wired into the existing screens
> (Settings + scan save + app start).

## Model Details

### Supported Crops & Diseases
- The app currently targets the training dataset labels in `assets/labels/labels.txt`
- This project configuration uses **67 classes** (16 crops plus an explicit `Invalid` class)
- If you retrain with a different class set, regenerate `assets/labels/labels.txt` and replace the model in `assets/models/`, then update `MLService.modelAssetPath`

The committed `assets/models/efficientnet_b0_20261121_130717.tflite` and `assets/labels/labels.txt` are byte-for-byte copies of `models/efficientnet_b0_outputs/efficientnet_b0_20261121_130717.tflite` and `models/efficientnet_b0_outputs/class_names.txt` in the training repository.

### Model Performance
- **Architecture**: EfficientNetB0, ImageNet pre-trained, fine-tuned
- **Input**: 224x224 float32 RGB, raw 0-255 (the graph bakes in rescaling and ImageNet normalization)
- **Output**: 67-class softmax
- **Accuracy**: 87.1% on the held-out test split
- **Model Size**: ~16.7 MB (float32, no post-training quantization applied)

Precision/recall/F1 and the per-backbone comparison (MobileNetV1/V2/V3, NASNetMobile,
EfficientNetB0, EfficientNetV2-B0, ShuffleNetV2-0.5) live in the training repository.

### Training Details
- **Training repository**: [An-Efficient-Multi-Crop-Leaf-Disease-Detection-System](https://github.com/hit1363/An-Efficient-Multi-Crop-Leaf-Disease-Detection-System) - dataset preparation, training, comparison and quantization scripts
- **Base Model**: ImageNet pre-trained EfficientNetB0
- **Dataset**: 67 canonical classes over 16 crops, prepared with a deterministic 70/15/15 split
- **Input pipeline**: 224x224 Lanczos center-crop
- **Recipe**: head frozen for 20 epochs, then the top layers unfrozen for 30 fine-tune epochs
- **Optimizer**: Adam (3e-4) with gradient clipping
- **Loss**: categorical cross-entropy with label smoothing

## Updating the model

1. Export the model in the training repository, then copy both artifacts into this app:
   - `models/<arch>_outputs/*.tflite` → `assets/models/`
   - `models/<arch>_outputs/class_names.txt` → `assets/labels/labels.txt`
2. Point `MLService.modelAssetPath` in `lib/services/ml_service_io.dart` at the new file name.
3. Keep `assets/labels/labels.txt` at 67 lines unless you also update the disease/treatment metadata; the app checks the label count against the model output at startup and throws on a mismatch.
4. Run `flutter run` and confirm the startup log prints the expected input/output shapes and label count.

## 📄 License

MIT License - See LICENSE file for details

## 👥 Contributors

Developed as part of a Bachelor's thesis:
**"An Efficient Multi-Crop Leaf Disease Detection System Using Deep Learning"**

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request


## 🔮 Future Enhancements

- [ ] Cloud sync for scan history
- [ ] Crop health tracking over time
- [ ] Community features (share results)
- [ ] Weather integration
- [ ] Fertilizer recommendations
- [ ] Pest detection (beyond diseases)
- [ ] AR visualization of treatments
- [ ] Voice-guided scanning