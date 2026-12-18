/// Request and response models for `POST /api/v1/assistant/chat`.

class AssistantTopPrediction {
  const AssistantTopPrediction({
    required this.disease,
    this.diseaseId,
    this.confidence,
  });

  final String disease;
  final String? diseaseId;
  final double? confidence;

  Map<String, Object?> toJson() => {
    'disease': disease,
    if (diseaseId != null && diseaseId!.trim().isNotEmpty)
      'disease_id': diseaseId!.trim(),
    if (confidence != null) 'confidence': confidence!.clamp(0.0, 1.0),
  };
}

class AssistantContext {
  const AssistantContext({
    this.crop,
    this.disease,
    this.diseaseId,
    this.confidence,
    this.topPredictions = const [],
  });

  final String? crop;
  final String? disease;
  final String? diseaseId;
  final double? confidence;
  final List<AssistantTopPrediction> topPredictions;

  bool get hasDetection =>
      (disease != null && disease!.trim().isNotEmpty) ||
      topPredictions.isNotEmpty;

  Map<String, Object?> toJson() {
    final map = <String, Object?>{};
    final trimmedCrop = crop?.trim();
    if (trimmedCrop != null && trimmedCrop.isNotEmpty) {
      map['crop'] = trimmedCrop;
    }
    final trimmedDisease = disease?.trim();
    if (trimmedDisease != null && trimmedDisease.isNotEmpty) {
      map['disease'] = trimmedDisease;
    }
    final trimmedDiseaseId = diseaseId?.trim();
    if (trimmedDiseaseId != null && trimmedDiseaseId.isNotEmpty) {
      map['disease_id'] = trimmedDiseaseId;
    }
    if (confidence != null) {
      map['confidence'] = confidence!.clamp(0.0, 1.0);
    }
    if (topPredictions.isNotEmpty) {
      map['top_predictions'] = [
        for (final item in topPredictions.take(3)) item.toJson(),
      ];
    }
    return map;
  }
}

class AssistantMessage {
  const AssistantMessage({
    required this.role,
    required this.content,
    this.provider,
  });

  /// `'user'` or `'assistant'`.
  final String role;
  final String content;
  final String? provider;

  bool get isUser => role == 'user';

  Map<String, String> toHistoryJson() => {'role': role, 'content': content};
}

class AssistantReply {
  const AssistantReply({
    required this.reply,
    required this.language,
    required this.provider,
    this.suggestedQuestions = const [],
  });

  final String reply;
  final String language;
  final String provider;
  final List<String> suggestedQuestions;

  factory AssistantReply.fromJson(Map<String, dynamic> json) {
    final rawSuggestions = json['suggested_questions'];
    final suggestions = <String>[];
    if (rawSuggestions is List) {
      for (final item in rawSuggestions) {
        if (item is String && item.trim().isNotEmpty) {
          suggestions.add(item.trim());
        }
      }
    }
    return AssistantReply(
      reply: (json['reply'] as String? ?? '').trim(),
      language: (json['language'] as String? ?? 'en').trim(),
      provider: (json['provider'] as String? ?? 'unknown').trim(),
      suggestedQuestions: List.unmodifiable(suggestions),
    );
  }
}
