import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/annotations.dart';
import 'package:mockito/mockito.dart';

import 'package:kouboo/core/api/api_client.dart';
import 'package:kouboo/features/projects/project_service.dart';
import 'package:kouboo/features/projects/models/project.dart';

@GenerateMocks([ApiClient])
import 'project_service_test.mocks.dart';

Map<String, dynamic> projectJson({
  int id = 7,
  int configVersion = 1,
  String configJson = '{"schema_version":1,"script":"测试文案"}',
  String? taskStatus,
  int? taskProgress,
  String? coverUrl,
}) {
  return {
    'id': id,
    'owner_user_id': 2,
    'title': '测试项目',
    'config_json': configJson,
    'config_version': configVersion,
    'output_asset_id': null,
    'output_expires_at': null,
    'task_status': taskStatus,
    'task_progress': taskProgress,
    'cover_url': coverUrl,
    'created_at': '2026-08-10T00:00:00Z',
    'updated_at': '2026-08-10T00:00:00Z',
  };
}

void main() {
  late MockApiClient apiClient;
  late ProjectService service;

  setUp(() {
    apiClient = MockApiClient();
    service = ProjectService(apiClient);
  });

  test('normalizes legacy subtitle sizes written by the production editor', () {
    final project = Project.fromJson(
      projectJson(
        configJson: '''
{"schema_version":1,"subtitle":{"enabled":true,"template":"简约高亮","font_size":28,"color_value":2164195583.0,"position":"底部"}}
''',
      ),
    );

    expect(project.config.subtitle, isNotNull);
    expect(project.config.subtitle!.enabled, isTrue);
    expect(project.config.subtitle!.fontSize, 72);
    expect(project.config.subtitle!.fontColor, '#80FF00FF');
    expect(project.config.subtitle!.opacity, 1);
  });

  test('parses the backend project array and versioned config', () async {
    when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
      (_) async => Response<List<dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        data: [
          projectJson(
            taskStatus: 'processing',
            taskProgress: 73,
            coverUrl: 'https://oss.example/preview.jpg',
          )
        ],
        statusCode: 200,
      ),
    );

    final projects = await service.getProjects();

    expect(projects.items.single.id, '7');
    expect(projects.items.single.name, '测试项目');
    expect(projects.items.single.configVersion, 1);
    expect(projects.items.single.rawConfig['script'], '测试文案');
    expect(projects.items.single.status, ProjectStatus.processing);
    expect(projects.items.single.taskProgress, 73);
    expect(projects.items.single.coverUrl, 'https://oss.example/preview.jpg');
  });

  test('updates a project with PATCH and config_version', () async {
    when(apiClient.patch<Map<String, dynamic>>(
      '/projects/7',
      data: {
        'title': '新标题',
        'config_json': '{"schema_version":1}',
        'config_version': 3,
      },
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7'),
        data: projectJson(configVersion: 4),
        statusCode: 200,
      ),
    );

    final project = await service.updateProject(
      '7',
      title: '新标题',
      configJson: '{"schema_version":1}',
      configVersion: 3,
    );

    expect(project.configVersion, 4);
  });

  test('creates a backend project with title and config_json', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: {
        'title': '新项目',
        'config_json': '{}',
      },
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects'),
        data: projectJson(),
        statusCode: 201,
      ),
    );

    final project = await service.createProject(
      const CreateProjectRequest(name: '新项目'),
    );

    expect(project.name, '测试项目');
  });

  test('uses position and PATCH for sentence updates', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/sentences',
      data: {'text': '第一句', 'emotion': 'neutral', 'position': 0},
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/sentences'),
        data: {
          'id': 11,
          'project_id': 7,
          'position': 0,
          'text': '第一句',
          'emotion': 'neutral',
          'text_version': 1,
          'audio_version': 0,
          'lipsync_version': 0,
          'render_version': 0,
          'created_at': '2026-08-10T00:00:00Z',
          'updated_at': '2026-08-10T00:00:00Z',
        },
        statusCode: 201,
      ),
    );
    when(apiClient.patch<Map<String, dynamic>>(
      '/projects/7/sentences/11',
      data: {'text': '更新句子', 'emotion': 'happy'},
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/sentences/11'),
        data: {
          'id': 11,
          'project_id': 7,
          'position': 0,
          'text': '更新句子',
          'emotion': 'happy',
          'text_version': 2,
          'audio_version': 0,
          'lipsync_version': 0,
          'render_version': 0,
          'created_at': '2026-08-10T00:00:00Z',
          'updated_at': '2026-08-10T00:00:00Z',
        },
        statusCode: 200,
      ),
    );

    final sentence = await service.addSentence('7', '第一句', 0);
    final updated = await service.updateSentence(
      '7',
      '11',
      {'text': '更新句子', 'emotion': 'happy'},
    );

    expect(sentence.text, '第一句');
    expect(updated.text, '更新句子');
  });

  test('rewrites a whole script through the project task contract', () async {
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/rewrite',
      data: {'text': '原文', 'style_prompt': '自然口语'},
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/rewrite'),
        statusCode: 202,
        data: {'id': 88, 'status': 'pending'},
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/88')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/88'),
        statusCode: 200,
        data: {
          'id': 88,
          'status': 'completed',
          'progress': 100,
          'output_data': '{"rewritten_sentences":["第一段。","第二段。"]}',
          'created_at': '2026-08-10T00:00:00Z',
        },
      ),
    );

    final taskId = await service.rewriteProject(
      '7',
      const RewriteRequest(text: '原文', style: RewriteStyle.casual),
    );
    final rewritten = await service.pollRewriteTask(
      taskId,
      interval: Duration.zero,
    );

    expect(taskId, 88);
    expect(rewritten.rewritten, '第一段。第二段。');
  });

  test('generates and polls a structured marketing copy task', () async {
    const brief = CopywritingBrief(
      template: 'douyin_short_video',
      maxLength: 200,
      productName: 'Coffee',
      sellingPoints: 'Low acid',
      targetAudience: 'Office workers',
      promotion: 'Buy one get one',
      personaStyle: 'Warm',
    );
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/copywriting',
      data: brief.toJson(),
    )).thenAnswer(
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
          'id': 88,
          'status': 'completed',
          'output_data':
              '{"generated_text":"Real marketing copy","confidence":0.9}',
          'created_at': '2026-08-10T00:00:00Z',
        },
      ),
    );

    final taskId = await service.generateCopywriting('7', brief);
    final result = await service.pollCopywritingTask(
      taskId,
      interval: Duration.zero,
    );

    expect(taskId, 88);
    expect(result.generatedText, 'Real marketing copy');
    verify(apiClient.post<Map<String, dynamic>>(
      '/projects/7/copywriting',
      data: brief.toJson(),
    )).called(1);
  });

  test('rewrite polling default interval is one second', () async {
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/tasks/88'))
        .thenAnswer((_) async {
      calls++;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/88'),
        statusCode: 200,
        data: {
          'id': 88,
          'status': calls == 1 ? 'processing' : 'completed',
          'output_data': '{"rewritten_sentences":["完成"]}',
          'created_at': '2026-08-10T00:00:00Z',
        },
      );
    });

    final stopwatch = Stopwatch()..start();
    await service.pollRewriteTask(88);
    stopwatch.stop();

    expect(calls, 2);
    expect(stopwatch.elapsed,
        greaterThanOrEqualTo(const Duration(milliseconds: 900)));
    expect(stopwatch.elapsed, lessThan(const Duration(milliseconds: 1800)));
  });

  test('generates with asset IDs and parses integer task/output data',
      () async {
    const request = ProjectGenerateRequest(
      sourceAudioAssetId: 21,
      voiceAssetId: 22,
      voiceReferenceText: 'reference',
      avatarAssetId: 23,
      stylePrompt: '自然口播',
    );
    expect(request.toJson(), containsPair('voice_reference_text', 'reference'));
    when(apiClient.post<Map<String, dynamic>>(
      '/projects/7/generate',
      data: request.toJson(),
    )).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/projects/7/generate'),
        data: {
          'task_id': 99,
          'project_id': 7,
          'status': 'pending',
          'required_capability': 'video_generation',
        },
        statusCode: 202,
      ),
    );
    when(apiClient.get<Map<String, dynamic>>('/tasks/99')).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        data: {
          'id': 99,
          'owner_user_id': 2,
          'task_type': 'video_generation',
          'status': 'completed',
          'progress': 100,
          'input_data': '{"project_id":7}',
          'output_data':
              '{"final_video_url":"https://cdn.example/video.mp4","output_asset_id":77,"duration_ms":2300}',
          'error_message': null,
          'retry_count': 0,
          'started_at': '2026-08-10T00:00:00Z',
          'completed_at': '2026-08-10T00:01:00Z',
          'created_at': '2026-08-10T00:00:00Z',
          'updated_at': '2026-08-10T00:01:00Z',
        },
        statusCode: 200,
      ),
    );

    final taskId = await service.generateVideo('7', request);
    final task = await service.getGenerationTask(taskId);

    expect(taskId, 99);
    expect(task.id, 99);
    expect(task.projectId, 7);
    expect(task.videoUrl, 'https://cdn.example/video.mp4');
    expect(task.outputAssetId, 77);
    expect(task.durationMs, 2300);
  });

  test('generation polling can wait for the server terminal state', () async {
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/tasks/99'))
        .thenAnswer((_) async {
      calls++;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: {
          'id': 99,
          'status': calls < 3 ? 'processing' : 'completed',
          'progress': calls < 3 ? 43 : 100,
          'output_data': calls < 3
              ? '{}'
              : '{"final_video_url":"https://cdn.example/video.mp4"}',
          'created_at': '2026-08-10T00:00:00Z',
        },
      );
    });

    final task = await service.pollGenerationTask(
      99,
      interval: Duration.zero,
      timeout: null,
    );

    expect(calls, 3);
    expect(task.status, GenerationStatus.completed);
  });

  test('generation polling survives a transient connection failure', () async {
    var calls = 0;
    when(apiClient.get<Map<String, dynamic>>('/tasks/99'))
        .thenAnswer((_) async {
      calls++;
      if (calls == 1) {
        throw DioException(
          requestOptions: RequestOptions(path: '/tasks/99'),
          type: DioExceptionType.connectionError,
        );
      }
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/99'),
        statusCode: 200,
        data: {
          'id': 99,
          'status': calls == 2 ? 'processing' : 'completed',
          'progress': calls == 2 ? 12 : 100,
          'created_at': '2026-08-10T00:00:00Z',
        },
      );
    });

    final task = await service.pollGenerationTask(
      99,
      interval: Duration.zero,
    );

    expect(calls, 3);
    expect(task.status, GenerationStatus.completed);
  });

  test('parses queue stage retry and timestamps', () {
    final task = GenerationTask.fromJson(const {
      'id': 9,
      'status': 'pending',
      'progress': 0,
      'input_data': '{"project_id":60}',
      'queue_position': 3,
      'ahead_count': 2,
      'estimated_wait_seconds': null,
      'stage': 'queued',
      'stage_progress': 0,
      'retry_count': 0,
      'max_retries': 1,
      'queued_at': '2026-08-16T10:00:00Z',
      'created_at': '2026-08-16T10:00:00Z',
    });

    expect(task.queuePosition, 3);
    expect(task.aheadCount, 2);
    expect(task.stage, 'queued');
    expect(task.estimatedWaitSeconds, isNull);
    expect(task.maxRetries, 1);
    expect(task.queuedAt, DateTime.utc(2026, 8, 16, 10));
  });

  test('malformed optional task fields do not stop polling', () {
    final task = GenerationTask.fromJson(const {
      'id': 9,
      'status': 'processing',
      'progress': 'bad',
      'input_data': 'not-json',
      'output_data': 'not-json',
      'queue_position': 'bad',
      'stage_progress': 'bad',
      'created_at': 'bad',
    });

    expect(task.progress, 0);
    expect(task.queuePosition, isNull);
    expect(task.stageProgress, 0);
  });

  test('generation request serializes a stable idempotency key', () {
    const request = ProjectGenerateRequest(
      voiceAssetId: 22,
      avatarAssetId: 23,
      idempotencyKey: 'generation-submit-1',
    );

    expect(request.toJson()['idempotency_key'], 'generation-submit-1');
    expect(request.toJson()['idempotency_key'], 'generation-submit-1');
  });

  test('generation polling reads the current foreground interval each round',
      () async {
    var calls = 0;
    var foreground = true;
    final waits = <Duration>[];
    when(apiClient.get<Map<String, dynamic>>('/tasks/77'))
        .thenAnswer((_) async {
      calls++;
      return Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/tasks/77'),
        data: {
          'id': 77,
          'status': calls == 3 ? 'completed' : 'processing',
          'progress': calls == 3 ? 100 : 50,
          'created_at': '2026-08-16T10:00:00Z',
        },
      );
    });

    await service.pollGenerationTask(
      77,
      nextInterval: () =>
          foreground ? const Duration(seconds: 3) : const Duration(seconds: 15),
      wait: (duration) async {
        waits.add(duration);
        foreground = false;
      },
    );

    expect(waits, const [Duration(seconds: 3), Duration(seconds: 15)]);
  });

  test('cancels a backend task', () async {
    when(apiClient.post<void>('/tasks/99/cancel')).thenAnswer(
      (_) async => Response<void>(
        requestOptions: RequestOptions(path: '/tasks/99/cancel'),
        statusCode: 204,
      ),
    );

    await service.cancelTask(99);

    verify(apiClient.post<void>('/tasks/99/cancel')).called(1);
  });
}
