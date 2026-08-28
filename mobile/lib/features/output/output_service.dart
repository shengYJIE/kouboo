import 'package:dio/dio.dart';
import '../../core/api/api_client.dart';
import 'models/output.dart';

/// 输出服务
class OutputService {
  final ApiClient _apiClient;

  OutputService(this._apiClient);

  // ========== 封面相关 ==========

  /// 获取项目封面配置
  Future<CoverConfig> getCoverConfig(String projectId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/projects/$projectId/cover',
      );
      return CoverConfig.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新封面配置
  Future<CoverConfig> updateCoverConfig(
    String projectId,
    CoverConfig config,
  ) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/cover',
        data: config.toJson(),
      );
      return CoverConfig.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 上传自定义封面
  Future<String> uploadCover(String projectId, String filePath) async {
    try {
      final formData = FormData.fromMap({
        'file': await MultipartFile.fromFile(filePath),
      });

      final response = await _apiClient.dio.post<Map<String, dynamic>>(
        '/projects/$projectId/cover/upload',
        data: formData,
      );

      return response.data!['url'] as String;
    } catch (e) {
      rethrow;
    }
  }

  // ========== 下载相关 ==========

  /// 创建下载任务
  Future<DownloadTask> createDownloadTask(
    String projectId,
    String videoUrl,
  ) async {
    try {
      final response = await _apiClient.dio.post<Map<String, dynamic>>(
        '/downloads',
        data: {
          'project_id': projectId,
          'video_url': videoUrl,
        },
      );
      return DownloadTask.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 开始下载
  Future<void> startDownload(
    String taskId,
    String savePath,
    void Function(int, int) onProgress,
  ) async {
    try {
      final task = await getDownloadTask(taskId);

      await _apiClient.dio.download(
        task.videoUrl,
        savePath,
        onReceiveProgress: onProgress,
      );

      // 更新任务状态为已完成
      await updateDownloadTask(taskId, {
        'status': DownloadStatus.completed.name,
        'local_path': savePath,
        'progress': 100,
      });
    } catch (e) {
      // 更新任务状态为失败
      await updateDownloadTask(taskId, {
        'status': DownloadStatus.failed.name,
        'error_message': e.toString(),
      });
      rethrow;
    }
  }

  /// 获取下载任务
  Future<DownloadTask> getDownloadTask(String taskId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/downloads/$taskId',
      );
      return DownloadTask.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新下载任务
  Future<DownloadTask> updateDownloadTask(
    String taskId,
    Map<String, dynamic> updates,
  ) async {
    try {
      final response = await _apiClient.dio.patch<Map<String, dynamic>>(
        '/downloads/$taskId',
        data: updates,
      );
      return DownloadTask.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 取消下载任务
  Future<void> cancelDownloadTask(String taskId) async {
    try {
      await _apiClient.dio.delete<void>('/downloads/$taskId');
    } catch (e) {
      rethrow;
    }
  }

  /// 获取项目的所有下载任务
  Future<List<DownloadTask>> getProjectDownloads(String projectId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/projects/$projectId/downloads',
      );
      return (response.data!['tasks'] as List<dynamic>)
          .map((e) => DownloadTask.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      rethrow;
    }
  }

  // ========== 分享相关 ==========

  /// 创建分享链接
  Future<String> createShareLink(
    String projectId,
    ShareConfig config,
  ) async {
    try {
      final response = await _apiClient.dio.post<Map<String, dynamic>>(
        '/projects/$projectId/share',
        data: config.toJson(),
      );
      return response.data!['share_url'] as String;
    } catch (e) {
      rethrow;
    }
  }

  /// 分享到平台
  Future<void> shareToPlatform(
    String projectId,
    SharePlatform platform,
    ShareConfig config,
  ) async {
    try {
      await _apiClient.dio.post<void>(
        '/projects/$projectId/share/${platform.name}',
        data: config.toJson(),
      );
    } catch (e) {
      rethrow;
    }
  }

  // ========== 导出相关 ==========

  /// 导出视频
  Future<String> exportVideo(
    String projectId,
    ExportConfig config,
  ) async {
    try {
      final response = await _apiClient.dio.post<Map<String, dynamic>>(
        '/projects/$projectId/export',
        data: config.toJson(),
      );
      return response.data!['task_id'] as String;
    } catch (e) {
      rethrow;
    }
  }

  /// 获取导出任务状态
  Future<Map<String, dynamic>> getExportTask(String taskId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/export-tasks/$taskId',
      );
      return response.data!;
    } catch (e) {
      rethrow;
    }
  }
}
