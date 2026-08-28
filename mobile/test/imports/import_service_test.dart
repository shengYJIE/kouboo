import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/features/imports/import_service.dart';
import '../projects/project_service_test.mocks.dart';

void main() {
  test('imports Douyin into owned project and asset IDs', () async {
    final apiClient = MockApiClient();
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
          'video_id': '7123',
          'title': '公开口播样本',
          'duration': 12.5,
          'channel_used': 'primary',
          'project_id': 31,
          'video_asset_id': null,
          'source_audio_asset_id': null,
          'transcription_task_id': 34,
        },
      ),
    );

    final result = await ImportService(apiClient).importDouyin(
      'https://v.douyin.com/example/',
    );

    expect(result.projectId, 31);
    expect(result.videoAssetId, isNull);
    expect(result.sourceAudioAssetId, isNull);
    expect(result.transcriptionTaskId, 34);
    final request = verify(apiClient.post<Map<String, dynamic>>(
      '/imports/douyin',
      data: {
        'share_text': 'https://v.douyin.com/example/',
        'transcript_only': true,
      },
      options: captureAnyNamed('options'),
    )).captured.single as Options;
    expect(request.receiveTimeout, const Duration(minutes: 3));
  });

  test('polls the ASR task and returns the extracted whole script', () async {
    final apiClient = MockApiClient();
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/tasks/34'))
        .thenAnswer((_) async {
      calls++;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/34'),
        statusCode: 200,
        data: {
          'id': 34,
          'status': calls == 1 ? 'processing' : 'completed',
          'progress': calls == 1 ? 50 : 100,
          'output_data': calls == 1 ? null : '{"text":"提取后的整段文案。"}',
          'error_message': null,
        },
      );
    });

    final text = await ImportService(apiClient).waitForTranscription(
      34,
      interval: Duration.zero,
    );

    expect(text, '提取后的整段文案。');
    expect(calls, 2);
  });

  test('ASR polling default interval is one second', () async {
    final apiClient = MockApiClient();
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/tasks/34'))
        .thenAnswer((_) async {
      calls++;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/34'),
        statusCode: 200,
        data: {
          'id': 34,
          'status': calls == 1 ? 'processing' : 'completed',
          'output_data': '{"text":"完成"}',
        },
      );
    });

    final stopwatch = Stopwatch()..start();
    await ImportService(apiClient).waitForTranscription(34);
    stopwatch.stop();

    expect(calls, 2);
    expect(stopwatch.elapsed,
        greaterThanOrEqualTo(const Duration(milliseconds: 900)));
    expect(stopwatch.elapsed, lessThan(const Duration(milliseconds: 1800)));
  });

  test('polls one task with bounded backoff and reports visible stages',
      () async {
    final apiClient = MockApiClient();
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/tasks/34'))
        .thenAnswer((_) async {
      calls++;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/34'),
        statusCode: 200,
        data: {
          'id': 34,
          'status': calls == 1
              ? 'pending'
              : calls < 4
                  ? 'processing'
                  : 'completed',
          'progress': calls == 2 ? 10 : 50,
          'output_data': calls == 4 ? '{"text":"完成"}' : null,
        },
      );
    });
    final stages = <String>[];
    final delays = <Duration>[];

    final text = await ImportService(apiClient).waitForTranscription(
      34,
      interval: const Duration(milliseconds: 10),
      onStage: stages.add,
      delay: (value) async => delays.add(value),
    );

    expect(text, '完成');
    expect(stages, containsAllInOrder(['等待算力', '下载视频', '识别文案']));
    expect(delays, const [
      Duration(milliseconds: 10),
      Duration(milliseconds: 20),
      Duration(milliseconds: 40),
    ]);
    verify(apiClient.get<Map<String, dynamic>>('/tasks/34')).called(4);
    verifyNever(
        apiClient.get<Map<String, dynamic>>(argThat(isNot('/tasks/34'))));
  });

  test('prepares an uploaded source asset for transcription', () async {
    final apiClient = MockApiClient();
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

    final result = await ImportService(apiClient).prepareUploadedAsset(41);

    expect(result.projectId, 42);
    expect(result.videoAssetId, isNull);
    expect(result.sourceAudioAssetId, 41);
    expect(result.transcriptionTaskId, 43);
  });
}
