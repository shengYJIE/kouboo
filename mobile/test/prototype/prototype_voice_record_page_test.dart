import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/features/assets/asset_service.dart';
import 'package:kouboo/features/projects/project_service.dart';
import 'package:kouboo/features/prototype/pages/prototype_voice_record_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';

import '../projects/project_service_test.mocks.dart';
import '../assets/asset_service_test.mocks.dart' show MockDio;

class FakeVoiceRecorder implements VoiceRecorder {
  bool permissionGranted = true;
  var startCalls = 0;
  var pauseCalls = 0;
  var resumeCalls = 0;
  var stopCalls = 0;
  var cancelCalls = 0;
  var disposed = false;
  String? recordedPath;
  bool returnNullOnStop = false;
  int recordedBytes = 32;

  @override
  Future<bool> hasPermission() async => permissionGranted;

  @override
  Future<void> start(String path) async {
    startCalls += 1;
    recordedPath = path;
    final file = File(path);
    file.parent.createSync(recursive: true);
    file.writeAsBytesSync(List.filled(recordedBytes, 7));
  }

  @override
  Future<void> pause() async => pauseCalls += 1;

  @override
  Future<void> resume() async => resumeCalls += 1;

  @override
  Future<String?> stop() async {
    stopCalls += 1;
    return returnNullOnStop ? null : recordedPath;
  }

  @override
  Future<void> cancel() async {
    cancelCalls += 1;
    final path = recordedPath;
    if (path != null) {
      final file = File(path);
      if (file.existsSync()) file.deleteSync();
    }
  }

  @override
  Future<void> dispose() async => disposed = true;
}

class _Harness {
  _Harness(this.apiClient, this.uploadDio);

  final MockApiClient apiClient;
  final MockDio uploadDio;

  void stubUploadSuccess({
    int assetId = 41,
    String status = 'ready',
    String voiceReferenceText = 'Whisper 实际转写',
  }) {
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        data: {
          'asset_id': assetId,
          'upload_url': 'https://oss.example/upload',
        },
        statusCode: 201,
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
      '/assets/$assetId/prepare',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/$assetId/prepare'),
        data: {'asset_id': assetId, 'status': 'processing', 'task_id': 91},
        statusCode: 202,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/assets/$assetId')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets/$assetId'),
        data: {
          'id': assetId,
          'owner_user_id': 2,
          'asset_type': 'audio',
          'asset_role': 'voice',
          'filename': 'voice.m4a',
          's3_key': 'users/2/audio/voice.m4a',
          'mime_type': 'audio/mp4',
          'size_bytes': 32,
          'is_deleted': false,
          'status': status,
          if (status == 'failed')
            'validation_result': {'error_message': '背景噪音过大'},
          if (status == 'ready') 'voice_reference_text': voiceReferenceText,
          'created_at': '2026-08-10T00:00:00Z',
          'updated_at': '2026-08-10T00:00:00Z',
        },
        statusCode: 200,
      ),
    );
  }
}

Future<({PrototypeStore store, FakeVoiceRecorder recorder})> openRecordPage(
  WidgetTester tester, {
  required FakeVoiceRecorder recorder,
  required PrototypeStore store,
  VoiceFilePreview? previewFile,
  OpenVoiceAppSettings? openAppSettings,
}) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: MaterialApp(
        home: Builder(
          builder: (context) => FilledButton(
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => PrototypeVoiceRecordPage(
                  recorderFactory: () => recorder,
                  appDirectoryBuilder: () async =>
                      Directory.systemTemp.createTempSync('kouboo-rec-'),
                  previewFile: previewFile,
                  openAppSettings: openAppSettings,
                ),
              ),
            ),
            child: const Text('打开'),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('打开'));
  await tester.pumpAndSettle();
  return (store: store, recorder: recorder);
}

PrototypeStore remoteStore(MockApiClient apiClient, MockDio uploadDio) {
  final base = demoPrototypeState();
  return PrototypeStore(
    initialState: base.copyWith(
      remoteMode: true,
      assets: const [],
      draft: base.draft.copyWith(voiceId: null, voiceReferenceText: ''),
    ),
    remoteCoordinator: RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient, uploadDio: uploadDio),
    ),
  );
}

void main() {
  testWidgets('shows the fixed reference text without an editable field',
      (tester) async {
    final apiClient = MockApiClient();
    await openRecordPage(
      tester,
      recorder: FakeVoiceRecorder(),
      store: remoteStore(apiClient, MockDio()),
    );

    expect(find.text(PrototypeVoiceRecordPage.defaultScript), findsOneWidget);
    expect(find.text('可选朗读提示'), findsOneWidget);
    expect(find.byKey(const Key('voice-script-field')), findsNothing);
  });

  testWidgets('submit stays disabled before ten seconds', (tester) async {
    final apiClient = MockApiClient();
    final harness = _Harness(apiClient, MockDio())..stubUploadSuccess();
    final recorder = FakeVoiceRecorder();
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, harness.uploadDio),
    );

    FilledButton submit() => tester.widget<FilledButton>(
          find.widgetWithText(FilledButton, '使用这段声音'),
        );
    expect(submit().onPressed, isNull);

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    expect(recorder.startCalls, 1);

    await tester.pump(const Duration(seconds: 5));
    expect(find.text('5 秒 / 30 秒'), findsOneWidget);
    expect(submit().onPressed, isNull);

    await tester.pump(const Duration(seconds: 6));
    expect(find.text('11 秒 / 30 秒'), findsOneWidget);
    expect(submit().onPressed, isNotNull);
  });

  testWidgets('recording auto stops at thirty seconds', (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder();
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 30));
    await tester.pump();

    expect(recorder.stopCalls, 1);
    expect(find.text('30 秒 / 30 秒'), findsOneWidget);
  });

  testWidgets('pause resume and re-record control the recorder',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder();
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 12));

    await tester.tap(find.text('暂停'));
    await tester.pump();
    expect(recorder.pauseCalls, 1);

    await tester.tap(find.text('继续'));
    await tester.pump();
    expect(recorder.resumeCalls, 1);

    await tester.tap(find.text('重新录制'));
    await tester.pump();
    expect(recorder.cancelCalls, 1);
    expect(find.text('0 秒 / 30 秒'), findsOneWidget);
    final submit = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '使用这段声音'),
    );
    expect(submit.onPressed, isNull);
  });

  testWidgets('paused time does not unlock submit or trigger auto stop',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder();
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 5));
    await tester.tap(find.text('暂停'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 31));

    expect(find.text('5 秒 / 30 秒'), findsOneWidget);
    expect(recorder.stopCalls, 0);
    final submit = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, '使用这段声音'),
    );
    expect(submit.onPressed, isNull);
  });

  testWidgets('app interruption pauses the active recording and can continue',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder();
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();

    expect(recorder.pauseCalls, 1);
    expect(find.text('已暂停'), findsOneWidget);

    await tester.tap(find.text('继续'));
    await tester.pump();
    expect(recorder.resumeCalls, 1);
  });

  testWidgets(
      'a completed recording can be previewed but not falsely continued',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder();
    final previews = <String>[];
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
      previewFile: (filePath) async => previews.add(filePath),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.tap(find.text('完成录制'));
    await tester.pump();

    expect(find.text('继续录制'), findsNothing);
    expect(find.text('试听录音'), findsOneWidget);
    await tester.tap(find.text('试听录音'));
    await tester.pump();
    expect(previews, [recorder.recordedPath]);
  });

  testWidgets('denied microphone permission explains the failure',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder()..permissionGranted = false;
    var settingsOpened = false;
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
      openAppSettings: () async => settingsOpened = true,
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();

    expect(recorder.startCalls, 0);
    expect(find.textContaining('麦克风权限'), findsOneWidget);
    expect(find.text('打开系统设置'), findsOneWidget);
    await tester.tap(find.text('打开系统设置'));
    await tester.pump();
    expect(settingsOpened, isTrue);
  });

  testWidgets('submit uploads prepares and adopts the ready voice',
      (tester) async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    _Harness(apiClient, uploadDio).stubUploadSuccess();
    final recorder = FakeVoiceRecorder();
    final store = remoteStore(apiClient, uploadDio);
    await openRecordPage(tester, recorder: recorder, store: store);

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 11));
    await tester.tap(find.widgetWithText(FilledButton, '使用这段声音'));
    await tester.pumpAndSettle();

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets/41/prepare',
      data: <String, dynamic>{},
    )).called(1);
    expect(store.state.draft.voiceId, '41');
    expect(
      store.state.draft.voiceReferenceText,
      'Whisper 实际转写',
    );
    expect(store.state.assets.single.id, '41');
    expect(find.text('录制声音样本'), findsNothing);
  });

  testWidgets('null stop path falls back to the allocated recording file',
      (tester) async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    _Harness(apiClient, uploadDio).stubUploadSuccess();
    final recorder = FakeVoiceRecorder()..returnNullOnStop = true;
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, uploadDio),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 11));
    await tester.tap(find.widgetWithText(FilledButton, '使用这段声音'));
    await tester.pumpAndSettle();

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).called(1);
  });

  testWidgets('zero byte recordings are rejected before upload',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder()..recordedBytes = 0;
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 11));
    await tester.tap(find.text('完成录制'));
    await tester.pump();

    expect(find.textContaining('录音文件不存在或为空'), findsOneWidget);
    verifyNever(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    ));
  });

  testWidgets(
      'an interrupted upload retries the same recording as a new upload',
      (tester) async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    when(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/assets'),
        data: {'asset_id': 41, 'upload_url': 'https://oss.example/upload'},
        statusCode: 201,
      ),
    );
    when(uploadDio.put<void>(
      'https://oss.example/upload',
      data: anyNamed('data'),
      options: anyNamed('options'),
      onSendProgress: anyNamed('onSendProgress'),
    )).thenThrow(
      DioException(
        requestOptions: RequestOptions(path: 'https://oss.example/upload'),
        type: DioExceptionType.connectionError,
      ),
    );
    final recorder = FakeVoiceRecorder();
    final store = remoteStore(apiClient, uploadDio);
    await openRecordPage(tester, recorder: recorder, store: store);

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 11));
    await tester.tap(find.widgetWithText(FilledButton, '使用这段声音'));
    await tester.pumpAndSettle();

    expect(find.textContaining('网络连接失败'), findsOneWidget);
    expect(find.text('重新上传'), findsOneWidget);
    expect(store.state.draft.voiceId, isNull);

    _Harness(apiClient, uploadDio).stubUploadSuccess();
    await tester.tap(find.text('重新上传'));
    await tester.pumpAndSettle();

    verify(apiClient.post<Map<String, dynamic>>(
      '/assets',
      data: anyNamed('data'),
    )).called(2);
    expect(recorder.startCalls, 1);
    expect(store.state.draft.voiceId, '41');
  });

  testWidgets('a rejected voice keeps the validation reason', (tester) async {
    final apiClient = MockApiClient();
    final uploadDio = MockDio();
    _Harness(apiClient, uploadDio).stubUploadSuccess(status: 'failed');
    final recorder = FakeVoiceRecorder();
    final store = remoteStore(apiClient, uploadDio);
    await openRecordPage(tester, recorder: recorder, store: store);

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 11));
    await tester.tap(find.widgetWithText(FilledButton, '使用这段声音'));
    await tester.pumpAndSettle();

    expect(find.textContaining('背景噪音过大'), findsOneWidget);
    expect(store.state.draft.voiceId, isNull);
    expect(store.state.assets, isEmpty);
  });

  testWidgets('leaving the page releases the timer and recorder',
      (tester) async {
    final apiClient = MockApiClient();
    final recorder = FakeVoiceRecorder();
    await openRecordPage(
      tester,
      recorder: recorder,
      store: remoteStore(apiClient, MockDio()),
    );

    await tester.tap(find.text('开始录音'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 3));
    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(recorder.disposed, isTrue);
  });
}
