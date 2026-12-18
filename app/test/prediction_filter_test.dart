import 'package:flutter_test/flutter_test.dart';
import 'package:multi_crop_disease_detector/models/prediction.dart';

void main() {
  group('Prediction confidence & Invalid gating', () {
    test('rejects Invalid label regardless of confidence', () {
      final invalidHigh = Prediction(label: 'Invalid', confidence: 0.99);
      final invalidLower = Prediction(label: ' invalid ', confidence: 0.80);

      expect(invalidHigh.isInvalid, isTrue);
      expect(invalidHigh.isReliable, isFalse);
      expect(invalidLower.isInvalid, isTrue);
      expect(invalidLower.isReliable, isFalse);
    });

    test('rejects predictions below minValidConfidence', () {
      final low = Prediction(
        label: 'Jackfruit___Algal_Leaf_Spot',
        confidence: 0.05,
      );
      final borderBelow = Prediction(
        label: 'Tomato___Early_blight',
        confidence: minValidConfidence - 0.001,
      );

      expect(low.isInvalid, isFalse);
      expect(low.isReliable, isFalse);
      expect(borderBelow.isReliable, isFalse);
    });

    test('accepts valid crop predictions at or above minValidConfidence', () {
      final borderAt = Prediction(
        label: 'Tomato___Early_blight',
        confidence: minValidConfidence,
      );
      final high = Prediction(
        label: 'Tomato___healthy',
        confidence: 0.94,
      );

      expect(borderAt.isInvalid, isFalse);
      expect(borderAt.isReliable, isTrue);
      expect(high.isReliable, isTrue);
    });
  });
}
