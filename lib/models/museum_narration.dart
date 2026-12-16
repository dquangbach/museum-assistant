class MuseumNarration {
  final String topicId;
  final String language;
  final String text;
  final String reviewStatus;
  final String sourceReference;

  const MuseumNarration({
    required this.topicId,
    required this.language,
    required this.text,
    required this.reviewStatus,
    required this.sourceReference,
  });

  bool get isApproved => reviewStatus == 'approved';

  factory MuseumNarration.fromJson(Map<String, dynamic> json) {
    return MuseumNarration(
      topicId: json['topic_id'] as String,
      language: json['language'] as String,
      text: json['text'] as String,
      reviewStatus: json['review_status'] as String,
      sourceReference: json['source_reference'] as String,
    );
  }
}