import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';
import 'package:kouboo/app.dart';
import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/auth/auth_provider.dart';
import 'package:kouboo/features/imports/import_service.dart';
import 'package:kouboo/features/projects/project_service.dart'
    show ProjectService;
import 'package:kouboo/features/projects/models/project.dart'
    show ProjectStatus, RewriteStyle;
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_shell.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';
import 'package:kouboo/features/prototype/pages/prototype_extract_page.dart';
import 'package:kouboo/features/prototype/pages/prototype_generation_pages.dart';
import 'package:kouboo/features/prototype/pages/prototype_library_pages.dart';
import 'package:kouboo/features/prototype/pages/prototype_resource_preview.dart';
import 'package:kouboo/features/prototype/pages/prototype_script_page.dart';
import '../projects/project_service_test.mocks.dart';
import '../auth/auth_provider_test.mocks.dart';

Future<void> openExtract(WidgetTester tester) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [prototypePreviewModeProvider.overrideWithValue(true)],
      child: const KoubooApp(),
    ),
  );
  await tester.tap(find.text('AI 智能成片'));
  await tester.pumpAndSettle();
  await tester.enterText(find.byType(TextField), 'https://v.douyin.com/demo');
  await tester.tap(find.widgetWithText(FilledButton, '提取文案'));
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(FilledButton, '下一步'));
  await tester.pumpAndSettle();
}

Future<void> openProduction(WidgetTester tester) async {
  await openExtract(tester);
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(FilledButton, '下一步'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('invalid Douyin text never substitutes the fixture script',
      (tester) async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/imports/douyin',
      data: {'share_text': '哈哈哈', 'transcript_only': true},
      options: anyNamed('options'),
    )).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/imports/douyin'),
        response: Response<Map<String, dynamic>>(
          requestOptions: RequestOptions(path: '/imports/douyin'),
          statusCode: 400,
          data: const {
            'detail': {'message': '未在文本中找到有效的 URL'},
          },
        ),
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        null,
        ImportService(apiClient),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeExtractPage()),
      ),
    );

    await tester.enterText(find.byType(TextField), '哈哈哈');
    await tester.tap(find.widgetWithText(FilledButton, '提取文案'));
    await tester.pumpAndSettle();

    verify(apiClient.post<Map<String, dynamic>>(
      '/imports/douyin',
      data: {'share_text': '哈哈哈', 'transcript_only': true},
      options: anyNamed('options'),
    )).called(1);
    expect(store.state.extraction.completed, isFalse);
    expect(store.state.draft.script, isEmpty);
    expect(store.state.extraction.error, '未在文本中找到有效的 URL');
  });

  testWidgets('remote extraction reports an unavailable coordinator',
      (tester) async {
    final store = PrototypeStore(initialState: emptyPrototypeState());
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeExtractPage()),
      ),
    );

    await tester.enterText(
      find.byType(TextField),
      'https://v.douyin.com/example/',
    );
    await tester.tap(find.widgetWithText(FilledButton, '提取文案'));
    await tester.pumpAndSettle();

    expect(store.state.extraction.completed, isFalse);
    expect(store.state.draft.script, isEmpty);
    expect(store.state.extraction.error, '后端服务初始化失败，请重新登录后重试');
  });

  test('remote rewrite never falls back when the coordinator is unavailable',
      () async {
    final store = PrototypeStore(
      initialState: emptyPrototypeState().copyWith(
        draft: emptyPrototypeState().draft.copyWith(script: '真实文案'),
      ),
    );

    await store.previewRewriteRemote(RewriteStyle.casual);

    expect(store.state.rewritePreview, isNull);
    expect(store.state.syncStatus, SyncStatus.error);
    expect(store.state.syncError, '后端服务初始化失败，请重新登录后重试');
  });

  testWidgets('authenticated extraction shows the backend transcription',
      (tester) async {
    final fixtureScript = demoPrototypeState().draft.script;
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        remoteMode: true,
        extraction: const ExtractionState(
          source: ExtractSource.douyin,
          sourceValue: 'https://v.douyin.com/real',
          completed: true,
        ),
        draft: demoPrototypeState().draft.copyWith(
              script: 'Backend transcription only.',
            ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeExtractPage()),
      ),
    );

    expect(find.text('Backend transcription only.'), findsOneWidget);
    expect(find.text(fixtureScript), findsNothing);
  });

  testWidgets('authenticated libraries render backend empty states',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        remoteMode: true,
        projects: const [],
        assets: const [],
        libraryStatus: SyncStatus.synced,
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeProjectsPage()),
      ),
    );

    expect(find.text('还没有项目'), findsOneWidget);
    expect(find.text('夏日新品口播'), findsNothing);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeResourcesPage()),
      ),
    );
    expect(find.text('还没有资源'), findsOneWidget);
    expect(find.text('林沁'), findsNothing);
  });

  testWidgets('resource library has three numbered preview categories',
      (tester) async {
    final store = PrototypeStore(
      initialState: emptyPrototypeState().copyWith(
        remoteMode: true,
        libraryStatus: SyncStatus.synced,
        assets: const [
          PrototypeAsset(
            id: 'v2',
            name: 'voice-new.wav',
            kind: PrototypeAssetKind.voice,
            description: '克隆声音',
            librarySequence: 2,
            mimeType: 'audio/wav',
          ),
          PrototypeAsset(
            id: 'v-old',
            name: 'legacy-voice.wav',
            kind: PrototypeAssetKind.voice,
            description: '克隆声音',
            mimeType: 'audio/wav',
          ),
          PrototypeAsset(
            id: 'a1',
            name: 'avatar.mp4',
            kind: PrototypeAssetKind.avatar,
            description: '数字人物',
            librarySequence: 1,
            mimeType: 'video/mp4',
            thumbnailUrl: 'https://cdn.example/avatar-first-frame.jpg',
          ),
          PrototypeAsset(
            id: 'm2',
            name: 'material.mp4',
            kind: PrototypeAssetKind.video,
            description: '画面素材',
            librarySequence: 2,
            mimeType: 'video/mp4',
          ),
          PrototypeAsset(
            id: 'm1',
            name: 'material.jpg',
            kind: PrototypeAssetKind.image,
            description: '画面素材',
            librarySequence: 1,
            mimeType: 'image/jpeg',
          ),
        ],
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeResourcesPage()),
      ),
    );

    expect(find.text('音频'), findsOneWidget);
    expect(find.text('数字人'), findsOneWidget);
    expect(find.text('素材'), findsOneWidget);
    expect(find.text('全部'), findsNothing);
    expect(find.text('音频 2'), findsOneWidget);
    expect(find.text('legacy-voice.wav'), findsOneWidget);
    expect(find.byKey(const Key('resource-audio-list')), findsOneWidget);

    await tester.tap(find.text('数字人'));
    await tester.pump();
    expect(find.byKey(const Key('resource-grid')), findsOneWidget);
    expect(find.byKey(const Key('resource-thumbnail-a1')), findsOneWidget);

    await tester.tap(find.text('素材'));
    await tester.pump();
    expect(find.text('上传素材'), findsOneWidget);
    expect(find.text('素材 2'), findsOneWidget);
    expect(find.text('素材 1'), findsOneWidget);
  });

  testWidgets('resource preview resolves at most twice before unavailable',
      (tester) async {
    var resolves = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: PrototypeResourcePreview(
          mimeType: 'image/jpeg',
          resolveUrl: () async {
            resolves++;
            throw StateError('expired');
          },
        ),
      ),
    );

    await tester.pumpAndSettle();

    expect(resolves, 2);
    expect(find.text('资源不可用'), findsOneWidget);
  });

  testWidgets('expired image URL is refreshed once before unavailable',
      (tester) async {
    var resolves = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: PrototypeResourcePreview(
          mimeType: 'image/jpeg',
          resolveUrl: () async =>
              'https://expired.invalid/image-${++resolves}.jpg',
        ),
      ),
    );

    await tester.pumpAndSettle();

    expect(resolves, 2);
    expect(find.text('资源不可用'), findsOneWidget);
  });

  testWidgets('projects render as two-column portrait cover cards',
      (tester) async {
    final store = PrototypeStore(
      initialState: emptyPrototypeState().copyWith(
        remoteMode: true,
        libraryStatus: SyncStatus.synced,
        projects: [
          PrototypeProjectSummary(
            id: '42',
            title: '完成作品',
            status: ProjectStatus.completed,
            outputAssetId: 99,
            updatedAt: DateTime(2026, 8, 13),
            coverUrl: 'https://cdn.example/project-42.jpg',
          ),
          PrototypeProjectSummary(
            id: '43',
            title: '生成中的作品',
            status: ProjectStatus.processing,
            progress: 73,
            updatedAt: DateTime(2026, 8, 12),
          ),
        ],
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeProjectsPage()),
      ),
    );

    expect(find.byType(GridView), findsOneWidget);
    expect(find.byKey(const Key('project-cover-42')), findsOneWidget);
    expect(find.text('73%'), findsOneWidget);
    expect(find.byIcon(Icons.play_arrow_rounded), findsOneWidget);
  });

  testWidgets('library errors keep existing project and resource cards visible',
      (tester) async {
    final store = PrototypeStore(
      initialState: emptyPrototypeState().copyWith(
        remoteMode: true,
        libraryStatus: SyncStatus.error,
        libraryError: '刷新失败',
        projects: [
          PrototypeProjectSummary(
            id: '42',
            title: '保留的项目',
            status: ProjectStatus.completed,
            outputAssetId: 99,
            updatedAt: DateTime(2026, 8, 15),
          ),
        ],
        assets: const [
          PrototypeAsset(
            id: 'voice-1',
            name: '保留的声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeProjectsPage()),
      ),
    );

    expect(find.text('刷新失败'), findsOneWidget);
    expect(find.text('保留的项目'), findsOneWidget);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeResourcesPage()),
      ),
    );
    expect(find.text('刷新失败'), findsOneWidget);
    expect(find.text('保留的声音'), findsOneWidget);
  });

  testWidgets('project and resource navigation refresh remote libraries',
      (tester) async {
    final apiClient = MockApiClient();
    when(apiClient.get<List<dynamic>>('/projects'))
        .thenAnswer((_) async => throw StateError('offline'));
    when(apiClient.get<List<dynamic>>('/assets'))
        .thenAnswer((_) async => throw StateError('offline'));
    final store = PrototypeStore(
      initialState: demoPrototypeState(),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );
    final authNotifier = AuthNotifier(MockAuthService(), MockSessionStore());
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          prototypeStoreProvider.overrideWith((ref) => store),
          authControllerProvider.overrideWith((ref) => authNotifier),
        ],
        child: const MaterialApp(home: PrototypeShell()),
      ),
    );

    await tester.tap(find.text('项目'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('资源'));
    await tester.pumpAndSettle();

    verify(apiClient.get<List<dynamic>>('/projects')).called(2);
    verify(apiClient.get<List<dynamic>>('/assets')).called(2);
  });

  testWidgets('remote project card opens its persisted production draft',
      (tester) async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          'id': 26,
          'owner_user_id': 2,
          'title': '恢复项目',
          'config_json':
              '{"schema_version":1,"script":"恢复文案","avatar_asset_id":64,"subtitle":{"enabled":false},"scenes":[]}',
          'config_version': 5,
          'output_asset_id': null,
          'output_expires_at': null,
          'created_at': '2026-08-10T00:00:00Z',
          'updated_at': '2026-08-10T00:00:00Z',
        },
      ),
    );
    final base = emptyPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        projects: [
          PrototypeProjectSummary(
            id: '26',
            title: '恢复项目',
            status: ProjectStatus.draft,
            updatedAt: DateTime(2026, 8, 13),
          ),
        ],
        assets: const [
          PrototypeAsset(
            id: '64',
            name: '数字人 64',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
        ],
        libraryStatus: SyncStatus.synced,
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeProjectsPage()),
      ),
    );

    await tester.tap(find.byType(InkWell).first);
    await tester.pumpAndSettle();

    verify(apiClient.get<Map<String, dynamic>>('/projects/26')).called(1);
    expect(find.text('成片配置'), findsWidgets);
    expect(store.state.projectId, 26);
    expect(store.state.draft.script, '恢复文案');
    expect(store.state.draft.avatarId, '64');
    await tester.scrollUntilVisible(
      find.text('字幕开关'),
      500,
      scrollable: find.byType(Scrollable).last,
    );
    expect(
      tester
          .widget<SwitchListTile>(
            find.widgetWithText(SwitchListTile, '字幕开关'),
          )
          .value,
      isFalse,
    );
  });

  testWidgets('completed project opens while another generation is syncing',
      (tester) async {
    final initialState = emptyPrototypeState();
    final store = PrototypeStore(
      initialState: initialState.copyWith(
        remoteMode: true,
        syncStatus: SyncStatus.syncing,
        draft: initialState.draft.copyWith(title: '活动项目'),
        projects: [
          PrototypeProjectSummary(
            id: '73',
            title: '历史成品',
            status: ProjectStatus.completed,
            updatedAt: DateTime(2026, 8, 15),
            outputAssetId: 134,
          ),
        ],
        generation: const PrototypeGeneration(
          status: GenerationStatus.running,
          progress: 50,
          stage: '口型同步',
          taskId: 129,
        ),
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeProjectsPage()),
      ),
    );

    await tester.tap(find.byType(InkWell).first);
    await tester.pumpAndSettle();

    expect(find.text('成品预览'), findsOneWidget);
    final resultPage = tester.widget<PrototypeResultPage>(
      find.byType(PrototypeResultPage),
    );
    expect(resultPage.projectTitle, '历史成品');
    await tester.drag(find.byType(ListView).last, const Offset(0, -1000));
    await tester.pumpAndSettle();
    expect(find.text('复制项目'), findsNothing);
    expect(store.state.generation.taskId, 129);
    expect(store.state.generation.status, GenerationStatus.running);
  });

  testWidgets('remote script errors stay visible without a fixture preview',
      (tester) async {
    final store = PrototypeStore(
      initialState: demoPrototypeState().copyWith(
        remoteMode: true,
        syncStatus: SyncStatus.error,
        syncError: 'AI 服务暂不可用',
        rewritePreview: null,
      ),
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
        child: const MaterialApp(home: PrototypeScriptPage()),
      ),
    );

    await tester.scrollUntilVisible(
      find.text('AI 服务暂不可用'),
      160,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.text('AI 服务暂不可用'), findsOneWidget);
    expect(find.textContaining('AI casual版'), findsNothing);
  });

  testWidgets(
      'guided script stage uses one continuous editor and rewrite preview',
      (tester) async {
    await openExtract(tester);
    expect(find.text('编辑与优化'), findsWidgets);
    expect(find.byType(TextField), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('生成改写预览'),
      200,
      scrollable: find.byType(Scrollable).last,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('更口语'));
    await tester.tap(find.text('生成改写预览'));
    await tester.pump();
    expect(find.textContaining('AI 更口语版'), findsOneWidget);
    await tester.ensureVisible(find.widgetWithText(FilledButton, '确认替换'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, '确认替换'));
    await tester.pump();
    expect(find.text('内容合规，可以继续'), findsOneWidget);
  });

  testWidgets('extraction source uses one 160 millisecond fade switch',
      (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [prototypePreviewModeProvider.overrideWithValue(true)],
        child: const KoubooApp(),
      ),
    );
    await tester.tap(find.text('AI 智能成片'));
    await tester.pumpAndSettle();

    final switcher = tester.widget<AnimatedSwitcher>(
      find.byType(AnimatedSwitcher),
    );
    expect(switcher.duration, const Duration(milliseconds: 160));

    await tester.tap(find.text('本地视频'));
    await tester.pump(const Duration(milliseconds: 160));
    expect(find.text('选择演示视频'), findsOneWidget);
  });

  testWidgets('script character count follows the Riverpod draft',
      (tester) async {
    await openExtract(tester);
    final editor = find.byType(TextField);
    await tester.enterText(editor, '新的演示文案');
    await tester.pump();

    expect(find.text('6 字'), findsOneWidget);
  });

  testWidgets('original compliant script continues without AI rewrite',
      (tester) async {
    await openExtract(tester);
    await tester.pumpAndSettle();

    await tester.drag(find.byType(ListView).last, const Offset(0, -600));
    await tester.pumpAndSettle();
    expect(find.text('内容合规，可以继续'), findsOneWidget);
    expect(find.textContaining('AI 更口语版'), findsNothing);

    final next = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '下一步'),
    );
    expect(next.onPressed, isNotNull);

    await tester.tap(find.widgetWithText(FilledButton, '下一步'));
    await tester.pumpAndSettle();
    expect(find.text('成片配置'), findsWidgets);
  });

  testWidgets(
      'production page keeps avatar, voice and fullscreen editor together',
      (tester) async {
    await openExtract(tester);
    await tester.scrollUntilVisible(
      find.text('生成改写预览'),
      200,
      scrollable: find.byType(Scrollable).last,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('更口语'));
    await tester.tap(find.text('生成改写预览'));
    await tester.pump();
    await tester.scrollUntilVisible(
      find.text('确认替换'),
      160,
      scrollable: find.byType(Scrollable).last,
    );
    await tester.ensureVisible(find.widgetWithText(FilledButton, '确认替换'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, '确认替换'));
    await tester.pump();
    await tester.ensureVisible(find.widgetWithText(FilledButton, '下一步'));
    await tester.tap(find.widgetWithText(FilledButton, '下一步'));
    await tester.pumpAndSettle();

    expect(find.text('成片配置'), findsWidgets);
    expect(find.text('选择数字人'), findsOneWidget);
    expect(find.text('选择声音'), findsOneWidget);
    expect(find.text('选择模型'), findsNothing);
    expect(find.text('高清模型V1'), findsNothing);
    expect(find.text('高清模型V2'), findsNothing);
    expect(find.text('自动剪重点'), findsNothing);
    expect(find.text('智能匹配配音'), findsNothing);
    await tester.drag(find.byType(ListView).last, const Offset(0, -500));
    await tester.pumpAndSettle();
    await tester.tap(find.text('逐句全屏素材'));
    await tester.pumpAndSettle();
    expect(find.text('添加全屏素材'), findsWidgets);
    expect(find.text('添加画中画'), findsNothing);
  });

  testWidgets('offline camera demo selects a local avatar', (tester) async {
    await openProduction(tester);
    await tester.dragUntilVisible(
      find.text('现场拍摄数字人（演示）'),
      find.byKey(const Key('production-settings-list')),
      const Offset(0, -100),
    );
    await tester.tap(find.text('现场拍摄数字人（演示）'));
    await tester.pumpAndSettle();
    expect(find.text('摄像头画面仅为离线演示'), findsOneWidget);
    await tester.tap(find.text('使用演示数字人'));
    await tester.pumpAndSettle();

    final context = tester.element(find.text('成片配置').first);
    final container = ProviderScope.containerOf(context);
    expect(
        container.read(prototypeStoreProvider).draft.avatarId, 'avatar-local');
  });

  testWidgets('offline recording demo selects a local voice', (tester) async {
    await openProduction(tester);
    await tester.dragUntilVisible(
      find.text('现场录音生成声音（演示）'),
      find.byKey(const Key('production-settings-list')),
      const Offset(0, -100),
    );
    final recordButton = tester.widget<OutlinedButton>(
      find.widgetWithText(OutlinedButton, '现场录音生成声音（演示）'),
    );
    recordButton.onPressed!();
    await tester.pumpAndSettle();
    expect(find.text('录音波形仅为离线演示'), findsOneWidget);
    await tester.tap(find.text('使用演示声音'));
    await tester.pumpAndSettle();

    final context = tester.element(find.text('成片配置').first);
    final container = ProviderScope.containerOf(context);
    expect(container.read(prototypeStoreProvider).draft.voiceId, 'voice-local');
  });
}
