import 'package:flutter_tts/flutter_tts.dart';

class NarrationTtsService {
  final FlutterTts _tts = FlutterTts();

  static String _normalizeLocale(String locale) =>
      locale.replaceAll('_', '-').toLowerCase();

  static String? findDeviceLocale(String language, List<String> locales) {
    final requested = _normalizeLocale(language);
    final preferred = requested == 'en'
        ? 'en-us'
        : requested == 'vi'
            ? 'vi-vn'
            : requested;
    for (final target in [requested, preferred]) {
      for (final locale in locales) {
        if (_normalizeLocale(locale) == target) return locale;
      }
    }
    for (final locale in locales) {
      if (_normalizeLocale(locale).startsWith('$requested-')) return locale;
    }
    return null;
  }

  Future<List<String>> getAvailableLanguages() async {
    final result = await _tts.getLanguages;
    if (result is! List) return [];

    return result.map((language) => language.toString()).toList();
  }

  Future<List<Map<String, String>>> getVoices(String language) async {
    final result = await _tts.getVoices;
    if (result is! List) return [];

    return result
        .whereType<Map>()
        .map((voice) => <String, String>{
              if (voice['name'] != null) 'name': voice['name'].toString(),
              if (voice['locale'] != null) 'locale': voice['locale'].toString(),
              if (voice['identifier'] != null)
                'identifier': voice['identifier'].toString(),
            })
        .where(
          (voice) =>
              _normalizeLocale(voice['locale'] ?? '') ==
              _normalizeLocale(language),
        )
        .toList();
  }

  Future<bool> speak({
    required String text,
    required String language,
    Map<String, String>? voice,
  }) async {
    final availableLanguages = await getAvailableLanguages();
    final languageExists = availableLanguages.any(
      (item) => _normalizeLocale(item) == _normalizeLocale(language),
    );

    if (!languageExists || text.trim().isEmpty) return false;

    await _tts.setLanguage(language);
    await _tts.setSpeechRate(0.45);

    if (voice != null) {
      await _tts.setVoice(voice);
    }

    final result = await _tts.speak(text);
    return result == 1;
  }

  Future<void> pause() async {
    await _tts.pause();
  }

  Future<void> stop() async {
    await _tts.stop();
  }

  void setStartHandler(void Function() handler) {
    _tts.setStartHandler(handler);
  }

  void setCompletionHandler(void Function() handler) {
    _tts.setCompletionHandler(handler);
  }

  void setPauseHandler(void Function() handler) {
    _tts.setPauseHandler(handler);
  }

  void setContinueHandler(void Function() handler) {
    _tts.setContinueHandler(handler);
  }

  void setErrorHandler(void Function(dynamic) handler) {
    _tts.setErrorHandler(handler);
  }
}
