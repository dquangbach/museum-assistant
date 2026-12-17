import 'package:flutter/material.dart';

import '../data/museum_api.dart';
import '../models/museum_asset.dart';
import '../models/museum_topic.dart';
import '../data/narration_repository.dart';
import '../models/museum_narration.dart';
import '../services/narration_tts_service.dart';

/// Chi tiết một mục trưng bày, không phải một hiện vật đơn lẻ.
class TopicDetailScreen extends StatefulWidget {
  const TopicDetailScreen({super.key, required this.topicId, this.api});

  final String topicId;
  final MuseumCatalogApi? api;

  @override
  State<TopicDetailScreen> createState() => _TopicDetailScreenState();
}

class _TopicDetailScreenState extends State<TopicDetailScreen> {
  static const _ink = Color(0xFF121212);
  static const _surface = Color(0xFF1A1A1A);
  static const _copper = Color(0xFFEAC0A2);
  static const _muted = Color(0xFF8E8E93);

  late final MuseumCatalogApi _api;
  late final NarrationRepository _narrationRepository;
  late final NarrationTtsService _ttsService;

  List<MuseumNarration> _approvedNarrations = [];
  MuseumNarration? _selectedNarration;
  String _selectedLanguage = 'vi';
  String? _ttsLocale;
  List<Map<String, String>> _voices = [];
  Map<String, String>? _selectedVoice;
  String? _narrationMessage;
  bool _changingNarrationLanguage = false;
  bool _isSpeaking = false;
  bool _isPaused = false;
  MuseumTopic? _topic;
  List<MuseumAsset> _assets = [];
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _api = widget.api ?? MuseumCatalogApi();
    _narrationRepository = NarrationRepository();
    _ttsService = NarrationTtsService();
    _ttsService.setStartHandler(() {
      if (!mounted) return;
      setState(() {
        _isSpeaking = true;
        _isPaused = false;
      });
    });

    _ttsService.setCompletionHandler(() {
      if (!mounted) return;
      setState(() {
        _isSpeaking = false;
        _isPaused = false;
      });
    });

    _ttsService.setPauseHandler(() {
      if (!mounted) return;
      setState(() => _isPaused = true);
    });

    _ttsService.setContinueHandler(() {
      if (!mounted) return;
      setState(() {
        _isSpeaking = true;
        _isPaused = false;
      });
    });

    _ttsService.setErrorHandler((message) {
      if (!mounted) return;
      setState(() {
        _isSpeaking = false;
        _isPaused = false;
        _narrationMessage = 'Không phát được thuyết minh.';
      });
    });

    _load();
    _loadNarrations();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final topic = await _api.getTopic(widget.topicId);
      final assets = await _api.getTopicAssets(widget.topicId);
      if (!mounted) return;
      setState(() {
        _topic = topic;
        _assets = assets;
        _loading = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error.toString();
        _loading = false;
      });
    }
  }

  Future<void> _loadNarrations() async {
    try {
      final allNarrations = await _narrationRepository.loadApprovedNarrations();

      final topicNarrations = allNarrations
          .where((item) => item.topicId == widget.topicId)
          .toList();

      final deviceLanguages = await _ttsService.getAvailableLanguages();

      var selectedLanguage =
          topicNarrations.isEmpty ? 'vi' : topicNarrations.first.language;
      final available = topicNarrations
          .where((item) =>
              _findDeviceLocale(item.language, deviceLanguages) != null)
          .toList();
      if (available.isNotEmpty) {
        selectedLanguage = available.first.language;
      }
      final fallbackToEnglish = selectedLanguage == 'en' &&
          _findDeviceLocale('vi', deviceLanguages) == null;

      MuseumNarration? narration;
      for (final item in topicNarrations) {
        if (item.language.toLowerCase() == selectedLanguage.toLowerCase()) {
          narration = item;
          break;
        }
      }

      final locale = _findDeviceLocale(selectedLanguage, deviceLanguages);
      final voices = locale == null
          ? <Map<String, String>>[]
          : await _ttsService.getVoices(locale);

      if (!mounted) return;

      setState(() {
        _approvedNarrations = topicNarrations;
        _selectedLanguage = selectedLanguage;
        _selectedNarration = narration;
        _ttsLocale = locale;
        _voices = voices;
        _selectedVoice = voices.isEmpty ? null : voices.first;

        if (narration == null) {
          _narrationMessage = 'Mục này chưa có thuyết minh được duyệt.';
        } else if (locale == null) {
          _narrationMessage = 'Thiết bị chưa có giọng đọc cho ngôn ngữ này.';
        } else {
          _narrationMessage = fallbackToEnglish
              ? 'Máy chưa có giọng tiếng Việt. Đã chọn English để bạn nghe thuyết minh.'
              : null;
        }
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _narrationMessage = 'Không tải được nội dung thuyết minh.';
      });
    }
  }

  String? _findDeviceLocale(String language, List<String> deviceLanguages) {
    return NarrationTtsService.findDeviceLocale(language, deviceLanguages);
  }

  Future<void> _playNarration() async {
    final narration = _selectedNarration;
    final locale = _ttsLocale;

    if (narration == null || locale == null) {
      setState(() {
        _narrationMessage ??= 'Chưa có thuyết minh hoặc giọng đọc phù hợp.';
      });
      return;
    }

    final started = await _ttsService.speak(
      text: narration.text,
      language: locale,
      voice: _selectedVoice,
    );

    if (!started && mounted) {
      setState(() {
        _isSpeaking = false;
        _narrationMessage = 'Thiết bị không phát được thuyết minh này.';
      });
    }
  }

  Future<void> _pauseNarration() async {
    await _ttsService.pause();
    if (mounted) setState(() => _isPaused = true);
  }

  Future<void> _resumeNarration() async {
    final narration = _selectedNarration;
    final locale = _ttsLocale;
    if (narration == null || locale == null) return;

    await _ttsService.speak(
      text: narration.text,
      language: locale,
      voice: _selectedVoice,
    );
  }

  Future<void> _stopNarration() async {
    await _ttsService.stop();
    if (!mounted) return;
    setState(() {
      _isSpeaking = false;
      _isPaused = false;
    });
  }

  Future<void> _selectNarrationLanguage(String language) async {
    if (_changingNarrationLanguage) return;
    setState(() => _changingNarrationLanguage = true);
    try {
      await _stopNarration();
      MuseumNarration? narration;
      for (final item in _approvedNarrations) {
        if (item.language == language) {
          narration = item;
          break;
        }
      }
      final locale = _findDeviceLocale(
          language, await _ttsService.getAvailableLanguages());
      final voices = locale == null
          ? <Map<String, String>>[]
          : await _ttsService.getVoices(locale);
      if (!mounted) return;
      setState(() {
        _selectedLanguage = language;
        _selectedNarration = narration;
        _ttsLocale = locale;
        _voices = voices;
        _selectedVoice = voices.isEmpty ? null : voices.first;
        _narrationMessage = narration == null
            ? 'Chưa có thuyết minh được duyệt cho ngôn ngữ này.'
            : locale == null
                ? 'Máy chưa có giọng đọc cho ngôn ngữ này. Hãy thử chọn English hoặc cài thêm giọng đọc trong Cài đặt.'
                : null;
      });
    } catch (_) {
      if (mounted) {
        setState(() =>
            _narrationMessage = 'Không đổi được ngôn ngữ. Vui lòng thử lại.');
      }
    } finally {
      if (mounted) setState(() => _changingNarrationLanguage = false);
    }
  }

  void _openImage(MuseumAsset asset) {
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => Scaffold(
          backgroundColor: Colors.black,
          appBar: AppBar(
            backgroundColor: Colors.black,
            title: Text(asset.originalFilename),
          ),
          body: InteractiveViewer(
            child: Center(
              child: Image.network(
                _api.imageUrl(asset).toString(),
                errorBuilder: (_, __, ___) => const Text(
                  'Không tải được ảnh.',
                  style: TextStyle(color: Colors.white),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: _ink,
      appBar: AppBar(
        title: const Text('Mục trưng bày'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: _copper))
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.wifi_off, color: _copper, size: 36),
                        const SizedBox(height: 12),
                        Text(_error!,
                            textAlign: TextAlign.center,
                            style: const TextStyle(color: _muted)),
                        TextButton(
                            onPressed: _load, child: const Text('Thử lại')),
                      ],
                    ),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _load,
                  color: _copper,
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(20, 10, 20, 32),
                    children: [
                      _hero(),
                      const SizedBox(height: 24),
                      Text(_topic!.id,
                          style: const TextStyle(
                              color: _copper,
                              letterSpacing: 1.6,
                              fontSize: 11)),
                      const SizedBox(height: 8),
                      Text(_topic!.title,
                          style: const TextStyle(
                              color: Colors.white,
                              fontFamily: 'serif',
                              fontSize: 29,
                              height: 1.15)),
                      const SizedBox(height: 18),
                      if (_topic!.reviewStatus != 'verified')
                        const Padding(
                          padding: EdgeInsets.only(bottom: 16),
                          child: Text(
                              'Thông tin đang được đối chiếu với nguồn.',
                              style: TextStyle(color: _muted, fontSize: 12)),
                        ),
                      _section('Giới thiệu', _topic!.summary),
                      _narrationPanel(),
                      if (_topic!.materialsNotes.trim().isNotEmpty)
                        _section('Ghi chú tư liệu', _topic!.materialsNotes),
                      if (_topic!.sourceReference.trim().isNotEmpty)
                        _section('Nguồn', _topic!.sourceReference),
                      const SizedBox(height: 8),
                      Row(children: [
                        const Expanded(
                          child: Text('Ảnh minh họa',
                              style: TextStyle(
                                  color: Colors.white,
                                  fontFamily: 'serif',
                                  fontSize: 22)),
                        ),
                        Text('${_assets.length} ẢNH',
                            style:
                                const TextStyle(color: _muted, fontSize: 10)),
                      ]),
                      const SizedBox(height: 12),
                      if (_assets.isEmpty)
                        const Text('Mục này chưa có ảnh.',
                            style: TextStyle(color: _muted))
                      else
                        LayoutBuilder(
                          builder: (context, constraints) {
                            final columns = constraints.maxWidth >= 600 ? 3 : 2;
                            final width =
                                (constraints.maxWidth - (columns - 1) * 10) /
                                    columns;
                            return Wrap(
                              spacing: 10,
                              runSpacing: 10,
                              children: [
                                for (final asset in _assets)
                                  SizedBox(
                                    width: width,
                                    child: _imageTile(asset),
                                  ),
                              ],
                            );
                          },
                        ),
                    ],
                  ),
                ),
    );
  }

  Widget _hero() => ClipRRect(
        borderRadius: BorderRadius.circular(24),
        child: SizedBox(
          height: 250,
          child: _assets.isEmpty
              ? const ColoredBox(
                  color: _surface,
                  child: Center(
                    child:
                        Icon(Icons.museum_outlined, color: _copper, size: 54),
                  ),
                )
              : Image.network(
                  _api.imageUrl(_assets.first).toString(),
                  fit: BoxFit.cover,
                  errorBuilder: (_, __, ___) => const ColoredBox(
                    color: _surface,
                    child: Center(
                      child: Icon(Icons.broken_image_outlined, color: _copper),
                    ),
                  ),
                ),
        ),
      );

  Widget _section(String title, String text) => Padding(
        padding: const EdgeInsets.only(bottom: 22),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title,
                style: const TextStyle(
                    color: Colors.white,
                    fontSize: 18,
                    fontWeight: FontWeight.w600)),
            const SizedBox(height: 8),
            Text(text.trim().isEmpty ? 'Chưa có mô tả.' : text,
                style:
                    const TextStyle(color: _muted, fontSize: 14, height: 1.55)),
          ],
        ),
      );
  Widget _narrationPanel() {
    final languages =
        _approvedNarrations.map((item) => item.language).toSet().toList();

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Thuyết minh',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
            if (languages.isNotEmpty)
              DropdownButton<String>(
                value: _selectedLanguage,
                isExpanded: true,
                items: languages
                    .map((language) => DropdownMenuItem(
                          value: language,
                          child: Text(
                            language == 'vi'
                                ? 'Tiếng Việt'
                                : language == 'en'
                                    ? 'English'
                                    : language,
                          ),
                        ))
                    .toList(),
                onChanged: _changingNarrationLanguage
                    ? null
                    : (language) {
                        if (language != null) {
                          _selectNarrationLanguage(language);
                        }
                      },
              ),
            if (_voices.length > 1)
              DropdownButton<Map<String, String>>(
                value: _selectedVoice,
                isExpanded: true,
                items: _voices
                    .map((voice) => DropdownMenuItem(
                          value: voice,
                          child: Text(
                            voice['name'] ?? voice['identifier'] ?? 'Giọng đọc',
                          ),
                        ))
                    .toList(),
                onChanged: (voice) => setState(() => _selectedVoice = voice),
              ),
            if (_narrationMessage != null)
              Text(
                _narrationMessage!,
                style: const TextStyle(color: _muted),
              ),
            Wrap(
              spacing: 8,
              children: [
                if (!_changingNarrationLanguage &&
                    _selectedNarration != null &&
                    _ttsLocale != null &&
                    !_isSpeaking &&
                    !_isPaused)
                  ElevatedButton.icon(
                    onPressed: _playNarration,
                    icon: const Icon(Icons.play_arrow),
                    label: const Text('Nghe'),
                  ),
                if (_isSpeaking && !_isPaused)
                  OutlinedButton.icon(
                    onPressed: _pauseNarration,
                    icon: const Icon(Icons.pause),
                    label: const Text('Tạm dừng'),
                  ),
                if (_isPaused)
                  ElevatedButton.icon(
                    onPressed: _resumeNarration,
                    icon: const Icon(Icons.play_arrow),
                    label: const Text('Tiếp tục'),
                  ),
                if (_isSpeaking || _isPaused)
                  TextButton.icon(
                    onPressed: _stopNarration,
                    icon: const Icon(Icons.stop),
                    label: const Text('Dừng'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _imageTile(MuseumAsset asset) => Material(
        color: _surface,
        borderRadius: BorderRadius.circular(14),
        child: InkWell(
          onTap: () => _openImage(asset),
          borderRadius: BorderRadius.circular(14),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AspectRatio(
                  aspectRatio: 1,
                  child: Image.network(
                    _api.imageUrl(asset).toString(),
                    fit: BoxFit.cover,
                    errorBuilder: (_, __, ___) => const Center(
                      child: Icon(Icons.broken_image_outlined, color: _muted),
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.all(9),
                  child: Text(asset.originalFilename,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(color: _muted, fontSize: 10)),
                ),
              ],
            ),
          ),
        ),
      );
  @override
  void dispose() {
    _ttsService.stop();
    super.dispose();
  }
}
