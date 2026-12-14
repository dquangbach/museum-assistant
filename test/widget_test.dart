import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:museum_guide_app/data/museum_api.dart';
import 'package:museum_guide_app/models/museum_asset.dart';
import 'package:museum_guide_app/models/museum_topic.dart';
import 'package:museum_guide_app/screens/chat_screen.dart';
import 'package:museum_guide_app/screens/home_screen.dart';
import 'package:museum_guide_app/state/app_state.dart';

class FakeCatalogApi extends MuseumCatalogApi {
  @override
  Future<List<MuseumGroup>> getGroups() async =>
      [const MuseumGroup(id: 'GROUP01', title: 'Lịch sử Đà Nẵng')];

  @override
  Future<List<MuseumTopic>> getTopics({String? groupId}) async => [
        const MuseumTopic(
          id: 'TOPIC005',
          groupId: 'GROUP01',
          title: 'Đà Nẵng thời tiền - sơ sử',
          summary: 'Giới thiệu chủ đề.',
          materialsNotes: '',
          sourceReference: '',
          reviewStatus: 'needs_review',
        ),
      ];

  @override
  Future<List<MuseumAsset>> getTopicAssets(String id) async => [];

  @override
  Future<MuseumChatResponse> askQuestion(String question,
          {String? topicId}) async =>
      const MuseumChatResponse(
        answer: 'Người cổ tại Bàu Dũ sinh sống bằng săn bắt và hái lượm.',
        answered: true,
        model: 'gemini-4-hydrogen',
        sources: [
          MuseumChatSource(
            chunkId: 'TOPIC005_S02_C01',
            topicId: 'TOPIC005',
            title: 'Đà Nẵng thời tiền - sơ sử',
            sectionTitle: 'Di chỉ Bàu Dũ',
          ),
        ],
      );
}

void main() {
  testWidgets('Trang chủ hiển thị mục từ API thay cho hiện vật demo',
      (tester) async {
    final appState = AppState();
    addTearDown(appState.dispose);
    await tester.pumpWidget(
      AppStateScope(
        notifier: appState,
        child: MaterialApp(home: HomeScreen(api: FakeCatalogApi())),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Đà Nẵng thời tiền - sơ sử'), findsWidgets);
    expect(find.text('Lịch sử Đà Nẵng'), findsWidgets);
    expect(find.text('Trống đồng Đông Sơn'), findsNothing);
  });

  testWidgets('Màn hình chat hiển thị văn bản sạch và thẻ chủ đề liên quan',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(home: ChatScreen(api: FakeCatalogApi())),
    );
    await tester.enterText(
      find.byType(TextField),
      'Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?',
    );
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(
      find.text('Người cổ tại Bàu Dũ sinh sống bằng săn bắt và hái lượm.'),
      findsOneWidget,
    );
    expect(find.text('Chủ đề liên quan'), findsOneWidget);
    expect(find.text('Đà Nẵng thời tiền - sơ sử'), findsOneWidget);
    expect(find.textContaining('TOPIC005_S02_C01'), findsNothing);
  });
}
