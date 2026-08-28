import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';
import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/assets/models/asset.dart' as remote_asset;
import 'package:kouboo/features/imports/import_service.dart';
import 'package:kouboo/features/projects/project_service.dart'
    hide GenerationStatus;
import 'package:kouboo/features/projects/models/project.dart'
    show SubtitleConfig;
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/speech_segments.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';

import '../projects/project_service_test.mocks.dart';

void main() {
  test('new drafts use readable 72px subtitles', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    expect(store.state.draft.subtitle.fontSize, 72);
    store.dispose();
  });

  test('legacy subtitle sizes normalize to a readable range', () {
    expect(SubtitleConfig.fromJson({'font_size': 28}).fontSize, 72);
    expect(SubtitleConfig.fromJson({'font_size': 96}).fontSize, 96);
    expect(SubtitleConfig.fromJson({'font_size': 121}).fontSize, 120);
  });

  test('new source import clears output scenes and stale segment assets',
      () async {
    final apiClient = MockApiClient();
    when(
      apiClient.post<Map<String, dynamic>>(
        '/imports/douyin',
        data: {
          'share_text': 'https://v.douyin.com/new/',
          'transcript_only': true,
        },
        options: anyNamed('options'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/imports/douyin'),
        statusCode: 202,
        data: {
          'title': '新项目',
          'project_id': 99,
          'video_asset_id': 101,
          'source_audio_asset_id': null,
          'transcription_task_id': 100,
        },
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/100')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/100'),
        statusCode: 200,
        data: {
          'status': 'completed',
          'output_data': '{"text":"新句子。"}',
        },
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/projects/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/99'),
        statusCode: 200,
        data: {
          'id': 99,
          'owner_user_id': 2,
          'title': '新项目',
          'config_json': '{}',
          'config_version': 1,
          'output_asset_id': null,
          'output_expires_at': null,
          'created_at': '2026-08-15T00:00:00Z',
          'updated_at': '2026-08-15T00:00:00Z',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        rewritePreview: '旧改写',
        draft: base.draft.copyWith(
          speechSegments: [
            base.draft.speechSegments.first.copyWith(insertAssetId: 88),
          ],
        ),
        generation: const PrototypeGeneration(
          status: GenerationStatus.completed,
          progress: 100,
          stage: '成品已生成',
          outputAssetId: 96,
        ),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
        ImportService(apiClient),
      ),
    );

    await store.importDouyinSource('https://v.douyin.com/new/');

    expect(store.state.generation.status, GenerationStatus.idle);
    expect(store.state.generation.outputAssetId, isNull);
    expect(store.state.rewritePreview, isNull);
    expect(store.state.draft.scenes, isEmpty);
    expect(
      store.state.draft.speechSegments.map((segment) => segment.text),
      ['新句子。'],
    );
    expect(store.state.draft.speechSegments.single.insertAssetId, isNull);
    expect(store.state.draft.avatarId, 'avatar-a');
    expect(store.state.draft.voiceId, 'voice-a');
    expect(store.state.draft.subtitle.fontSize, 72);
    store.dispose();
  });
  test('extraction state exposes the current remote stage', () {
    final extraction = demoPrototypeState().extraction.copyWith(
          isLoading: true,
          stage: '下载视频',
        );

    expect(extraction.stage, '下载视频');
  });
  test('整段改写先进入预览，确认后才替换正文', () {
    final store = PrototypeStore(initialState: demoPrototypeState());
    final original = store.state.draft.script;

    store.previewRewrite('更口语');
    expect(store.state.draft.script, original);
    expect(store.state.rewritePreview, isNotNull);

    store.confirmRewrite();
    expect(store.state.draft.script, isNot(original));
    store.dispose();
  });

  test('生成缺少人物时只返回缺失项', () {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        draft: base.draft.copyWith(avatarId: null),
      ),
    );

    expect(store.validateBeforeGeneration(), ['人物']);
    expect(store.state.generation.status, GenerationStatus.idle);
    store.dispose();
  });

  test('模拟生成可完成', () async {
    final store = PrototypeStore(
      initialState: demoPrototypeState(),
      generationDuration: const Duration(milliseconds: 120),
    );

    store.startGeneration();
    await Future<void>.delayed(const Duration(milliseconds: 220));

    expect(store.state.generation.status, GenerationStatus.completed);
    expect(store.state.generation.progress, 100);
    store.dispose();
  });

  test('添加场景会写回草稿', () {
    final store = PrototypeStore(initialState: demoPrototypeState());
    final before = store.state.draft.scenes.length;

    store.addScene();

    expect(store.state.draft.scenes, hasLength(before + 1));
    expect(store.state.draft.scenes.last.title, '场景 ${before + 1}');
    store.dispose();
  });
  test('extracts a script from a selected source', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.setExtractSource(ExtractSource.douyin);
    store.setSourceValue('https://v.douyin.com/demo');
    store.completeExtraction();

    expect(store.state.extraction.completed, isTrue);
    expect(store.state.draft.speechSegments, isNotEmpty);
    expect(store.state.draft.script, contains('夏天'));
    store.dispose();
  });

  test(
      'script edits recompute sentence segments while resetting changed configs',
      () {
    final base = demoPrototypeState();
    final configured = base.draft.speechSegments.first.copyWith(
      overlayAssetId: 11,
    );
    final store = PrototypeStore(
      initialState: base.copyWith(
        draft: base.draft.copyWith(speechSegments: [configured]),
      ),
    );

    store.updateScript('第一句。第二句。');

    expect(
      store.state.draft.speechSegments.map((item) => item.text),
      ['第一句。', '第二句。'],
    );
    expect(store.state.draft.speechSegments.first.overlayAssetId, isNull);
    store.dispose();
  });

  test('unchanged sentence keeps its segment asset configuration', () {
    final base = demoPrototypeState();
    final old = splitSpeechSegments('第一句。第二句。');
    final store = PrototypeStore(
      initialState: base.copyWith(
        draft: base.draft.copyWith(
          script: '第一句。第二句。',
          speechSegments: [
            old[0].copyWith(overlayAssetId: 11),
            old[1].copyWith(insertAssetId: 12),
          ],
        ),
      ),
    );

    store.updateScript('第一句。第三句。');

    expect(store.state.draft.speechSegments.first.overlayAssetId, 11);
    expect(store.state.draft.speechSegments.last.insertAssetId, isNull);
    store.dispose();
  });

  test('rewrite confirmation recomputes sentence segments', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.previewRewrite('改写');
    final rewritten = store.state.rewritePreview!;
    store.confirmRewrite();

    expect(store.state.draft.script, rewritten);
    expect(
      store.state.draft.speechSegments,
      hasLength(splitSpeechSegments(rewritten).length),
    );
    store.dispose();
  });

  test('rewrite replacement can pass local compliance', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.previewRewrite('更口语');
    store.confirmRewrite();
    store.runComplianceCheck();

    expect(store.state.compliance, ComplianceStatus.passed);
    expect(store.state.draft.script, startsWith('AI 更口语版'));
    store.dispose();
  });

  test('scene material remains fullscreen while templates persist', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.selectTitleTemplate('醒目黑金');
    store.selectSubtitleTemplate('3D翻转特效');
    store.setSceneMode('scene-1', PrototypeSceneMode.fullScreen);

    expect(store.state.production.titleTemplate, '醒目黑金');
    expect(store.state.draft.subtitle.template, '3D翻转特效');
    expect(store.state.draft.scenes.first.mode, PrototypeSceneMode.fullScreen);
    store.dispose();
  });

  test('subtitle style controls persist template size color and position', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.updateSubtitleStyle(
      template: 'simple_white',
      fontSize: 34,
      colorValue: 0xFFFFFF00,
      position: 'middle',
    );

    expect(store.state.draft.subtitle.template, 'simple_white');
    expect(store.state.draft.subtitle.fontSize, 72);
    expect(store.state.draft.subtitle.colorValue, 0xFFFFFF00);
    expect(store.state.draft.subtitle.position, 'middle');
    store.dispose();
  });

  test('cover title style synchronizes project title and cover title', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.updateCoverTitleStyle(
      text: '三个实用技巧',
      fontFamily: 'Noto Serif SC',
      fontSize: 78,
      colorValue: 0xFFFFE044,
      xNormalized: .42,
      yNormalized: .18,
    );

    expect(store.state.draft.title, '三个实用技巧');
    expect(store.state.draft.cover.title, '三个实用技巧');
    expect(store.state.draft.cover.fontFamily, 'Noto Serif SC');
    expect(store.state.draft.cover.fontSize, 78);
    expect(store.state.draft.cover.colorValue, 0xFFFFE044);
    expect(store.state.draft.cover.xNormalized, .42);
    expect(store.state.draft.cover.yNormalized, .18);
    store.dispose();
  });

  test('title enabled state is stored on the independent cover model', () {
    final store = PrototypeStore(initialState: demoPrototypeState());

    store.setTitleEnabled(false);

    expect(store.state.production.titleEnabled, isFalse);
    expect(store.state.draft.cover.enabled, isFalse);
    store.dispose();
  });

  test('library refresh keeps the current draft selection', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 200,
        data: const [],
      ),
    );
    when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 200,
        data: [
          {
            'id': 31,
            'owner_user_id': 2,
            'asset_type': 'video',
            'asset_role': 'avatar',
            'filename': 'avatar.mp4',
            's3_key': 'users/2/video/avatar.mp4',
            'mime_type': 'video/mp4',
            'size_bytes': 1024,
            'is_deleted': false,
            'status': 'ready',
            'created_at': '2026-08-10T00:00:00Z',
            'updated_at': '2026-08-10T00:00:00Z',
          },
        ],
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        draft: base.draft.copyWith(avatarId: '31', voiceId: '22'),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );

    await store.loadRemoteLibraries();

    expect(store.state.draft.avatarId, '31');
    expect(store.state.draft.voiceId, '22');
    final avatar = store.state.assets.single;
    expect(avatar.status, remote_asset.AssetStatus.ready);
    expect(avatar.isReady, isTrue);
    store.dispose();
  });

  test('refreshRemoteAsset replaces only the requested asset', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/assets/31')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/31'),
        data: const {
          'id': 31,
          'filename': 'avatar-31.mp4',
          'asset_type': 'video',
          'asset_role': 'avatar',
          'mime_type': 'video/mp4',
          'status': 'ready',
          'thumbnail_url': 'https://cdn.example/avatar-31-refreshed.jpg',
          'created_at': '2026-08-19T00:00:00Z',
          'updated_at': '2026-08-19T00:00:00Z',
        },
      ),
    );
    final initial = demoPrototypeState().copyWith(
      remoteMode: true,
      assets: const [
        PrototypeAsset(
          id: '31',
          name: '数字人 31',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/avatar-31-expired.jpg',
        ),
        PrototypeAsset(
          id: '32',
          name: '数字人 32',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/avatar-32.jpg',
        ),
      ],
    );
    final store = PrototypeStore(
      initialState: initial,
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );

    expect(await store.refreshRemoteAsset('31'), isTrue);
    expect(
      store.state.assets.first.thumbnailUrl,
      'https://cdn.example/avatar-31-refreshed.jpg',
    );
    expect(
      store.state.assets.last.thumbnailUrl,
      'https://cdn.example/avatar-32.jpg',
    );
    verify(apiClient.get<Map<String, dynamic>>('/assets/31')).called(1);
    store.dispose();
  });
}
