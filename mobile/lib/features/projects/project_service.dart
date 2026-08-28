import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';

import '../../core/api/api_client.dart';
import 'models/project.dart';

/// 项目服务
class ProjectService {
  final ApiClient _apiClient;

  ProjectService(this._apiClient);

  /// 获取项目列表
  Future<ProjectsResponse> getProjects({
    ProjectStatus? status,
    int page = 1,
    int pageSize = 20,
  }) async {
    final response = await _apiClient.get<List<dynamic>>('/projects');
    return ProjectsResponse.fromList(response.data!);
  }

  /// 获取项目详情
  Future<Project> getProject(String projectId) async {
    final response = await _apiClient.get<Map<String, dynamic>>(
      '/projects/$projectId',
    );

    return Project.fromJson(response.data!);
  }

  /// 创建项目
  Future<Project> createProject(CreateProjectRequest request) async {
    final response = await _apiClient.post<Map<String, dynamic>>(
      '/projects',
      data: request.toJson(),
    );

    return Project.fromJson(response.data!);
  }

  /// 更新项目
  Future<Project> updateProject(
    String projectId, {
    String? title,
    required String configJson,
    required int configVersion,
  }) async {
    final response = await _apiClient.patch<Map<String, dynamic>>(
      '/projects/$projectId',
      data: {
        if (title != null) 'title': title,
        'config_json': configJson,
        'config_version': configVersion,
      },
    );

    return Project.fromJson(response.data!);
  }

  /// 删除项目
  Future<void> deleteProject(String projectId) async {
    await _apiClient.dio.delete<void>('/projects/$projectId');
  }

  /// 更新项目配置
  Future<Project> updateProjectConfig(
    String projectId,
    UpdateProjectConfigRequest request,
  ) async {
    final response = await _apiClient.dio.put<Map<String, dynamic>>(
      '/projects/$projectId/config',
      data: request.toJson(),
    );

    return Project.fromJson(response.data!);
  }

  /// 添加句子
  Future<ScriptSentence> addSentence(
    String projectId,
    String text,
    int index,
  ) async {
    final response = await _apiClient.post<Map<String, dynamic>>(
      '/projects/$projectId/sentences',
      data: {
        'text': text,
        'emotion': 'neutral',
        'position': index,
      },
    );

    return ScriptSentence.fromJson(response.data!);
  }

  /// 更新句子
  Future<ScriptSentence> updateSentence(
    String projectId,
    String sentenceId,
    Map<String, dynamic> updates,
  ) async {
    final response = await _apiClient.patch<Map<String, dynamic>>(
      '/projects/$projectId/sentences/$sentenceId',
      data: updates,
    );

    return ScriptSentence.fromJson(response.data!);
  }

  /// 删除句子
  Future<void> deleteSentence(String projectId, String sentenceId) async {
    await _apiClient.dio.delete<void>(
      '/projects/$projectId/sentences/$sentenceId',
    );
  }

  /// 重新排序句子
  Future<List<ScriptSentence>> reorderSentences(
    String projectId,
    List<String> sentenceIds,
  ) async {
    final response = await _apiClient.dio.put<Map<String, dynamic>>(
      '/projects/$projectId/sentences/reorder',
      data: {'sentence_ids': sentenceIds},
    );

    return (response.data!['sentences'] as List<dynamic>)
        .map((e) => ScriptSentence.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<int> rewriteProject(
    String projectId,
    RewriteRequest request,
  ) async {
    final response = await _apiClient.post<Map<String, dynamic>>(
      '/projects/$projectId/rewrite',
      data: request.toJson(),
    );

    return (response.data!['id'] as num).toInt();
  }

  Future<RewriteResponse> pollRewriteTask(
    int taskId, {
    Duration interval = const Duration(seconds: 1),
    Duration timeout = const Duration(minutes: 5),
  }) async {
    final started = DateTime.now();
    while (DateTime.now().difference(started) <= timeout) {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/tasks/$taskId',
      );
      final data = response.data!;
      if (data['status'] == 'completed') {
        final output = GenerationTask._decodeJsonObject(data['output_data']);
        final sentences =
            (output['rewritten_sentences'] as List<dynamic>? ?? [])
                .map((value) => value.toString())
                .toList();
        if (sentences.isEmpty) {
          throw StateError('AI 改写结果为空');
        }
        return RewriteResponse(
          original: '',
          rewritten: sentences.join(),
          alternatives: const [],
        );
      }
      if (data['status'] == 'failed' || data['status'] == 'cancelled') {
        throw StateError(data['error_message']?.toString() ?? 'AI 改写失败');
      }
      await Future<void>.delayed(interval);
    }
    throw TimeoutException('Rewrite task timed out', timeout);
  }

  /// 批量改写句子
  Future<int> generateCopywriting(
    String projectId,
    CopywritingBrief brief,
  ) async {
    final response = await _apiClient.post<Map<String, dynamic>>(
      '/projects/$projectId/copywriting',
      data: brief.toJson(),
    );
    return (response.data!['id'] as num).toInt();
  }

  Future<CopywritingResponse> pollCopywritingTask(
    int taskId, {
    Duration interval = const Duration(seconds: 1),
    Duration timeout = const Duration(minutes: 5),
  }) async {
    final started = DateTime.now();
    while (DateTime.now().difference(started) <= timeout) {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/tasks/$taskId',
      );
      final data = response.data!;
      if (data['status'] == 'completed') {
        final output = GenerationTask._decodeJsonObject(data['output_data']);
        return CopywritingResponse.fromJson(output);
      }
      if (data['status'] == 'failed' || data['status'] == 'cancelled') {
        throw StateError(data['error_message']?.toString() ?? 'AI 文案生成失败');
      }
      await Future<void>.delayed(interval);
    }
    throw TimeoutException('Copywriting task timed out', timeout);
  }

  Future<List<ScriptSentence>> rewriteSentences(
    String projectId,
    List<String> sentenceIds,
    RewriteStyle style,
  ) async {
    final response = await _apiClient.dio.post<Map<String, dynamic>>(
      '/projects/$projectId/sentences/rewrite',
      data: {
        'sentence_ids': sentenceIds,
        'style': style.name,
      },
    );

    return (response.data!['sentences'] as List<dynamic>)
        .map((e) => ScriptSentence.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  /// 生成项目视频
  Future<int> generateVideo(
    String projectId,
    ProjectGenerateRequest request,
  ) async {
    final response = await _apiClient.post<Map<String, dynamic>>(
      '/projects/$projectId/generate',
      data: request.toJson(),
    );

    return (response.data!['task_id'] as num).toInt();
  }

  /// 获取生成任务状态
  Future<GenerationTask> getGenerationTask(int taskId) async {
    final response = await _apiClient.get<Map<String, dynamic>>(
      '/tasks/$taskId',
    );

    return GenerationTask.fromJson(response.data!);
  }

  /// 轮询生成任务直到完成
  Future<GenerationTask> pollGenerationTask(
    int taskId, {
    Duration interval = const Duration(seconds: 3),
    Duration Function()? nextInterval,
    Future<void> Function(Duration)? wait,
    Duration? timeout,
    void Function(GenerationTask)? onUpdate,
  }) async {
    final startTime = DateTime.now();

    while (true) {
      GenerationTask? task;
      try {
        task = await getGenerationTask(taskId);
      } on DioException catch (error) {
        final statusCode = error.response?.statusCode ?? 0;
        final transient = statusCode >= 500 ||
            error.type == DioExceptionType.connectionError ||
            error.type == DioExceptionType.connectionTimeout ||
            error.type == DioExceptionType.sendTimeout ||
            error.type == DioExceptionType.receiveTimeout;
        if (!transient) rethrow;
      }
      if (task != null) onUpdate?.call(task);

      if (task != null &&
          (task.status == GenerationStatus.completed ||
              task.status == GenerationStatus.failed ||
              task.status == GenerationStatus.cancelled)) {
        return task;
      }

      if (timeout != null && DateTime.now().difference(startTime) > timeout) {
        throw TimeoutException('Generation task timed out', timeout);
      }

      final delay = nextInterval?.call() ?? interval;
      await (wait?.call(delay) ?? Future<void>.delayed(delay));
    }
  }

  Future<void> cancelTask(int taskId) {
    return _apiClient.post<void>('/tasks/$taskId/cancel');
  }
}

/// 生成任务
class GenerationTask {
  final int id;
  final int? projectId;
  final GenerationStatus status;
  final int progress; // 0-100
  final String? videoUrl;
  final int? outputAssetId;
  final int? durationMs;
  final String? errorMessage;
  final int? queuePosition;
  final int? aheadCount;
  final int? estimatedWaitSeconds;
  final String? stage;
  final int stageProgress;
  final int retryCount;
  final int maxRetries;
  final DateTime queuedAt;
  final DateTime createdAt;
  final DateTime? startedAt;
  final DateTime? completedAt;

  const GenerationTask({
    required this.id,
    this.projectId,
    required this.status,
    required this.progress,
    this.videoUrl,
    this.outputAssetId,
    this.durationMs,
    this.errorMessage,
    this.queuePosition,
    this.aheadCount,
    this.estimatedWaitSeconds,
    this.stage,
    this.stageProgress = 0,
    this.retryCount = 0,
    this.maxRetries = 1,
    required this.queuedAt,
    required this.createdAt,
    this.startedAt,
    this.completedAt,
  });

  factory GenerationTask.fromJson(Map<String, dynamic> json) {
    final inputData = _decodeJsonObject(json['input_data']);
    final outputData = _decodeJsonObject(json['output_data']);
    final createdAt = DateTime.tryParse(json['created_at']?.toString() ?? '') ??
        DateTime.fromMillisecondsSinceEpoch(0, isUtc: true);
    final status = GenerationStatus.values.firstWhere(
      (e) => e.name == json['status'],
      orElse: () => GenerationStatus.pending,
    );
    return GenerationTask(
      id: (json['id'] as num).toInt(),
      projectId: _intValue(json['project_id'] ?? inputData['project_id']),
      status: status,
      progress: _intValue(json['progress']) ?? 0,
      videoUrl: (outputData['video_url'] ??
              outputData['final_video_url'] ??
              outputData['download_url'] ??
              outputData['url']) as String? ??
          json['video_url'] as String?,
      outputAssetId: _intValue(outputData['output_asset_id']) ??
          _intValue(json['output_asset_id']),
      durationMs: _intValue(outputData['duration_ms']),
      errorMessage: json['error_message'] as String? ??
          outputData['error_message'] as String?,
      queuePosition: _intValue(json['queue_position']),
      aheadCount: _intValue(json['ahead_count']),
      estimatedWaitSeconds: _intValue(json['estimated_wait_seconds']),
      stage: json['stage']?.toString() ??
          switch (status) {
            GenerationStatus.completed => 'completed',
            GenerationStatus.failed => 'failed',
            GenerationStatus.cancelled => 'cancelled',
            _ => null,
          },
      stageProgress: _intValue(json['stage_progress']) ?? 0,
      retryCount: _intValue(json['retry_count']) ?? 0,
      maxRetries: _intValue(json['max_retries']) ?? 1,
      queuedAt:
          DateTime.tryParse(json['queued_at']?.toString() ?? '') ?? createdAt,
      createdAt: createdAt,
      startedAt: DateTime.tryParse(json['started_at']?.toString() ?? ''),
      completedAt: DateTime.tryParse(json['completed_at']?.toString() ?? ''),
    );
  }

  static Map<String, dynamic> _decodeJsonObject(Object? value) {
    if (value is Map<String, dynamic>) return value;
    if (value is String) {
      try {
        final decoded = jsonDecode(value);
        if (decoded is Map<String, dynamic>) return decoded;
      } on FormatException {
        return const {};
      }
    }
    return const {};
  }

  static int? _intValue(Object? value) => value is num ? value.toInt() : null;
}

class ProjectGenerateRequest {
  final int? sourceAudioAssetId;
  final int voiceAssetId;
  final String? voiceReferenceText;
  final int avatarAssetId;
  final String? stylePrompt;
  final String? idempotencyKey;

  const ProjectGenerateRequest({
    required this.voiceAssetId,
    this.voiceReferenceText,
    required this.avatarAssetId,
    this.sourceAudioAssetId,
    this.stylePrompt,
    this.idempotencyKey,
  });

  Map<String, dynamic> toJson() => {
        if (sourceAudioAssetId != null)
          'source_audio_asset_id': sourceAudioAssetId,
        'voice_asset_id': voiceAssetId,
        'avatar_asset_id': avatarAssetId,
        if (voiceReferenceText?.trim().isNotEmpty ?? false)
          'voice_reference_text': voiceReferenceText!.trim(),
        if (stylePrompt != null) 'style_prompt': stylePrompt,
        if (idempotencyKey != null) 'idempotency_key': idempotencyKey,
      };
}

enum GenerationStatus {
  pending, // 等待中
  processing, // 处理中
  completed, // 已完成
  failed, // 失败
  cancelled, // 已取消
}

class TimeoutException implements Exception {
  final String message;
  final Duration timeout;

  TimeoutException(this.message, this.timeout);

  @override
  String toString() => 'TimeoutException: $message (${timeout.inSeconds}s)';
}
