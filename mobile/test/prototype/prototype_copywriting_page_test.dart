import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kouboo/features/projects/models/project.dart';
import 'package:kouboo/features/projects/project_service.dart';
import 'package:kouboo/features/prototype/pages/prototype_copywriting_page.dart';
import 'package:kouboo/features/prototype/pages/prototype_extract_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';
import 'package:mockito/mockito.dart';

import '../projects/project_service_test.mocks.dart';

void main() {
  testWidgets('copywriting page validates required product and length',
      (tester) async {
    final store = PrototypeStore(initialState: emptyPrototypeState());
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeCopywritingPage()),
      ),
    );

    await tester.tap(find.text('立即生成'));
    await tester.pump();
    await tester.drag(find.byType(ListView), const Offset(0, -600));
    await tester.pump();
    expect(find.text('请填写产品名称'), findsOneWidget);

    await tester.drag(find.byType(ListView), const Offset(0, 600));
    await tester.pump();
    await tester.enterText(find.byType(TextField).first, 'Coffee');
    await tester.drag(find.byType(ListView), const Offset(0, -600));
    await tester.pump();
    final lengthField = find.byWidgetPredicate(
      (widget) =>
          widget is TextField &&
          widget.decoration?.labelText == '字数限制（50-2000）',
    );
    await tester.enterText(lengthField, '49');
    await tester.tap(find.text('立即生成'));
    await tester.pump();
    expect(find.text('字数限制需在 50 到 2000 之间'), findsOneWidget);
  });

  testWidgets('extract flow labels the former audio entry as AI copywriting',
      (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypePreviewModeProvider.overrideWithValue(true)],
        child: const MaterialApp(home: PrototypeExtractPage()),
      ),
    );
    expect(find.text('AI 文案定制'), findsOneWidget);
    expect(find.text('本地音频'), findsNothing);
  });

  test('generated copy replaces only the current draft script', () async {
    final apiClient = MockApiClient();
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: {
          'id': 7,
          'owner_user_id': 2,
          'title': 'New project',
          'config_json': '{"schema_version":1}',
          'config_version': 1,
          'output_asset_id': null,
          'output_expires_at': null,
          'created_at': '2026-08-17T00:00:00Z',
          'updated_at': '2026-08-17T00:00:00Z',
        },
      ),
    );
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects/7/copywriting',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/copywriting'),
        statusCode: 202,
        data: {'id': 88, 'status': 'pending'},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/88')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/88'),
        statusCode: 200,
        data: {
          'status': 'completed',
          'output_data':
              '{"generated_text":"Real marketing copy","confidence":0.9}',
        },
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    final ok = await store.generateMarketingCopy(
      const CopywritingBrief(
        template: 'douyin_short_video',
        maxLength: 200,
        productName: 'Coffee',
      ),
    );

    expect(ok, isTrue);
    expect(store.state.draft.script, 'Real marketing copy');
    expect(store.state.syncStatus, SyncStatus.synced);
  });

  test('copywriting failure never exposes a raw DioException', () async {
    final apiClient = MockApiClient();
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: {
          'id': 7,
          'owner_user_id': 2,
          'title': 'New project',
          'config_json': '{"schema_version":1}',
          'config_version': 1,
          'output_asset_id': null,
          'output_expires_at': null,
          'created_at': '2026-08-17T00:00:00Z',
          'updated_at': '2026-08-17T00:00:00Z',
        },
      ),
    );
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects/7/copywriting',
        data: anyNamed('data'),
      ),
    ).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/projects/7/copywriting'),
        response: Response<void>(
          requestOptions: RequestOptions(path: '/projects/7/copywriting'),
          statusCode: 404,
        ),
        type: DioExceptionType.badResponse,
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    final ok = await store.generateMarketingCopy(
      const CopywritingBrief(
        template: 'douyin_short_video',
        maxLength: 200,
        productName: 'Coffee',
      ),
    );

    expect(ok, isFalse);
    expect(store.state.syncError, '生成失败，请稍后重试');
    expect(store.state.syncError, isNot(contains('DioException')));
  });
}
