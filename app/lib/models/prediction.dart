/// Minimum top-1 probability required before a scan is treated as a reliable
/// leaf detection and persisted to local history / backend sync.
const double minValidConfidence = 0.45;

class Prediction {
  Prediction({required this.label, required this.confidence});

  final String label;
  final double confidence;

  String get confidencePercent => '${(confidence * 100).toStringAsFixed(1)}%';

  bool get isInvalid => label.trim().toLowerCase() == 'invalid';

  bool get isReliable => !isInvalid && confidence >= minValidConfidence;
}
