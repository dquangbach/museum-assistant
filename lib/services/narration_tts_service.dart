import 'package:flutter_tts/flutter_tts.dart';

class NarrationTtsService {
  final FlutterTts _tts = FlutterTts();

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
          (voice) => voice['locale']?.toLowerCase() == language.toLowerCase(),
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
      (item) => item.toLowerCase() == language.toLowerCase(),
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
