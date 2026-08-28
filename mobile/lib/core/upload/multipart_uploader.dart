import 'dart:io';
import 'package:dio/dio.dart';

/// 分片上传配置
class MultipartUploadConfig {
  /// 每个分片的大小（字节），默认 5MB
  final int chunkSize;

  /// 最大并发上传数
  final int maxConcurrent;

  /// 单次上传超时（毫秒）
  final int uploadTimeout;

  const MultipartUploadConfig({
    this.chunkSize = 5 * 1024 * 1024, // 5MB
    this.maxConcurrent = 3,
    this.uploadTimeout = 60000, // 60s
  });
}

/// 上传状态
enum UploadStatus {
  idle,
  uploading,
  paused,
  completed,
  failed,
}

/// 上传进度信息
class UploadProgress {
  final String uploadId;
  final int totalBytes;
  final int uploadedBytes;
  final UploadStatus status;
  final String? errorMessage;
  final DateTime lastUpdated;

  UploadProgress({
    required this.uploadId,
    required this.totalBytes,
    required this.uploadedBytes,
    required this.status,
    this.errorMessage,
    DateTime? lastUpdated,
  }) : lastUpdated = lastUpdated ?? DateTime.now();

  double get progress => totalBytes > 0 ? uploadedBytes / totalBytes : 0.0;

  bool get isComplete => status == UploadStatus.completed;
  bool get isFailed => status == UploadStatus.failed;
  bool get isPaused => status == UploadStatus.paused;
  bool get isUploading => status == UploadStatus.uploading;

  UploadProgress copyWith({
    int? uploadedBytes,
    UploadStatus? status,
    String? errorMessage,
  }) {
    return UploadProgress(
      uploadId: uploadId,
      totalBytes: totalBytes,
      uploadedBytes: uploadedBytes ?? this.uploadedBytes,
      status: status ?? this.status,
      errorMessage: errorMessage ?? this.errorMessage,
      lastUpdated: DateTime.now(),
    );
  }
}

/// 分片上传异常
class MultipartUploadException implements Exception {
  final String message;
  final String code;
  final dynamic originalError;

  MultipartUploadException(
    this.message, {
    this.code = 'UPLOAD_ERROR',
    this.originalError,
  });

  @override
  String toString() => 'MultipartUploadException: $message (code: $code)';
}

/// 分片上传器
class MultipartUploader {
  final Dio _dio;
  final MultipartUploadConfig config;

  // 活动上传任务
  final Map<String, CancelToken> _activeCancels = {};
  final Map<String, UploadProgress> _progressMap = {};

  MultipartUploader({
    required Dio dio,
    this.config = const MultipartUploadConfig(),
  }) : _dio = dio;

  /// 开始分片上传
  Future<String> uploadFile({
    required File file,
    required String assetType, // 'voice', 'avatar', 'material'
    required void Function(UploadProgress) onProgress,
    Map<String, dynamic>? metadata,
  }) async {
    final fileSize = await file.length();
    final fileName = file.path.split(Platform.pathSeparator).last;

    // 1. 初始化上传，获取 uploadId
    final uploadId = await _initializeUpload(
      fileName: fileName,
      fileSize: fileSize,
      assetType: assetType,
      metadata: metadata,
    );

    // 初始化进度
    _progressMap[uploadId] = UploadProgress(
      uploadId: uploadId,
      totalBytes: fileSize,
      uploadedBytes: 0,
      status: UploadStatus.uploading,
    );

    try {
      // 2. 分片上传
      await _uploadChunks(
        uploadId: uploadId,
        file: file,
        fileSize: fileSize,
        onProgress: (progress) {
          _progressMap[uploadId] = progress;
          onProgress(progress);
        },
      );

      // 3. 完成上传
      await _completeUpload(uploadId);

      // 更新状态为完成
      final finalProgress = _progressMap[uploadId]!.copyWith(
        status: UploadStatus.completed,
      );
      _progressMap[uploadId] = finalProgress;
      onProgress(finalProgress);

      return uploadId;
    } catch (e) {
      // 更新状态为失败
      final errorProgress = _progressMap[uploadId]!.copyWith(
        status: UploadStatus.failed,
        errorMessage: e.toString(),
      );
      _progressMap[uploadId] = errorProgress;
      onProgress(errorProgress);

      rethrow;
    } finally {
      _activeCancels.remove(uploadId);
    }
  }

  /// 暂停上传
  void pauseUpload(String uploadId) {
    final cancelToken = _activeCancels[uploadId];
    if (cancelToken != null && !cancelToken.isCancelled) {
      cancelToken.cancel('User paused upload');
    }

    final currentProgress = _progressMap[uploadId];
    if (currentProgress != null) {
      _progressMap[uploadId] = currentProgress.copyWith(
        status: UploadStatus.paused,
      );
    }
  }

  /// 恢复上传
  Future<void> resumeUpload({
    required String uploadId,
    required File file,
    required void Function(UploadProgress) onProgress,
  }) async {
    final currentProgress = _progressMap[uploadId];
    if (currentProgress == null) {
      throw MultipartUploadException(
        'Upload not found',
        code: 'UPLOAD_NOT_FOUND',
      );
    }

    if (!currentProgress.isPaused) {
      throw MultipartUploadException(
        'Upload is not paused',
        code: 'INVALID_STATE',
      );
    }

    // 更新状态为上传中
    _progressMap[uploadId] = currentProgress.copyWith(
      status: UploadStatus.uploading,
    );

    try {
      await _uploadChunks(
        uploadId: uploadId,
        file: file,
        fileSize: currentProgress.totalBytes,
        startByte: currentProgress.uploadedBytes,
        onProgress: (progress) {
          _progressMap[uploadId] = progress;
          onProgress(progress);
        },
      );

      await _completeUpload(uploadId);

      final finalProgress = _progressMap[uploadId]!.copyWith(
        status: UploadStatus.completed,
      );
      _progressMap[uploadId] = finalProgress;
      onProgress(finalProgress);
    } catch (e) {
      final errorProgress = _progressMap[uploadId]!.copyWith(
        status: UploadStatus.failed,
        errorMessage: e.toString(),
      );
      _progressMap[uploadId] = errorProgress;
      onProgress(errorProgress);

      rethrow;
    } finally {
      _activeCancels.remove(uploadId);
    }
  }

  /// 取消上传
  Future<void> cancelUpload(String uploadId) async {
    pauseUpload(uploadId);

    try {
      await _dio.delete<void>('/api/assets/upload/$uploadId');
    } catch (e) {
      // 忽略取消请求的错误
    }

    _progressMap.remove(uploadId);
  }

  /// 获取上传进度
  UploadProgress? getProgress(String uploadId) {
    return _progressMap[uploadId];
  }

  /// 初始化上传
  Future<String> _initializeUpload({
    required String fileName,
    required int fileSize,
    required String assetType,
    Map<String, dynamic>? metadata,
  }) async {
    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '/api/assets/upload/init',
        data: {
          'fileName': fileName,
          'fileSize': fileSize,
          'assetType': assetType,
          'chunkSize': config.chunkSize,
          if (metadata != null) 'metadata': metadata,
        },
      );

      return response.data!['uploadId'] as String;
    } on DioException catch (e) {
      throw MultipartUploadException(
        '初始化上传失败: ${e.message}',
        code: 'INIT_FAILED',
        originalError: e,
      );
    }
  }

  /// 分片上传
  Future<void> _uploadChunks({
    required String uploadId,
    required File file,
    required int fileSize,
    int startByte = 0,
    required void Function(UploadProgress) onProgress,
  }) async {
    final cancelToken = CancelToken();
    _activeCancels[uploadId] = cancelToken;

    final totalChunks = (fileSize / config.chunkSize).ceil();
    final startChunk = (startByte / config.chunkSize).floor();

    for (int chunkIndex = startChunk; chunkIndex < totalChunks; chunkIndex++) {
      if (cancelToken.isCancelled) {
        break;
      }

      final start = chunkIndex * config.chunkSize;
      final end = (start + config.chunkSize < fileSize)
          ? start + config.chunkSize
          : fileSize;

      await _uploadChunk(
        uploadId: uploadId,
        file: file,
        chunkIndex: chunkIndex,
        start: start,
        end: end,
        cancelToken: cancelToken,
      );

      // 更新进度
      final progress = _progressMap[uploadId]!.copyWith(
        uploadedBytes: end,
      );
      onProgress(progress);
    }
  }

  /// 上传单个分片
  Future<void> _uploadChunk({
    required String uploadId,
    required File file,
    required int chunkIndex,
    required int start,
    required int end,
    required CancelToken cancelToken,
  }) async {
    final chunkData = await file.openRead(start, end).toList();
    final bytes = chunkData.expand((chunk) => chunk).toList();

    try {
      await _dio.post<void>(
        '/api/assets/upload/$uploadId/chunk',
        data: FormData.fromMap({
          'chunkIndex': chunkIndex,
          'chunk': MultipartFile.fromBytes(bytes),
        }),
        cancelToken: cancelToken,
        options: Options(
          sendTimeout: Duration(milliseconds: config.uploadTimeout),
        ),
      );
    } on DioException catch (e) {
      if (e.type == DioExceptionType.cancel) {
        // 用户取消，不抛出异常
        return;
      }

      throw MultipartUploadException(
        '分片 $chunkIndex 上传失败: ${e.message}',
        code: 'CHUNK_UPLOAD_FAILED',
        originalError: e,
      );
    }
  }

  /// 完成上传
  Future<void> _completeUpload(String uploadId) async {
    try {
      await _dio.post<void>('/api/assets/upload/$uploadId/complete');
    } on DioException catch (e) {
      throw MultipartUploadException(
        '完成上传失败: ${e.message}',
        code: 'COMPLETE_FAILED',
        originalError: e,
      );
    }
  }
}
