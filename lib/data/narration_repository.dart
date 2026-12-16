import 'dart:convert';

import 'package:flutter/services.dart';

import '../models/museum_narration.dart';

class NarrationRepository {
  static const _assetPath = 'assets/narration/narrations.json';

  Future<List<MuseumNarration>> loadApprovedNarrations() async {
    final jsonText = await rootBundle.loadString(_assetPath);
    final decoded = jsonDecode(jsonText);

    if (decoded is! List) {
      throw const FormatException(
        'Danh sách narration phải là một JSON array.',
      );
    }

    return decoded
        .map(
          (item) => MuseumNarration.fromJson(
            item as Map<String, dynamic>,
          ),
        )
        .where((narration) => narration.isApproved)
        .toList();
  }

  Future<MuseumNarration?> findApproved({
    required String topicId,
    required String language,
  }) async {
    final narrations = await loadApprovedNarrations();

    for (final narration in narrations) {
      if (narration.topicId == topicId &&
          narration.language.toLowerCase() == language.toLowerCase()) {
        return narration;
      }
    }

    return null;
  }
}