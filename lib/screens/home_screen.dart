import 'package:flutter/material.dart';

import '../data/museum_api.dart';
import '../data/museum_catalog.dart';
import '../models/museum_asset.dart';
import '../models/museum_topic.dart';
import '../state/app_state.dart';
import 'chat_screen.dart';
import 'exhibit_detail_screen.dart';
import 'location_picker_screen.dart';
import 'qr_scanner_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, this.api});

  final MuseumCatalogApi? api;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  static const _ink = Color(0xFF121212);
  static const _surface = Color(0xFF1A1A1A);
  static const _copper = Color(0xFFEAC0A2);
  static const _muted = Color(0xFF8E8E93);

  late final MuseumCatalogApi _api;
  final _searchController = TextEditingController();
  final _scrollController = ScrollController();
  final Map<String, Future<MuseumAsset?>> _covers = {};
  List<MuseumGroup> _groups = [];
  List<MuseumTopic> _topics = [];
  String? _selectedGroupId;
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _api = widget.api ?? MuseumCatalogApi();
    _loadCatalog();
  }

  Future<void> _loadCatalog() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final groups = await _api.getGroups();
      final topics = await _api.getTopics();
      if (!mounted) return;
      setState(() {
        _groups = groups;
        _topics = topics;
        _covers.clear();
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

  Future<MuseumAsset?> _coverFor(String topicId) =>
      _covers.putIfAbsent(topicId, () async {
        final assets = await _api.getTopicAssets(topicId);
        return assets.isEmpty ? null : assets.first;
      });

  void _openTopic(MuseumTopic topic) {
    AppStateScope.of(context).selectExhibit(topic.id, topic.title);
    Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => TopicDetailScreen(topicId: topic.id, api: _api),
      ),
    );
  }

  void _openChat() {
    Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => ChatScreen(api: _api)),
    );
  }

  Future<void> _scanQr() async {
    final result = await Navigator.push<MuseumQrResult>(
      context,
      MaterialPageRoute(builder: (_) => QrScannerScreen(api: _api)),
    );
    if (!mounted || result == null) return;
    if (result.kind == MuseumQrKind.checkpoint) {
      final checkpoint = findMuseumCheckpoint(result.id);
      if (checkpoint == null) return;
      AppStateScope.of(context).updateLocation(checkpoint['name']!, isQr: true);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Đã xác nhận vị trí: ${checkpoint['name']}')),
      );
      return;
    }
    try {
      final topicId = result.kind == MuseumQrKind.topic
          ? result.id
          : await _api.getExhibitTopicId(result.id);
      if (!mounted) return;
      Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => TopicDetailScreen(topicId: topicId, api: _api),
        ),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Không mở được mục: $error')),
      );
    }
  }

  @override
  void dispose() {
    _searchController.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  // Match Vietnamese input with or without accents, including combining marks.
  String _searchText(String value) {
    var result = value.toLowerCase();
    const accents = {
      'a': 'àáạảãâầấậẩẫăằắặẳẵ',
      'e': 'èéẹẻẽêềếệểễ',
      'i': 'ìíịỉĩ',
      'o': 'òóọỏõôồốộổỗơờớợởỡ',
      'u': 'ùúụủũưừứựửữ',
      'y': 'ỳýỵỷỹ',
      'd': 'đ',
    };
    accents.forEach((letter, variants) {
      for (final rune in variants.runes) {
        result = result.replaceAll(String.fromCharCode(rune), letter);
      }
    });
    return result.replaceAll(RegExp(r'[\u0300-\u036f]'), '').trim();
  }

  void _updateFilter({String? groupId, bool clearSearch = false}) {
    setState(() {
      _selectedGroupId = groupId;
      if (clearSearch) _searchController.clear();
    });
    _scrollToTop();
  }

  void _scrollToTop() {
    if (_scrollController.hasClients) _scrollController.jumpTo(0);
  }

  @override
  Widget build(BuildContext context) {
    final query = _searchText(_searchController.text);
    final words = query.split(RegExp(r'\s+')).where((word) => word.isNotEmpty);
    final visibleTopics = _topics.where((topic) {
      if (_selectedGroupId != null && topic.groupId != _selectedGroupId) {
        return false;
      }
      final text = _searchText('${topic.title} ${topic.summary}');
      return words.every(text.contains);
    }).toList();
    final appState = AppStateScope.of(context);
    final compactHeader = MediaQuery.viewInsetsOf(context).bottom > 0 ||
        MediaQuery.sizeOf(context).height < 450;

    return Scaffold(
      backgroundColor: _ink,
      bottomNavigationBar: NavigationBar(
        backgroundColor: _surface,
        indicatorColor: const Color(0xFF40332C),
        selectedIndex: 0,
        onDestinationSelected: (index) {
          FocusScope.of(context).unfocus();
          switch (index) {
            case 0:
              _scrollToTop();
            case 1:
              _scanQr();
            case 2:
              _openChat();
          }
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.explore_outlined, color: _copper),
            selectedIcon: Icon(Icons.explore, color: _copper),
            label: 'Khám phá',
          ),
          NavigationDestination(
            icon: Icon(Icons.qr_code_scanner, color: _copper),
            label: 'Quét QR',
          ),
          NavigationDestination(
            icon: Icon(Icons.chat_bubble_outline, color: _copper),
            label: 'Trợ lý',
          ),
        ],
      ),
      body: SafeArea(
        bottom: false,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: Column(children: [
              if (!compactHeader)
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 8, 12, 0),
                  child: Row(children: [
                    const Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('MUSEO',
                              style: TextStyle(
                                color: _copper,
                                fontFamily: 'serif',
                                fontSize: 22,
                                letterSpacing: 3,
                              )),
                          Text('Bảo tàng Đà Nẵng',
                              style: TextStyle(
                                color: _muted,
                                fontSize: 12,
                              )),
                        ],
                      ),
                    ),
                    IconButton(
                      tooltip:
                          appState.confirmedLocation ?? 'Chọn vị trí tham quan',
                      onPressed: () => Navigator.push(
                          context,
                          MaterialPageRoute(
                            builder: (_) => LocationPickerScreen(api: _api),
                          )),
                      icon: const Icon(Icons.place_outlined, color: _copper),
                    ),
                  ]),
                ),
              if (!compactHeader)
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 18, 20, 12),
                  child: Row(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        const Expanded(
                            child: Text('Khám phá',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontFamily: 'serif',
                                  fontSize: 30,
                                ))),
                        if (!_loading && _error == null)
                          Text('${visibleTopics.length} chủ đề',
                              style: const TextStyle(
                                color: _muted,
                                fontSize: 12,
                              )),
                      ]),
                ),
              Padding(
                padding: EdgeInsets.fromLTRB(20, compactHeader ? 8 : 0, 20, 0),
                child: TextField(
                  controller: _searchController,
                  style: const TextStyle(color: Colors.white),
                  textInputAction: TextInputAction.search,
                  onChanged: (_) {
                    setState(() {});
                    _scrollToTop();
                  },
                  onSubmitted: (_) => FocusScope.of(context).unfocus(),
                  decoration: InputDecoration(
                    hintText: 'Tìm chủ đề…',
                    hintStyle: const TextStyle(color: _muted),
                    prefixIcon: const Icon(Icons.search, color: _copper),
                    suffixIcon: _searchController.text.isEmpty
                        ? null
                        : IconButton(
                            tooltip: 'Xóa tìm kiếm',
                            onPressed: () {
                              setState(_searchController.clear);
                              _scrollToTop();
                            },
                            icon: const Icon(Icons.close, color: _muted),
                          ),
                    filled: true,
                    fillColor: _surface,
                    contentPadding: const EdgeInsets.symmetric(vertical: 12),
                    border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(16),
                        borderSide: const BorderSide(color: Color(0xFF39322D))),
                    enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(16),
                        borderSide: const BorderSide(color: Color(0xFF39322D))),
                  ),
                ),
              ),
              if (_groups.isNotEmpty)
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.fromLTRB(20, 10, 12, 6),
                  child: Row(children: [
                    _groupChip('Tất cả', null),
                    for (final group in _groups)
                      _groupChip(group.title, group.id),
                  ]),
                )
              else
                const SizedBox(height: 16),
              Expanded(
                child: LayoutBuilder(builder: (context, constraints) {
                  final scale = MediaQuery.textScalerOf(context).scale(16) / 16;
                  final columns =
                      constraints.maxWidth < 340 || scale > 1.5 ? 1 : 2;
                  final cardWidth =
                      (constraints.maxWidth - 40 - (columns - 1) * 14) /
                          columns;
                  return RefreshIndicator(
                    onRefresh: _loadCatalog,
                    color: _copper,
                    child: CustomScrollView(
                      controller: _scrollController,
                      physics: const AlwaysScrollableScrollPhysics(),
                      keyboardDismissBehavior:
                          ScrollViewKeyboardDismissBehavior.onDrag,
                      slivers: [
                        if (_loading)
                          const SliverFillRemaining(
                              hasScrollBody: false,
                              child: Center(
                                  child: CircularProgressIndicator(
                                      color: _copper)))
                        else if (_error != null)
                          SliverFillRemaining(
                              hasScrollBody: false, child: _errorCard())
                        else if (visibleTopics.isEmpty)
                          SliverFillRemaining(
                              hasScrollBody: false, child: _emptyState())
                        else
                          SliverPadding(
                            padding: const EdgeInsets.fromLTRB(20, 6, 20, 24),
                            sliver: SliverGrid(
                              gridDelegate:
                                  SliverGridDelegateWithFixedCrossAxisCount(
                                crossAxisCount: columns,
                                crossAxisSpacing: 14,
                                mainAxisSpacing: 16,
                                mainAxisExtent:
                                    cardWidth / 1.12 + 24 + 3 * 22 * scale,
                              ),
                              delegate: SliverChildBuilderDelegate(
                                (context, index) =>
                                    _topicCard(visibleTopics[index]),
                                childCount: visibleTopics.length,
                              ),
                            ),
                          ),
                      ],
                    ),
                  );
                }),
              ),
            ]),
          ),
        ),
      ),
    );
  }

  Widget _errorCard() => Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          const Icon(Icons.wifi_off, color: _copper, size: 36),
          const SizedBox(height: 12),
          const Text('Không tải được danh mục',
              style: TextStyle(color: Colors.white, fontSize: 18)),
          const SizedBox(height: 8),
          const Text('Kiểm tra kết nối mạng rồi thử lại nhé.',
              textAlign: TextAlign.center, style: TextStyle(color: _muted)),
          const SizedBox(height: 12),
          TextButton(onPressed: _loadCatalog, child: const Text('Thử lại')),
        ]),
      );

  Widget _emptyState() => Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          const Icon(Icons.search_off, color: _copper, size: 36),
          const SizedBox(height: 12),
          Text(
              _topics.isEmpty
                  ? 'Chưa có chủ đề trưng bày'
                  : 'Không tìm thấy chủ đề',
              textAlign: TextAlign.center,
              style: const TextStyle(color: Colors.white, fontSize: 18)),
          const SizedBox(height: 8),
          const Text('Thử từ khóa khác hoặc chọn tất cả nhóm.',
              textAlign: TextAlign.center, style: TextStyle(color: _muted)),
          if (_searchController.text.isNotEmpty || _selectedGroupId != null)
            TextButton(
                onPressed: () => _updateFilter(clearSearch: true),
                child: const Text('Xóa bộ lọc')),
        ]),
      );

  Widget _groupChip(String label, String? id) => Padding(
        padding: const EdgeInsets.only(right: 8),
        child: ChoiceChip(
          label: Text(label),
          selected: _selectedGroupId == id,
          onSelected: (_) => _updateFilter(groupId: id),
          showCheckmark: false,
          backgroundColor: _surface,
          selectedColor: _copper,
          shape:
              RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
          labelStyle: TextStyle(color: _selectedGroupId == id ? _ink : _muted),
        ),
      );

  Widget _imagePlaceholder({bool loading = false}) => ColoredBox(
        color: const Color(0xFF302923),
        child: Center(
            child: loading
                ? const SizedBox(
                    width: 22,
                    height: 22,
                    child: CircularProgressIndicator(
                        strokeWidth: 2, color: _copper))
                : const Column(mainAxisSize: MainAxisSize.min, children: [
                    Icon(Icons.image_outlined, color: _copper, size: 30),
                    SizedBox(height: 6),
                    Text('Chưa có ảnh',
                        style: TextStyle(color: _muted, fontSize: 12)),
                  ])),
      );

  Widget _topicCard(MuseumTopic topic) => Semantics(
        label: 'Mở chủ đề ${topic.title}',
        button: true,
        child: Material(
          key: ValueKey(topic.id),
          color: _surface,
          clipBehavior: Clip.antiAlias,
          shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(18),
              side: const BorderSide(color: Color(0xFF322C27))),
          child: InkWell(
            onTap: () {
              FocusScope.of(context).unfocus();
              _openTopic(topic);
            },
            child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AspectRatio(
                    aspectRatio: 1.12,
                    child: FutureBuilder<MuseumAsset?>(
                      future: _coverFor(topic.id),
                      builder: (context, snapshot) {
                        if (snapshot.connectionState != ConnectionState.done) {
                          return _imagePlaceholder(loading: true);
                        }
                        final asset = snapshot.data;
                        if (asset == null) return _imagePlaceholder();
                        return Image.network(
                          _api.imageUrl(asset).toString(),
                          fit: BoxFit.cover,
                          cacheWidth: 600,
                          excludeFromSemantics: true,
                          frameBuilder:
                              (context, child, frame, synchronouslyLoaded) =>
                                  synchronouslyLoaded || frame != null
                                      ? child
                                      : _imagePlaceholder(loading: true),
                          errorBuilder: (_, __, ___) => _imagePlaceholder(),
                        );
                      },
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child: Text(topic.title,
                        maxLines: 3,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                            color: Colors.white,
                            fontFamily: 'serif',
                            fontSize: 16,
                            height: 1.3)),
                  ),
                ]),
          ),
        ),
      );
}
