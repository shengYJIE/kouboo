import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/assets/models/asset.dart' as remote_asset;
import 'package:kouboo/features/imports/import_service.dart';
import 'package:kouboo/features/projects/project_service.dart'
    hide GenerationStatus;
import 'package:kouboo/features/projects/models/project.dart' show RewriteStyle;
import 'package:kouboo/features/prototype/prototype_state.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import '../projects/project_service_test.mocks.dart';
import '../assets/asset_service_test.mocks.dart' show MockDio;

void main() {
  test('creates and then version-updates a remote draft', () async {
    final apiClient = MockApiClient();
    final coordinator = RemoteCoordinator(ProjectService(apiClient));
    final baseDraft = demoPrototypeState().draft;
    final draft = baseDraft.copyWith(
      scenes: [
        baseDraft.scenes.first.copyWith(assetId: null),
        baseDraft.scenes.last.copyWith(assetId: '42'),
      ],
    );

    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.patch<Map<String, dynamic>>(
      '/projects/7',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7'),
        statusCode: 200,
        data: _projectJson(7, 2),
      ),
    );

    final created = await coordinator.saveDraft(draft);
    final updated = await coordinator.saveDraft(draft.copyWith(title: '更新'));

    expect(created.id, '7');
    expect(updated.configVersion, 2);
    final createPayload = verify(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: captureAnyNamed('data'),
    )).captured.single as Map<String, dynamic>;
    final config = jsonDecode(createPayload['config_json'] as String)
        as Map<String, dynamic>;
    expect(config['subtitle']['color_value'], draft.subtitle.colorValue);
    expect(config['scenes'], hasLength(1));
    expect(config['scenes'][0]['asset_id'], 42);
    expect(config['scenes'][0]['mode'], 'fullscreen');
    expect(config['scenes'][0].containsKey('pip_position'), isFalse);
    expect(config['speech_segments'], isNotEmpty);
    verify(apiClient.patch<Map<String, dynamic>>('/projects/7',
            data: anyNamed('data')))
        .called(1);
  });

  test('serializes enabled cover style and legacy subtitle without upgrade',
      () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    final base = demoPrototypeState().draft;
    final draft = base.copyWith(
      title: '三个实用技巧',
      subtitle: base.subtitle.copyWith(
        template: 'white_box',
        position: '底部',
      ),
      cover: base.cover.copyWith(
        enabled: true,
        title: '三个实用技巧',
        fontFamily: 'Noto Serif SC',
        fontSize: 78.4,
        colorValue: 0x80FFE044,
        xNormalized: .42,
        yNormalized: .18,
      ),
    );
    final coordinator = RemoteCoordinator(ProjectService(apiClient));

    await coordinator.saveDraft(draft);

    final payload = verify(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: captureAnyNamed('data'),
    )).captured.single as Map<String, dynamic>;
    final config =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    final cover = config['cover'] as Map<String, dynamic>;
    final subtitle = config['subtitle'] as Map<String, dynamic>;
    expect(payload['title'], '三个实用技巧');
    expect(cover, {
      'cover_type': 'first_frame',
      'title': '三个实用技巧',
      'title_font_family': 'Noto Serif SC',
      'title_font_size': 78,
      'title_color': {'r': 255, 'g': 224, 'b': 68, 'a': 128 / 255},
      'title_x': .42,
      'title_y': .18,
    });
    expect(subtitle['template'], 'white_box');
    expect(subtitle['position'], 'bottom');
    expect(subtitle, isNot(contains('enter_animation')));
  });

  test('omits cover config while the independent title switch is disabled',
      () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    final base = demoPrototypeState().draft;
    final coordinator = RemoteCoordinator(ProjectService(apiClient));

    await coordinator.saveDraft(
      base.copyWith(cover: base.cover.copyWith(enabled: false)),
    );

    final payload = verify(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: captureAnyNamed('data'),
    )).captured.single as Map<String, dynamic>;
    final config =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    expect(config, isNot(contains('cover')));
  });

  test('remote hydration replaces fixture projects and assets with empty lists',
      () async {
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
        data: const [],
      ),
    );
    final coordinator = RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
      ImportService(apiClient),
    );
    final store = PrototypeStore(
      initialState: demoPrototypeState(),
      remoteCoordinator: coordinator,
    );

    await store.loadRemoteLibraries();

    expect(store.state.projects, isEmpty);
    expect(store.state.assets, isEmpty);
    expect(store.state.libraryStatus, SyncStatus.synced);
  });

  test('remote hydration keeps each project output asset id', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 200,
        data: [
          {..._projectJson(42, 1), 'output_asset_id': 99},
        ],
      ),
    );
    when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 200,
        data: const [],
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );

    await store.loadRemoteLibraries();

    expect(store.state.projects.single.outputAssetId, 99);
  });

  test('remote hydration maps preparation details and preserves draft choices',
      () async {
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
          _assetJson(
            22,
            role: 'voice',
            status: 'processing',
            thumbnailUrl: 'https://cdn.example/voice.jpg',
            validationResult: const {'task_id': 55, 'score': 0.92},
            voiceReferenceText: '远端参考原文',
          ),
        ],
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          voiceReferenceText: '当前编辑中的参考文案',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );

    await store.loadRemoteLibraries();

    final voice = store.state.assets.single;
    expect(voice.thumbnailUrl, 'https://cdn.example/voice.jpg');
    expect(voice.status.name, 'processing');
    expect(voice.validationResult, {'task_id': 55, 'score': 0.92});
    expect(voice.voiceReferenceText, '远端参考原文');
    expect(store.state.draft.avatarId, '23');
    expect(store.state.draft.voiceId, '22');
    expect(store.state.draft.voiceReferenceText, '当前编辑中的参考文案');
  });

  test('selecting a ready voice adopts its reference text', () {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        assets: const [
          PrototypeAsset(
            id: '42',
            name: '新声音',
            kind: PrototypeAssetKind.voice,
            description: '',
            voiceReferenceText: '新声音的参考原文',
          ),
        ],
        draft: base.draft.copyWith(
          voiceId: '21',
          voiceReferenceText: '旧声音的参考原文',
        ),
      ),
    );

    store.selectVoice('42');

    expect(store.state.draft.voiceId, '42');
    expect(store.state.draft.voiceReferenceText, '新声音的参考原文');
  });

  test(
      'ready voice without transcription never falls back to the sample prompt',
      () {
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        assets: const [
          PrototypeAsset(
            id: '65',
            name: '旧克隆声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(voiceId: null, voiceReferenceText: ''),
      ),
    );

    store.selectVoice('65');

    expect(store.state.draft.voiceId, '65');
    expect(store.state.draft.voiceReferenceText, isEmpty);
  });

  test('generation request sends the actual voice transcription', () {
    const request = ProjectGenerateRequest(
      voiceAssetId: 65,
      voiceReferenceText: 'Whisper 实际转写',
      avatarAssetId: 50,
    );

    expect(request.toJson()['voice_reference_text'], 'Whisper 实际转写');
  });

  test('avatar upload is not ready until prepare polling completes', () async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    final file = File('${Directory.systemTemp.path}/kouboo-avatar-ready.mp4');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(() => file.delete());
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 201,
        data: {
          'asset_id': 51,
          'upload_url': 'https://oss.example/avatar-upload',
        },
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/avatar-upload',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenAnswer(
      (_) async => Response<void>(
        requestOptions:
            RequestOptions(path: 'https://oss.example/avatar-upload'),
        statusCode: 200,
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/51/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/51/prepare'),
        statusCode: 202,
        data: const {},
      ),
    );
    var reads = 0;
    when(apiClient.get<Map<String, dynamic>>('/assets/51')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/51'),
        statusCode: 200,
        data: _assetJson(
          51,
          role: 'avatar',
          status: reads++ == 0 ? 'processing' : 'ready',
        ),
      ),
    );
    final coordinator = RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient, uploadDio: uploadDio),
    );

    final asset = await coordinator.uploadAsset(
      file,
      remote_asset.AssetRole.avatar,
      pollInterval: Duration.zero,
    );

    expect(asset.status, remote_asset.AssetStatus.ready);
    expect(reads, 2);
    verifyInOrder([
      apiClient.post<Map<String, dynamic>>(
        '/assets',
        data: anyNamed('data'),
      ),
      uploadDio.put<void>(
        'https://oss.example/avatar-upload',
        data: anyNamed('data'),
        options: anyNamed('options'),
        onSendProgress: anyNamed('onSendProgress'),
      ),
      apiClient.post<Map<String, dynamic>>(
        '/assets/51/prepare',
        data: anyNamed('data'),
      ),
      apiClient.get<Map<String, dynamic>>('/assets/51'),
      apiClient.get<Map<String, dynamic>>('/assets/51'),
    ]);
  });

  test('avatar upload failures remain AssetServiceException values', () async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    final file = File('${Directory.systemTemp.path}/kouboo-avatar-failed.mp4');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(() => file.delete());
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 201,
        data: {
          'asset_id': 52,
          'upload_url': 'https://oss.example/avatar-failed',
        },
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/avatar-failed',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenThrow(
      DioException(
        requestOptions:
            RequestOptions(path: 'https://oss.example/avatar-failed'),
        type: DioExceptionType.connectionError,
      ),
    );
    final coordinator = RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient, uploadDio: uploadDio),
    );

    expect(
      () => coordinator.uploadAsset(file, remote_asset.AssetRole.avatar),
      throwsA(isA<AssetServiceException>()),
    );
  });

  test('library material upload is permanent and prepended to the store',
      () async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    final file = File('${Directory.systemTemp.path}/kouboo-library.jpg');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(file.delete);
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 201,
        data: const {
          'asset_id': 60,
          'upload_url': 'https://oss.example/library-material',
        },
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/library-material',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenAnswer(
      (_) async => Response<void>(
        requestOptions:
            RequestOptions(path: 'https://oss.example/library-material'),
        statusCode: 200,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/assets/60')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/60'),
        statusCode: 200,
        data: _assetJson(
          60,
          role: 'material',
          status: 'ready',
          mimeType: 'image/jpeg',
          librarySequence: 3,
        ),
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState().copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '59',
            name: 'old.jpg',
            kind: PrototypeAssetKind.image,
            description: '画面素材',
            librarySequence: 2,
            mimeType: 'image/jpeg',
          ),
        ],
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient, uploadDio: uploadDio),
      ),
    );

    await store.uploadMaterial(file);

    expect(store.state.assets.first.id, '60');
    expect(store.state.assets.first.librarySequence, 3);
    verify(
      apiClient.post<Map<String, dynamic>>(
        '/assets',
        data: {
          'filename': 'kouboo-library.jpg',
          'asset_type': 'image',
          'asset_role': 'material',
          'mime_type': 'image/jpeg',
          'size_bytes': 3,
        },
      ),
    ).called(1);
  });

  test('library video material is prepared before it is shown', () async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    final file = File('${Directory.systemTemp.path}/kouboo-library.mp4');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(file.delete);
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 201,
        data: const {
          'asset_id': 61,
          'upload_url': 'https://oss.example/library-video',
        },
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/library-video',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenAnswer(
      (_) async => Response<void>(
        requestOptions:
            RequestOptions(path: 'https://oss.example/library-video'),
        statusCode: 200,
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/assets/61/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/61/prepare'),
        statusCode: 202,
        data: const {'asset_id': 61, 'task_id': 201},
      ),
    );
    var reads = 0;
    when(apiClient.get<Map<String, dynamic>>('/assets/61')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/61'),
        statusCode: 200,
        data: _assetJson(
          61,
          role: 'material',
          status: reads++ == 0 ? 'processing' : 'ready',
          mimeType: 'video/mp4',
          librarySequence: 4,
          thumbnailUrl:
              reads > 1 ? 'https://cdn.example/material-61.jpg' : null,
        ),
      ),
    );
    final coordinator = RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient, uploadDio: uploadDio),
    );

    final asset = await coordinator.uploadLibraryMaterial(file);

    expect(asset.thumbnailUrl, 'https://cdn.example/material-61.jpg');
    verify(apiClient.post<Map<String, dynamic>>(
      '/assets/61/prepare',
      data: const <String, dynamic>{},
    )).called(1);
  });

  test('saveDraft omits non-ready or foreign owned assets and voice text',
      () async {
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
          _assetJson(23, role: 'avatar', status: 'ready'),
          _assetJson(22, role: 'voice', status: 'processing'),
        ],
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    final coordinator = RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
    );
    await coordinator.loadLibraries();
    final base = demoPrototypeState().draft;

    await coordinator.saveDraft(base.copyWith(
      avatarId: '23',
      voiceId: '22',
      voiceReferenceText: '不应持久化',
    ));

    final payload = verify(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: captureAnyNamed('data'),
    )).captured.single as Map<String, dynamic>;
    final config =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    expect(config['avatar_asset_id'], 23);
    expect(config, isNot(contains('voice_asset_id')));
    expect(config, isNot(contains('voice_reference_text')));
  });

  test('updating a draft removes stale owned asset config keys', () async {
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
          ..._projectJson(7, 1),
          'config_json': jsonEncode({
            'schema_version': 1,
            'avatar_asset_id': 23,
            'voice_asset_id': 22,
            'voice_reference_text': '旧声音原文',
          }),
        },
      ),
    );
    when(
      apiClient.patch<Map<String, dynamic>>(
        '/projects/7',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7'),
        statusCode: 200,
        data: _projectJson(7, 2),
      ),
    );
    final coordinator = RemoteCoordinator(ProjectService(apiClient));
    final draft = demoPrototypeState().draft;
    await coordinator.saveDraft(draft);

    await coordinator.saveDraft(
      draft.copyWith(
        avatarId: null,
        voiceId: null,
        voiceReferenceText: '',
      ),
    );

    final payload = verify(
      apiClient.patch<Map<String, dynamic>>(
        '/projects/7',
        data: captureAnyNamed('data'),
      ),
    ).captured.single as Map<String, dynamic>;
    final config =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    expect(config, isNot(contains('avatar_asset_id')));
    expect(config, isNot(contains('voice_asset_id')));
    expect(config, isNot(contains('voice_reference_text')));
  });

  test('Douyin import preserves source metadata when the draft is saved',
      () async {
    final apiClient = MockApiClient();
    final fullTitle = List.filled(300, '长').join();
    final projectTitle = fullTitle.substring(0, 255);
    final sourceMetadata = {
      'platform': 'douyin',
      'video_id': '7672355797250344649',
      'canonical_url': 'https://www.douyin.com/video/7672355797250344649',
      'title': fullTitle,
      'description': '完整抖音描述',
      'author': '测试作者',
    };
    when(apiClient.post<Map<String, dynamic>>(
      '/imports/douyin',
      data: {
        'share_text': 'https://v.douyin.com/example/',
        'transcript_only': true,
      },
      options: anyNamed('options'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/imports/douyin'),
        statusCode: 202,
        data: {
          'title': fullTitle,
          'project_id': 31,
          'video_asset_id': null,
          'source_audio_asset_id': null,
          'transcription_task_id': 34,
        },
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/34')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/34'),
        statusCode: 200,
        data: {
          'status': 'completed',
          'output_data': '{"text":"真实转写文案。"}',
        },
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/projects/31')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/31'),
        statusCode: 200,
        data: {
          ..._projectJson(31, 1),
          'title': projectTitle,
          'config_json': jsonEncode({
            'schema_version': 1,
            'source': sourceMetadata,
          }),
        },
      ),
    );
    when(
      apiClient.patch<Map<String, dynamic>>(
        '/projects/31',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/31'),
        statusCode: 200,
        data: _projectJson(31, 2),
      ),
    );
    final coordinator = RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
      ImportService(apiClient),
    );
    final store = PrototypeStore(
      initialState: demoPrototypeState(),
      remoteCoordinator: coordinator,
    );

    await store.importDouyinSource('https://v.douyin.com/example/');

    expect(store.state.projectId, 31);
    expect(store.state.draft.title, projectTitle);
    expect(store.state.draft.sourceVideoAssetId, isNull);
    expect(store.state.draft.sourceAudioAssetId, isNull);
    expect(store.state.draft.script, '真实转写文案。');
    expect(store.state.extraction.completed, isTrue);

    await coordinator.saveDraft(store.state.draft);

    final payload = verify(
      apiClient.patch<Map<String, dynamic>>(
        '/projects/31',
        data: captureAnyNamed('data'),
      ),
    ).captured.single as Map<String, dynamic>;
    expect(payload['title'], projectTitle);
    final savedConfig =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    expect(savedConfig['source'], sourceMetadata);
  });

  test('local audio upload is prepared and adopted as a source', () async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    final file = File('${Directory.systemTemp.path}/kouboo-source-audio.wav');
    await file.writeAsBytes([1, 2, 3]);
    addTearDown(() => file.delete());
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 201,
        data: {
          'asset_id': 41,
          'upload_url': 'https://oss.example/upload',
        },
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/upload',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenAnswer(
      (_) async => Response<void>(
        requestOptions: RequestOptions(path: 'https://oss.example/upload'),
        statusCode: 200,
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/imports/assets/41/prepare',
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/imports/assets/41/prepare'),
        statusCode: 202,
        data: {
          'project_id': 42,
          'video_asset_id': null,
          'source_audio_asset_id': 41,
          'transcription_task_id': 43,
        },
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/43')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/43'),
        statusCode: 200,
        data: {
          'status': 'completed',
          'output_data': '{"text":"本地音频转写。"}',
        },
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/projects/42')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/42'),
        statusCode: 200,
        data: _projectJson(42, 1),
      ),
    );
    final store = PrototypeStore(
      initialState: demoPrototypeState(),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient, uploadDio: uploadDio),
        ImportService(apiClient),
      ),
    );

    await store.importLocalSource(file, ExtractSource.audio);

    expect(store.state.projectId, 42);
    expect(store.state.draft.sourceVideoAssetId, isNull);
    expect(store.state.draft.sourceAudioAssetId, 41);
    expect(store.state.draft.script, '本地音频转写。');
  });

  test('remote rewrite saves the draft before dispatching the task', () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/rewrite',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/rewrite'),
        statusCode: 202,
        data: {'id': 88},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/88')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/88'),
        statusCode: 200,
        data: {
          'status': 'completed',
          'output_data': '{"rewritten_sentences":["改写结果。"]}',
        },
      ),
    );
    final coordinator = RemoteCoordinator(ProjectService(apiClient));

    final result = await coordinator.rewrite(
      demoPrototypeState().draft,
      RewriteStyle.casual,
    );

    expect(result.rewritten, '改写结果。');
    verifyInOrder([
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
      apiClient.post<Map<String, dynamic>>(
        '/projects/7/rewrite',
        data: anyNamed('data'),
      ),
    ]);
  });

  test('remote generation refuses a voice without actual transcription',
      () async {
    final apiClient = MockApiClient();
    var projectLoads = 0;
    when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 200,
        data: ++projectLoads == 1
            ? const []
            : [
                {..._projectJson(7, 1), 'title': '最新生成成品'},
              ],
      ),
    );
    when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 200,
        data: [
          _assetJson(23, role: 'avatar', status: 'ready'),
          _assetJson(
            22,
            role: 'voice',
            status: 'ready',
          ),
        ],
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        statusCode: 202,
        data: {'task_id': 99},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: {
          'id': 99,
          'status': 'completed',
          'progress': 100,
          'input_data': '{"project_id":7}',
          'output_data':
              '{"final_video_url":"https://cdn.example/final.mp4","output_asset_id":77}',
          'created_at': '2026-08-10T00:00:00Z',
          'completed_at': '2026-08-10T00:01:00Z',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );

    await store.loadRemoteLibraries();
    await store.startConfiguredGeneration();

    expect(store.validateBeforeGeneration(), contains('声音转写'));
    expect(store.state.generation.status, isNot(GenerationStatus.completed));
    verify(apiClient.get<List<dynamic>>('/projects')).called(1);
    verify(apiClient.get<List<dynamic>>('/assets')).called(1);
    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    ));
  });

  test('non-ready selected assets never dispatch remote generation', () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '准备中的数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
            status: remote_asset.AssetStatus.processing,
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考音频原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    await store.startConfiguredGeneration();

    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    ));
    expect(store.state.generation.status, isNot(GenerationStatus.running));
  });

  test('confirmed script dispatches without a retained source audio asset',
      () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        statusCode: 202,
        data: const {'task_id': 99},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: const {
          'id': 99,
          'status': 'completed',
          'progress': 100,
          'input_data': '{}',
          'output_data':
              '{"final_video_url":"https://cdn.example/retained.mp4","output_asset_id":77}',
          'created_at': '2026-08-10T00:00:00Z',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(
          script: '已经确认的整段文案。',
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: null,
          voiceReferenceText: '参考声音原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    await store.startConfiguredGeneration();

    expect(store.state.generation.status, GenerationStatus.completed);
    expect(store.state.generation.videoUrl, 'https://cdn.example/retained.mp4');
    expect(store.state.libraryStatus, SyncStatus.error);
    expect(store.state.projects, hasLength(base.projects.length));
    expect(store.state.assets, hasLength(2));
    verify(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: argThat(
        allOf(
          containsPair('voice_asset_id', 22),
          containsPair('avatar_asset_id', 23),
          containsPair('voice_reference_text', '参考声音原文'),
          contains('idempotency_key'),
        ),
        named: 'data',
      ),
    )).called(1);
  });

  test('completed generation refreshes the titled project cover once',
      () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        statusCode: 202,
        data: const {'task_id': 99},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: const {
          'id': 99,
          'status': 'completed',
          'progress': 100,
          'input_data': '{}',
          'output_data': '{"output_asset_id":77}',
          'created_at': '2026-08-10T00:00:00Z',
        },
      ),
    );
    when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 200,
        data: [
          {
            ..._projectJson(7, 1),
            'title': '三个实用技巧',
            'cover_url': 'https://cdn.example/task-99-preview.jpg',
            'output_asset_id': 77,
          },
        ],
      ),
    );
    when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        statusCode: 200,
        data: [
          _assetJson(23, role: 'avatar', status: 'ready'),
          _assetJson(
            22,
            role: 'voice',
            status: 'ready',
            voiceReferenceText: '参考声音原文',
          ),
        ],
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: null,
          voiceReferenceText: '参考声音原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );

    await store.startConfiguredGeneration();

    expect(store.state.generation.status, GenerationStatus.completed);
    expect(store.state.projects.single.coverUrl,
        'https://cdn.example/task-99-preview.jpg');
    verify(apiClient.get<List<dynamic>>('/projects')).called(1);
    verify(apiClient.get<List<dynamic>>('/assets')).called(1);
  });

  test('backend generation business error is shown without a local timer',
      () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        statusCode: 202,
        data: {'task_id': 99},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: {
          'id': 99,
          'status': 'failed',
          'progress': 35,
          'input_data': '{"project_id":7}',
          'output_data': '{"error_message":"RTX 显存不足"}',
          'created_at': '2026-08-10T00:00:00Z',
          'completed_at': '2026-08-10T00:00:05Z',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考音频原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    await store.startConfiguredGeneration();

    expect(store.state.generation.status, GenerationStatus.failed);
    expect(store.state.generation.stage, 'RTX 显存不足');
  });

  test('immediate generation rejection preserves backend code and message',
      () async {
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
          _assetJson(23, role: 'avatar', status: 'ready'),
          _assetJson(
            22,
            role: 'voice',
            status: 'ready',
            voiceReferenceText: '参考音频原文',
          ),
        ],
      ),
    );
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects/7/generate',
        data: anyNamed('data'),
      ),
    ).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        response: Response<Map<String, dynamic>>(
          requestOptions: RequestOptions(path: '/projects/7/generate'),
          statusCode: 409,
          data: const {
            'code': 'ASSET_NOT_READY',
            'message': '资源尚未准备完成',
          },
        ),
        type: DioExceptionType.badResponse,
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考音频原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );
    await store.loadRemoteLibraries();

    await store.startConfiguredGeneration();

    expect(store.state.syncError, '资源尚未准备完成（ASSET_NOT_READY）');
    expect(store.state.generation.status, GenerationStatus.failed);
    expect(store.state.generation.stage, '资源尚未准备完成（ASSET_NOT_READY）');
  });

  test('starting generation twice while running dispatches only once',
      () async {
    final apiClient = MockApiClient();
    final generateResponse = Completer<Response<Map<String, dynamic>>>();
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
          _assetJson(23, role: 'avatar', status: 'ready'),
          _assetJson(
            22,
            role: 'voice',
            status: 'ready',
            voiceReferenceText: '参考音频原文',
          ),
        ],
      ),
    );
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(
      apiClient.patch<Map<String, dynamic>>(
        '/projects/7',
        data: anyNamed('data'),
      ),
    ).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7'),
        statusCode: 200,
        data: _projectJson(7, 2),
      ),
    );
    when(
      apiClient.post<Map<String, dynamic>>(
        '/projects/7/generate',
        data: anyNamed('data'),
      ),
    ).thenAnswer((_) => generateResponse.future);
    when(apiClient.get<Map<String, dynamic>>('/tasks/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: {
          'id': 99,
          'status': 'completed',
          'progress': 100,
          'input_data': '{"project_id":7}',
          'output_data': '{"output_asset_id":77}',
          'created_at': '2026-08-10T00:00:00Z',
          'completed_at': '2026-08-10T00:01:00Z',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考音频原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(
        ProjectService(apiClient),
        AssetService(apiClient: apiClient),
      ),
    );
    await store.loadRemoteLibraries();

    final first = store.startConfiguredGeneration();
    await Future<void>.delayed(Duration.zero);
    final second = store.startConfiguredGeneration();
    await Future<void>.delayed(Duration.zero);
    generateResponse.complete(
      Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        statusCode: 202,
        data: const {'task_id': 99},
      ),
    );
    await Future.wait([first, second]);

    verify(
      apiClient.post<Map<String, dynamic>>(
        '/projects/7/generate',
        data: anyNamed('data'),
      ),
    ).called(1);
  });

  test('retry creates only a new generation task', () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        statusCode: 201,
        data: _projectJson(7, 1),
      ),
    );
    when(apiClient.patch<Map<String, dynamic>>(
      '/projects/7',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7'),
        statusCode: 200,
        data: _projectJson(7, 2),
      ),
    );
    var generationTaskId = 99;
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        statusCode: 202,
        data: {'task_id': generationTaskId++},
      ),
    );
    for (final taskId in [99, 100]) {
      when(apiClient.get<Map<String, dynamic>>('/tasks/$taskId')).thenAnswer(
        (_) async => Response<Map<String, dynamic>>(
          requestOptions: RequestOptions(path: '/tasks/$taskId'),
          statusCode: 200,
          data: {
            'id': taskId,
            'status': 'failed',
            'progress': 40,
            'input_data': '{"project_id":7}',
            'output_data': '{"error_message":"RTX busy"}',
            'created_at': '2026-08-10T00:00:00Z',
            'completed_at': '2026-08-10T00:00:05Z',
          },
        ),
      );
    }
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        remoteMode: true,
        assets: const [
          PrototypeAsset(
            id: '23',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '22',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
          ),
        ],
        draft: base.draft.copyWith(
          avatarId: '23',
          voiceId: '22',
          sourceAudioAssetId: 21,
          voiceReferenceText: '参考音频原文',
        ),
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    await store.startConfiguredGeneration();
    await store.retryGeneration();

    verify(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: anyNamed('data'),
    )).called(2);
    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    ));
    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/assets/22/prepare',
      data: anyNamed('data'),
    ));
    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/assets/23/prepare',
      data: anyNamed('data'),
    ));
  });

  test('remote rewrite failure never substitutes a fixture result', () async {
    final apiClient = MockApiClient();
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    )).thenThrow(StateError('backend unavailable'));
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(remoteMode: true, rewritePreview: null),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    await store.previewRewriteRemote(RewriteStyle.casual);

    expect(store.state.rewritePreview, isNull);
    expect(store.state.syncStatus, SyncStatus.error);
  });

  test('opens a persisted remote project into the current draft', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          ..._projectJson(26, 5),
          'title': '恢复的项目',
          'config_json': jsonEncode({
            'schema_version': 1,
            'script': '恢复后的整段文案',
            'speech_segments': const [
              {
                'id': 'persisted-1',
                'text': '第一句。',
                'order': 0,
                'overlay_asset_id': 71,
              },
            ],
            'source_video_asset_id': 61,
            'avatar_asset_id': 64,
            'voice_asset_id': 65,
            'voice_reference_text': '过期配置文本',
            'speed': 1.1,
            'volume': 0.7,
            'subtitle': {
              'enabled': false,
              'template': 'white_box',
              'font_size': 30,
              'color_value': 0xFF00FFFF,
              'position': '顶部',
            },
            'cover': {
              'cover_type': 'first_frame',
              'title': '恢复的项目',
              'title_font_family': 'Noto Serif SC',
              'title_font_size': 78,
              'title_color': {'r': 255, 'g': 224, 'b': 68, 'a': 0.5},
              'title_x': .42,
              'title_y': .18,
            },
            'scenes': const <Map<String, dynamic>>[],
          }),
        },
      ),
    );
    final base = emptyPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(
        assets: const [
          PrototypeAsset(
            id: '64',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '65',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
            voiceReferenceText: '资源真实参考文本',
          ),
        ],
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    final opened = await store.openRemoteProject('26');

    expect(opened, isTrue);
    expect(store.state.projectId, 26);
    expect(store.state.configVersion, 5);
    expect(store.state.draft.title, '恢复的项目');
    expect(store.state.draft.script, '恢复后的整段文案');
    expect(store.state.draft.speechSegments, hasLength(1));
    expect(store.state.draft.speechSegments.single.id, 'persisted-1');
    expect(store.state.draft.speechSegments.single.overlayAssetId, 71);
    expect(store.state.draft.sourceVideoAssetId, 61);
    expect(store.state.draft.avatarId, '64');
    expect(store.state.draft.voiceId, '65');
    expect(store.state.draft.voiceReferenceText, '资源真实参考文本');
    expect(store.state.draft.speed, 1.1);
    expect(store.state.draft.volume, 0.7);
    expect(store.state.draft.subtitle.enabled, isFalse);
    expect(store.state.draft.subtitle.template, 'white_box');
    expect(store.state.draft.subtitle.position, 'top');
    expect(store.state.draft.cover.enabled, isTrue);
    expect(store.state.draft.cover.title, '恢复的项目');
    expect(store.state.draft.cover.fontFamily, 'Noto Serif SC');
    expect(store.state.draft.cover.fontSize, 78);
    expect(store.state.draft.cover.colorValue, 0x80FFE044);
    expect(store.state.draft.cover.xNormalized, .42);
    expect(store.state.draft.cover.yNormalized, .18);
    expect(store.state.production.subtitleEnabled, isFalse);
    expect(store.state.syncStatus, SyncStatus.synced);
  });

  test('fractional asset IDs are never rebound to integer assets', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          ..._projectJson(26, 5),
          'config_json': jsonEncode({
            'schema_version': 1,
            'script': '文案',
            'avatar_asset_id': 64.9,
            'voice_asset_id': 65.1,
            'source_video_asset_id': 61.5,
          }),
        },
      ),
    );
    when(apiClient.patch<Map<String, dynamic>>(
      '/projects/26',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: _projectJson(26, 6),
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState().copyWith(
        assets: const [
          PrototypeAsset(
            id: '64',
            name: '数字人',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: '65',
            name: '声音',
            kind: PrototypeAssetKind.voice,
            description: '',
            voiceReferenceText: '真实参考文本',
          ),
        ],
      ),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    expect(await store.openRemoteProject('26'), isTrue);
    expect(store.state.draft.avatarId, isNull);
    expect(store.state.draft.voiceId, isNull);
    expect(store.state.draft.sourceVideoAssetId, isNull);

    await store.saveRemote();
    final payload = verify(apiClient.patch<Map<String, dynamic>>(
      '/projects/26',
      data: captureAnyNamed('data'),
    )).captured.single as Map<String, dynamic>;
    final savedConfig =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    expect(savedConfig, isNot(contains('source_video_asset_id')));
    expect(savedConfig, isNot(contains('source_audio_asset_id')));
  });

  test('opening another project clears prior draft and transient state',
      () async {
    final apiClient = MockApiClient();
    var requestCount = 0;
    when(apiClient.get<Map<String, dynamic>>(any))
        .thenAnswer((invocation) async {
      requestCount += 1;
      final projectId = requestCount == 1 ? 25 : 26;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/$projectId'),
        statusCode: 200,
        data: {
          ..._projectJson(projectId, requestCount),
          'title': requestCount == 1 ? '项目 A' : '项目 B',
          'config_json': jsonEncode(requestCount == 1
              ? {
                  'schema_version': 1,
                  'script': 'A 文案',
                  'source_video_asset_id': 61,
                  'scenes': [
                    {
                      'id': 'scene-a',
                      'title': 'A 画面',
                      'mode': 'fullscreen',
                      'start_seconds': 1,
                      'end_seconds': 2,
                    },
                  ],
                }
              : {'schema_version': 1, 'script': 'B 文案'}),
        },
      );
    });
    final defaults = emptyPrototypeState();
    final store = PrototypeStore(
      initialState: defaults.copyWith(
        assets: const [
          PrototypeAsset(
            id: 'local-avatar',
            name: '测试人物',
            kind: PrototypeAssetKind.avatar,
            description: '',
          ),
          PrototypeAsset(
            id: 'local-voice',
            name: '测试声音',
            kind: PrototypeAssetKind.voice,
            description: '',
            voiceReferenceText: '测试参考文案',
          ),
        ],
      ),
      generationDuration: const Duration(milliseconds: 20),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    expect(await store.openRemoteProject('25'), isTrue);
    store.previewRewrite('精简');
    store.selectAvatar('local-avatar');
    store.selectVoice('local-voice');
    store.startGeneration();
    expect(store.state.generation.status, GenerationStatus.running);
    store.setTitleEnabled(false);
    store.setCover(const PrototypeCover(
      mode: '上传图片',
      title: 'A 封面',
      assetId: '99',
    ));

    expect(await store.openRemoteProject('26'), isTrue);

    expect(store.state.draft.title, '项目 B');
    expect(store.state.draft.script, 'B 文案');
    expect(store.state.draft.sourceVideoAssetId, isNull);
    expect(store.state.draft.scenes, isEmpty);
    expect(store.state.draft.cover.mode, defaults.draft.cover.mode);
    expect(store.state.draft.cover.title, '项目 B');
    expect(store.state.rewritePreview, isNull);
    expect(store.state.generation.status, GenerationStatus.idle);
    await Future<void>.delayed(store.generationDuration);
    expect(store.state.generation.status, GenerationStatus.idle);
    expect(store.state.production.titleEnabled, isFalse);
    expect(store.state.draft.cover.enabled, isFalse);
  });

  test('opening completed project restores generated output', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          ..._projectJson(26, 5),
          'task_status': 'completed',
          'task_progress': 100,
          'output_asset_id': 97,
          'config_json': jsonEncode({
            'schema_version': 1,
            'script': '已完成文案',
          }),
        },
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    expect(await store.openRemoteProject('26'), isTrue);
    expect(store.state.generation.status, GenerationStatus.completed);
    expect(store.state.generation.progress, 100);
    expect(store.state.generation.outputAssetId, 97);
    expect(store.state.generation.stage, '成品已生成');
  });

  test('opened project saves with PATCH and restored config version', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          ..._projectJson(26, 5),
          'config_json': jsonEncode({
            'schema_version': 1,
            'script': '恢复文案',
            'future_field': '保留',
            'subtitle': {
              'enabled': true,
              'future_option': '保留字幕字段',
            },
            'scenes': [
              {
                'id': 'scene-1',
                'asset_id': 81,
                'title': '已有场景',
                'future_scene_option': '保留场景字段',
              },
            ],
          }),
        },
      ),
    );
    when(apiClient.patch<Map<String, dynamic>>(
      '/projects/26',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: _projectJson(26, 6),
      ),
    );
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    expect(await store.openRemoteProject('26'), isTrue);
    await store.saveRemote();

    final payload = verify(apiClient.patch<Map<String, dynamic>>(
      '/projects/26',
      data: captureAnyNamed('data'),
    )).captured.single as Map<String, dynamic>;
    expect(payload['config_version'], 5);
    final savedConfig =
        jsonDecode(payload['config_json'] as String) as Map<String, dynamic>;
    expect(savedConfig['future_field'], '保留');
    expect(
      (savedConfig['subtitle'] as Map<String, dynamic>)['future_option'],
      '保留字幕字段',
    );
    expect(
      ((savedConfig['scenes'] as List).single
          as Map<String, dynamic>)['future_scene_option'],
      '保留场景字段',
    );
    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: anyNamed('data'),
    ));
  });

  test('missing project schema opens as legacy version one', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          ..._projectJson(26, 5),
          'config_json': '{"script":"legacy script"}',
        },
      ),
    );
    final base = emptyPrototypeState();
    final store = PrototypeStore(
      initialState: base,
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    expect(await store.openRemoteProject('26'), isTrue);
    expect(store.state.draft.script, 'legacy script');
    expect(store.state.projectId, 26);
  });

  test('opening a project while another open is pending is ignored', () async {
    final apiClient = MockApiClient();
    final response = Completer<Response<Map<String, dynamic>>>();
    when(apiClient.get<Map<String, dynamic>>('/projects/26'))
        .thenAnswer((_) => response.future);
    final store = PrototypeStore(
      initialState: emptyPrototypeState(),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    final first = store.openRemoteProject('26');
    final second = store.openRemoteProject('26');
    response.complete(Response<Map<String, dynamic>>(
      requestOptions: RequestOptions(path: '/projects/26'),
      statusCode: 200,
      data: {
        ..._projectJson(26, 5),
        'config_json': '{"schema_version":1,"script":"恢复文案"}',
      },
    ));

    expect(await first, isTrue);
    expect(await second, isFalse);
    verify(apiClient.get<Map<String, dynamic>>('/projects/26')).called(1);
  });

  test('unknown project schema keeps the current draft unchanged', () async {
    final apiClient = MockApiClient();
    when(apiClient.get<Map<String, dynamic>>('/projects/26')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/26'),
        statusCode: 200,
        data: {
          ..._projectJson(26, 5),
          'config_json': '{"schema_version":2,"script":"不能覆盖"}',
        },
      ),
    );
    final base = demoPrototypeState();
    final store = PrototypeStore(
      initialState: base.copyWith(remoteMode: true),
      remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
    );

    final opened = await store.openRemoteProject('26');

    expect(opened, isFalse);
    expect(store.state.draft, same(base.draft));
    expect(store.state.projectId, isNull);
    expect(store.state.syncStatus, SyncStatus.error);
    expect(store.state.syncError, contains('升级'));
  });
}

Map<String, dynamic> _projectJson(int id, int version) => {
      'id': id,
      'owner_user_id': 2,
      'title': '测试项目',
      'config_json':
          '{"schema_version":1,"subtitle":{"enabled":true,"font_size":28,"color_value":2164195583.0,"position":"底部"}}',
      'config_version': version,
      'output_asset_id': null,
      'output_expires_at': null,
      'created_at': '2026-08-10T00:00:00Z',
      'updated_at': '2026-08-10T00:00:00Z',
    };

Map<String, dynamic> _assetJson(
  int id, {
  required String role,
  required String status,
  String? thumbnailUrl,
  Map<String, dynamic>? validationResult,
  String? voiceReferenceText,
  String? mimeType,
  int? librarySequence,
}) =>
    {
      'id': id,
      'filename': '$role-$id',
      'asset_type': role == 'voice' ? 'audio' : 'video',
      'asset_role': role,
      if (mimeType != null) 'mime_type': mimeType,
      if (librarySequence != null) 'library_sequence': librarySequence,
      'status': status,
      if (thumbnailUrl != null) 'thumbnail_url': thumbnailUrl,
      if (validationResult != null) 'validation_result': validationResult,
      if (voiceReferenceText != null)
        'voice_reference_text': voiceReferenceText,
      'created_at': '2026-08-10T00:00:00Z',
      'updated_at': '2026-08-10T00:00:00Z',
    };
