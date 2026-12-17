import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:museum_guide_app/data/museum_api.dart';
import 'package:museum_guide_app/data/narration_repository.dart';
import 'package:museum_guide_app/models/museum_asset.dart';
import 'package:museum_guide_app/models/museum_topic.dart';
import 'package:museum_guide_app/screens/exhibit_detail_screen.dart';
import 'package:museum_guide_app/services/narration_tts_service.dart';

class NarrationApi extends MuseumCatalogApi {
  @override
  Future<MuseumTopic> getTopic(String id) async => MuseumTopic(
        id: id,
        groupId: 'G1',
        title: 'Đèn cổ',
        summary: 'Giới thiệu đèn cổ.',
        materialsNotes: '',
        sourceReference: '',
        reviewStatus: 'verified',
      );
  @override
  Future<List<MuseumAsset>> getTopicAssets(String id) async => [];
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('flutter_tts');
  var deviceLanguages = <String>[];
  final calls = <MethodCall>[];
  setUp(() {
    calls.clear();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      if (call.method == 'getLanguages') return deviceLanguages;
      if (call.method == 'getVoices') {
        return [
          for (final locale in deviceLanguages)
            {
              'name': 'Voice $locale',
              'locale': locale,
              'identifier': 'test-$locale'
            },
        ];
      }
      return 1;
    });
  });
  tearDown(() => TestDefaultBinaryMessengerBinding
      .instance.defaultBinaryMessenger
      .setMockMethodCallHandler(channel, null));

  Future<void> mount(WidgetTester tester) async {
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.runAsync(() async {
      await tester.pumpWidget(MaterialApp(
          home: TopicDetailScreen(
        topicId: 'TOPIC038',
        api: NarrationApi(),
      )));
      // Allow the platform asset loader to complete its real I/O.
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byType(DropdownButton<String>),
      180,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
  }

  test('All 38 topics have Vietnamese and English narration', () async {
    final rows = await NarrationRepository().loadApprovedNarrations();
    for (var i = 1; i <= 38; i++) {
      final id = 'TOPIC${i.toString().padLeft(3, '0')}';
      final translations = rows.where((n) => n.topicId == id).toList();
      expect(translations.map((n) => n.language).toSet(), {'vi', 'en'});
      expect(translations.length, 2);
      expect(translations.every((n) => n.text.trim().isNotEmpty), isTrue);
    }
  });

  test('Locale matching supports underscores, English variants, and no voice',
      () {
    expect(NarrationTtsService.findDeviceLocale('en', ['en_GB', 'en_US']),
        'en_US');
    expect(NarrationTtsService.findDeviceLocale('en', ['en-GB']), 'en-GB');
    expect(NarrationTtsService.findDeviceLocale('vi', ['en-US']), isNull);
  });

  testWidgets('English-only device auto-selects and speaks real English text',
      (tester) async {
    deviceLanguages = ['en_US'];
    await mount(tester);
    expect(
        tester
            .widget<DropdownButton<String>>(find.byType(DropdownButton<String>))
            .value,
        'en');
    expect(find.textContaining('Đã chọn English'), findsOneWidget);
    await tester.tap(find.text('Nghe'));
    await tester.pumpAndSettle();
    expect(
        calls.lastWhere((c) => c.method == 'setLanguage').arguments, 'en_US');
    final spoken =
        calls.lastWhere((c) => c.method == 'speak').arguments as String;
    expect(spoken, startsWith('The Ancient Lamps section'));
    await tester.tap(find.byType(DropdownButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Tiếng Việt').last);
    await tester.pumpAndSettle();
    expect(find.text('Nghe'), findsNothing);
    expect(find.textContaining('Hãy thử chọn English'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'Device with both voices defaults to Vietnamese and can switch to English',
      (tester) async {
    deviceLanguages = ['vi-VN', 'en-GB'];
    await mount(tester);
    expect(
        tester
            .widget<DropdownButton<String>>(find.byType(DropdownButton<String>))
            .value,
        'vi');
    await tester.tap(find.byType(DropdownButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('English').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nghe'));
    await tester.pumpAndSettle();
    expect(
        calls.lastWhere((c) => c.method == 'setLanguage').arguments, 'en-GB');
    expect(calls.where((c) => c.method == 'stop'), isNotEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Missing both voices disables playback without crashing',
      (tester) async {
    deviceLanguages = [];
    await mount(tester);
    expect(find.text('Nghe'), findsNothing);
    expect(find.textContaining('Thiết bị chưa có giọng đọc'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
