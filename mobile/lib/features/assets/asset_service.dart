import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:path/path.dart' as path;
import 'package:path_provider/path_provider.dart';

import '../../core/api/api_client.dart';
import '../../core/upload/multipart_uploader.dart';
import 'models/asset.dart';

final assetServiceProvider = Provider<AssetService>((ref) {
  return AssetService(apiClient: ref.watch(apiClientProvider));
});

class AssetServiceException implements Exception {
  final String message;
  final String code;
  final String? uploadId;

  AssetServiceException(this.message,
      {this.code = 'ASSET_ERROR', this.uploadId});

  @override
  String toString() => 'AssetServiceException: $message (code: $code)';
}

class AssetService {
  final ApiClient _apiClient;
  final Dio _uploadDio;
  final MultipartUploader? _legacyUploader;

  AssetService({
    required ApiClient apiClient,
    Dio? uploadDio,
    MultipartUploader? uploader,
  })  : _apiClient = apiClient,
        _uploadDio = uploadDio ?? Dio(),
        _legacyUploader = uploader;

  Future<AssetsResponse> getAssets({
    AssetType? type,
    int page = 1,
    int pageSize = 20,
  }) async {
    try {
      final response = await _apiClient.get<List<dynamic>>('/assets');
      final all = AssetsResponse.fromList(response.data!);
      if (type == null) return all;
      final filtered = all.assets.where((asset) => asset.type == type).toList();
      return AssetsResponse(
        assets: filtered,
        total: filtered.length,
        page: 1,
        pageSize: filtered.length,
      );
    } on DioException catch (error) {
      throw _handleDioError(error);
    }
  }

  Future<Asset> getAsset(String assetId) async {
    try {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/assets/$assetId',
      );
      return Asset.fromJson(response.data!);
    } on DioException catch (error) {
      throw _handleDioError(error);
    }
  }

  Future<String> uploadAsset({
    required File file,
    required AssetType type,
    AssetRole? role,
    required void Function(UploadProgress) onProgress,
    Map<String, dynamic>? metadata,
    int? projectId,
    bool temporary = false,
  }) async {
    String? createdAssetId;
    try {
      final size = file.lengthSync();
      final filename = file.uri.pathSegments.last;
      final mimeType = _mimeType(filename);
      final assetRole = role ?? _backendAssetRole(type);
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/assets',
        data: {
          'filename': filename,
          'asset_type': _backendAssetType(type, mimeType),
          'asset_role': assetRole.name,
          'mime_type': mimeType,
          'size_bytes': size,
          if (projectId != null) 'project_id': projectId,
          if (temporary) 'temporary': true,
          if (metadata != null) 'metadata': metadata,
        },
      );
      final assetId = response.data!['asset_id'].toString();
      createdAssetId = assetId;
      final uploadUrl = response.data!['upload_url'] as String;
      final initial = UploadProgress(
        uploadId: assetId,
        totalBytes: size,
        uploadedBytes: 0,
        status: UploadStatus.uploading,
      );
      onProgress(initial);

      await _uploadDio.put<void>(
        uploadUrl,
        data: file.openRead(),
        options: Options(
          headers: {
            Headers.contentTypeHeader: mimeType,
            Headers.contentLengthHeader: size,
          },
        ),
        onSendProgress: (sent, total) {
          onProgress(initial.copyWith(
            uploadedBytes: sent,
            status:
                sent >= size ? UploadStatus.completed : UploadStatus.uploading,
          ));
        },
      );
      onProgress(initial.copyWith(
        uploadedBytes: size,
        status: UploadStatus.completed,
      ));
      return assetId;
    } on DioException catch (error) {
      throw _handleDioError(error, uploadId: createdAssetId);
    } on FileSystemException catch (error) {
      throw AssetServiceException(
        error.message,
        code: 'FILE_ERROR',
        uploadId: createdAssetId,
      );
    }
  }

  void pauseUpload(String uploadId) {
    _legacyUploader?.pauseUpload(uploadId);
  }

  Future<void> resumeUpload({
    required String uploadId,
    required File file,
    required void Function(UploadProgress) onProgress,
  }) async {
    if (_legacyUploader == null) {
      throw AssetServiceException(
        '当前后端上传协议不支持断点续传',
        code: 'RESUME_UNSUPPORTED',
      );
    }
    await _legacyUploader!.resumeUpload(
      uploadId: uploadId,
      file: file,
      onProgress: onProgress,
    );
  }

  Future<void> cancelUpload(String uploadId) async {
    if (_legacyUploader == null) return;
    await _legacyUploader!.cancelUpload(uploadId);
  }

  UploadProgress? getUploadProgress(String uploadId) {
    return _legacyUploader?.getProgress(uploadId);
  }

  Future<void> deleteAsset(String assetId) async {
    try {
      await _apiClient.delete<void>('/assets/$assetId');
    } on DioException catch (error) {
      throw _handleDioError(error);
    }
  }

  /// 触发资源质检准备；avatar 不传参考文案，voice 只传 trim 后的非空文案。
  /// 上传完成不代表 ready，调用方必须在 prepare 之后轮询状态。
  Future<Asset> prepareAsset(
    String assetId, {
    String? voiceReferenceText,
  }) async {
    try {
      final trimmed = voiceReferenceText?.trim();
      await _apiClient.post<Map<String, dynamic>>(
        '/assets/$assetId/prepare',
        data: {
          if (trimmed != null && trimmed.isNotEmpty)
            'voice_reference_text': trimmed,
        },
      );
    } on DioException catch (error) {
      throw _handleDioError(error);
    }
    return getAsset(assetId);
  }

  /// 按需获取短期下载 URL（用于预览播放，不落地保存）。
  Future<String> getDownloadUrl(String assetId) async {
    try {
      final response = await _apiClient.get<Map<String, dynamic>>(
        '/assets/$assetId/download',
      );
      return response.data!['download_url'] as String;
    } on DioException catch (error) {
      throw _handleDioError(error);
    }
  }

  Future<File> downloadOutputAsset(
    String assetId, {
    Directory? destinationDirectory,
    void Function(int received, int total)? onProgress,
  }) async {
    try {
      final directory = destinationDirectory ??
          Directory(
            path.join(
              (await getApplicationDocumentsDirectory()).path,
              'outputs',
            ),
          );
      await directory.create(recursive: true);
      final file =
          File(path.join(directory.path, 'kouboo-output-$assetId.mp4'));
      await _apiClient.dio.download(
        '/assets/$assetId/content',
        file.path,
        onReceiveProgress: onProgress,
      );
      return file;
    } on DioException catch (error) {
      throw _handleDioError(error);
    } on FileSystemException catch (error) {
      throw AssetServiceException(error.message, code: 'FILE_ERROR');
    }
  }

  Future<Asset> pollAssetStatus(
    String assetId, {
    Duration interval = const Duration(seconds: 2),
    Duration timeout = const Duration(minutes: 5),
  }) async {
    final startTime = DateTime.now();
    while (true) {
      final asset = await getAsset(assetId);
      if (asset.isReady || asset.isFailed) return asset;
      if (DateTime.now().difference(startTime) > timeout) {
        throw AssetServiceException('资源处理超时', code: 'PROCESSING_TIMEOUT');
      }
      await Future<void>.delayed(interval);
    }
  }

  static String _backendAssetType(AssetType type, String mimeType) {
    return switch (type) {
      AssetType.voice => 'audio',
      AssetType.avatar => 'video',
      AssetType.material when mimeType.startsWith('video/') => 'video',
      AssetType.material when mimeType.startsWith('audio/') => 'audio',
      AssetType.material => 'image',
    };
  }

  static AssetRole _backendAssetRole(AssetType type) => switch (type) {
        AssetType.voice => AssetRole.voice,
        AssetType.avatar => AssetRole.avatar,
        AssetType.material => AssetRole.material,
      };

  static String _mimeType(String filename) {
    final extension = filename.split('.').last.toLowerCase();
    return switch (extension) {
      'wav' => 'audio/wav',
      'mp3' => 'audio/mpeg',
      'm4a' => 'audio/mp4',
      'mp4' => 'video/mp4',
      'mov' => 'video/quicktime',
      'png' => 'image/png',
      'jpg' || 'jpeg' => 'image/jpeg',
      _ => 'application/octet-stream',
    };
  }

  AssetServiceException _handleDioError(DioException error,
      {String? uploadId}) {
    final statusCode = error.response?.statusCode;
    final data = error.response?.data;
    if (data is Map<String, dynamic> && data['code'] is String) {
      return AssetServiceException(
        data['message']?.toString() ?? '资源操作失败',
        code: data['code'] as String,
        uploadId: uploadId,
      );
    }
    if (statusCode == 401) {
      return AssetServiceException('认证已失效',
          code: 'UNAUTHORIZED', uploadId: uploadId);
    }
    if (statusCode == 404) {
      return AssetServiceException('资源不存在',
          code: 'NOT_FOUND', uploadId: uploadId);
    }
    if (statusCode == 403) {
      return AssetServiceException('下载链接已过期或无权访问',
          code: 'FORBIDDEN', uploadId: uploadId);
    }
    if (error.type == DioExceptionType.connectionTimeout ||
        error.type == DioExceptionType.receiveTimeout) {
      return AssetServiceException('请求超时', code: 'TIMEOUT', uploadId: uploadId);
    }
    if (error.type == DioExceptionType.connectionError) {
      return AssetServiceException('网络连接失败',
          code: 'CONNECTION_ERROR', uploadId: uploadId);
    }
    return AssetServiceException('资源操作失败',
        code: 'UNKNOWN_ERROR', uploadId: uploadId);
  }
}
