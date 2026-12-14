import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:museum_guide_app/data/museum_api.dart';
import 'package:museum_guide_app/models/museum_asset.dart';
import 'package:museum_guide_app/models/museum_topic.dart';
import 'package:museum_guide_app/screens/chat_screen.dart';
import 'package:museum_guide_app/screens/exhibit_detail_screen.dart';
import 'package:museum_guide_app/screens/home_screen.dart';
import 'package:museum_guide_app/state/app_state.dart';

MuseumTopic topic(String id, String group, String title) => MuseumTopic(
      id: id,
      groupId: group,
      title: title,
      summary: 'Tư liệu trưng bày',
      materialsNotes: '',
      sourceReference: '',
      reviewStatus: 'verified',
    );

class HomeApi extends MuseumCatalogApi {
  bool fail = false;
  bool failCovers = false;
  final coversRequested = <String>[];
  final topics = [
    topic('TOPIC038', 'G1', 'Đèn cổ'),
    topic('TOPIC005', 'G2', 'Đà Nẵng thời tiền - sơ sử'),
    topic('TOPIC013', 'G2',
        'Chiến công của Mẹ Nhu và bảy dũng sĩ Thanh Khê (26/12/1968)'),
  ];

  @override
  Future<List<MuseumGroup>> getGroups() async {
    if (fail) throw const MuseumApiException('offline');
    return const [
      MuseumGroup(id: 'G1', title: 'Văn hóa'),
      MuseumGroup(id: 'G2', title: 'Lịch sử')
    ];
  }

  @override
  Future<List<MuseumTopic>> getTopics({String? groupId}) async => topics;

  @override
  Future<MuseumTopic> getTopic(String id) async =>
      topics.firstWhere((t) => t.id == id);

  @override
  Future<List<MuseumAsset>> getTopicAssets(String id) async {
    coversRequested.add(id);
    if (failCovers) throw const MuseumApiException('offline image');
    return [];
  }
}

Future<void> mountHome(
  WidgetTester tester,
  HomeApi api, {
  Size size = const Size(390, 844),
  double textScale = 1,
}) async {
  await tester.binding.setSurfaceSize(size);
  addTearDown(() => tester.binding.setSurfaceSize(null));
  final state = AppState();
  addTearDown(state.dispose);
  await tester.pumpWidget(AppStateScope(
    notifier: state,
    child: MaterialApp(
      theme: ThemeData.dark(useMaterial3: true),
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(textScale)),
        child: child!,
      ),
      home: HomeScreen(api: api),
    ),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
      'Grid has two columns; search without accents combines with group filter',
      (tester) async {
    final api = HomeApi();
    await mountHome(tester, api);
    final first = tester.getTopLeft(find.byKey(const ValueKey('TOPIC038')));
    final second = tester.getTopLeft(find.byKey(const ValueKey('TOPIC005')));
    expect(first.dy, second.dy);
    expect(second.dx, greaterThan(first.dx));
    expect(find.text('3 chủ đề'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'DEN CO');
    await tester.pumpAndSettle();
    expect(find.text('Đèn cổ'), findsOneWidget);
    expect(find.text('Đà Nẵng thời tiền - sơ sử'), findsNothing);
    await tester.tap(find.text('Lịch sử'));
    await tester.pumpAndSettle();
    expect(find.text('Không tìm thấy chủ đề'), findsOneWidget);
    await tester.tap(find.text('Xóa bộ lọc'));
    await tester.pumpAndSettle();
    expect(find.text('3 chủ đề'), findsOneWidget);
    expect(api.coversRequested.where((id) => id == 'TOPIC038').length, 1);
  });

  testWidgets(
      'Card opens correct API topic and bottom action opens global chat',
      (tester) async {
    await mountHome(tester, HomeApi());
    await tester.tap(find.byKey(const ValueKey('TOPIC038')));
    await tester.pumpAndSettle();
    expect(
        tester
            .widget<TopicDetailScreen>(find.byType(TopicDetailScreen))
            .topicId,
        'TOPIC038');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.text('Trợ lý'));
    await tester.pumpAndSettle();
    expect(find.byType(ChatScreen), findsOneWidget);
    expect(find.byType(TopicDetailScreen), findsNothing);
  });

  testWidgets('Catalog retry and cover errors keep Home usable',
      (tester) async {
    final api = HomeApi()..fail = true;
    await mountHome(tester, api);
    expect(find.text('Không tải được danh mục'), findsOneWidget);
    api
      ..fail = false
      ..failCovers = true;
    await tester.tap(find.text('Thử lại'));
    await tester.pumpAndSettle();
    expect(find.text('Đèn cổ'), findsOneWidget);
    expect(find.text('Chưa có ảnh'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Search stays usable with keyboard on a small phone',
      (tester) async {
    await mountHome(tester, HomeApi(), size: const Size(320, 568));
    tester.view.viewInsets = const FakeViewPadding(bottom: 280);
    addTearDown(tester.view.resetViewInsets);
    await tester.enterText(find.byType(TextField), 'den co');
    await tester.pumpAndSettle();
    expect(find.text('Đèn cổ'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final config in [
    (const Size(320, 568), 1.0),
    (const Size(390, 844), 2.0)
  ]) {
    testWidgets('No overflow at ${config.$1}, text scale ${config.$2}',
        (tester) async {
      await mountHome(tester, HomeApi(), size: config.$1, textScale: config.$2);
      await tester.drag(find.byType(CustomScrollView), const Offset(0, -700));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  }
}
