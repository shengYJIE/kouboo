import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';

final importServiceProvider = Provider<ImportService>((ref) {
  return ImportService(ref.watch(apiClientProvider));
});

class DouyinImportResult {
  const DouyinImportResult({
    required this.projectId,
    required this.videoAssetId,
    required this.sourceAudioAssetId,
    required this.transcriptionTaskId,
    required this.title,
  });

  final int projectId;
  final int? videoAssetId;
  final int? sourceAudioAssetId;
  final int transcriptionTaskId;
  final String title;

  factory DouyinImportResult.fromJson(Map<String, dynamic> json) {
    return DouyinImportResult(
      projectId: (json['project_id'] as num).toInt(),
      videoAssetId: (json['video_asset_id'] as num?)?.toInt(),
      sourceAudioAssetId: (json['source_audio_asset_id'] as num?)?.toInt(),
      transcriptionTaskId: (json['transcription_task_id'] as num).toInt(),
      title: (json['title'] ?? '抖音口播项目').toString(),
    );
  }
}

class UploadedImportResult {
  const UploadedImportResult({
    required this.projectId,
    required this.videoAssetId,
    required this.sourceAudioAssetId,
    required this.transcriptionTaskId,
  });

  final int projectId;
  final int? videoAssetId;
  final int sourceAudioAssetId;
  final int transcriptionTaskId;

  factory UploadedImportResult.fromJson(Map<String, dynamic> json) {
    return UploadedImportResult(
      projectId: (json['project_id'] as num).toInt(),
      videoAssetId: (json['video_asset_id'] as num?)?.toInt(),
      sourceAudioAssetId: (json['source_audio_asset_id'] as num).toInt(),
      transcriptionTaskId: (json['transcription_task_id'] as num).toInt(),
    );
  }
}

class ImportServiceException implements Exception {
  const ImportServiceException(this.message);
  final String message;

  @override
  String toString() => message;
}

class ImportService {
  ImportService(this._apiClient);

  final ApiClient _apiClient;

  Future<DouyinImportResult> importDouyin(String shareText) async {
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/imports/douyin',
        data: {'share_text': shareText, 'transcript_only': true},
        options: Options(receiveTimeout: const Duration(minutes: 3)),
      );
      return DouyinImportResult.fromJson(response.data!);
    } on DioException catch (error) {
      throw ImportServiceException(_message(error));
    }
  }

  Future<UploadedImportResult> prepareUploadedAsset(int assetId) async {
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/imports/assets/$assetId/prepare',
      );
      return UploadedImportResult.fromJson(response.data!);
    } on DioException catch (error) {
      throw ImportServiceException(_message(error));
    }
  }

  Future<String> waitForTranscription(
    int taskId, {
    Duration interval = const Duration(seconds: 1),
    Duration timeout = const Duration(minutes: 10),
    void Function(String stage)? onStage,
    Future<void> Function(Duration delay)? delay,
  }) async {
    final started = DateTime.now();
    var pollDelay = interval;
    while (DateTime.now().difference(started) <= timeout) {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/tasks/$taskId',
      );
      final data = response.data!;
      switch (data['status']) {
        case 'completed':
          final output = _jsonObject(data['output_data']);
          final text = output['text']?.toString().trim() ?? '';
          if (text.isEmpty) {
            throw const ImportServiceException('转写结果为空，请改用本地上传');
          }
          return text;
        case 'failed':
        case 'cancelled':
          throw ImportServiceException(
            data['error_message']?.toString() ?? '文案提取失败，请重试',
          );
        case 'pending':
          onStage?.call('等待算力');
        case 'processing':
          final progress = (data['progress'] as num?)?.toInt() ?? 0;
          onStage?.call(progress < 30 ? '下载视频' : '识别文案');
      }
      await (delay ?? Future<void>.delayed)(pollDelay);
      pollDelay = Duration(
        milliseconds: (pollDelay.inMilliseconds * 2).clamp(0, 2000),
      );
    }
    throw const ImportServiceException('文案提取超时，可稍后在项目中重试');
  }

  static Map<String, dynamic> _jsonObject(Object? value) {
    if (value is Map<String, dynamic>) return value;
    if (value is String) {
      final decoded = jsonDecode(value);
      if (decoded is Map<String, dynamic>) return decoded;
    }
    return const {};
  }

  static String _message(DioException error) {
    final data = error.response?.data;
    if (data is Map<String, dynamic>) {
      final detail = data['detail'];
      if (detail is Map<String, dynamic>) {
        return detail['message']?.toString() ?? '抖音导入失败';
      }
      if (detail is String) return detail;
    }
    return error.type == DioExceptionType.connectionError
        ? '无法连接服务器，请检查网络'
        : '抖音导入失败，请重试或上传本地视频';
  }
}
