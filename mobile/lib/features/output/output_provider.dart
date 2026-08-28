import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/api/api_client.dart';
import 'models/output.dart';
import 'output_service.dart';

// Service provider
final outputServiceProvider = Provider<OutputService>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return OutputService(apiClient);
});

// ========== 封面状态管理 ==========

class CoverState {
  final CoverConfig? config;
  final bool isLoading;
  final String? error;
  final bool isUploading;

  const CoverState({
    this.config,
    this.isLoading = false,
    this.error,
    this.isUploading = false,
  });

  CoverState copyWith({
    CoverConfig? config,
    bool? isLoading,
    String? error,
    bool? isUploading,
  }) {
    return CoverState(
      config: config ?? this.config,
      isLoading: isLoading ?? this.isLoading,
      error: error,
      isUploading: isUploading ?? this.isUploading,
    );
  }
}

class CoverNotifier extends StateNotifier<CoverState> {
  final OutputService _service;
  final String projectId;

  CoverNotifier(this._service, this.projectId) : super(const CoverState());

  Future<void> load() async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final config = await _service.getCoverConfig(projectId);
      state = state.copyWith(config: config, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> updateConfig(CoverConfig config) async {
    try {
      final updated = await _service.updateCoverConfig(projectId, config);
      state = state.copyWith(config: updated);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> uploadCover(String filePath) async {
    state = state.copyWith(isUploading: true, error: null);
    try {
      final url = await _service.uploadCover(projectId, filePath);
      final config = CoverConfig(
        type: CoverType.custom,
        imageUrl: url,
      );
      await updateConfig(config);
      state = state.copyWith(isUploading: false);
    } catch (e) {
      state = state.copyWith(isUploading: false, error: e.toString());
    }
  }
}

final coverProvider =
    StateNotifierProvider.family<CoverNotifier, CoverState, String>(
  (ref, projectId) {
    final service = ref.watch(outputServiceProvider);
    return CoverNotifier(service, projectId);
  },
);

// ========== 下载状态管理 ==========

class DownloadListState {
  final List<DownloadTask> tasks;
  final bool isLoading;
  final String? error;

  const DownloadListState({
    this.tasks = const [],
    this.isLoading = false,
    this.error,
  });

  DownloadListState copyWith({
    List<DownloadTask>? tasks,
    bool? isLoading,
    String? error,
  }) {
    return DownloadListState(
      tasks: tasks ?? this.tasks,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

class DownloadListNotifier extends StateNotifier<DownloadListState> {
  final OutputService _service;
  final String projectId;

  DownloadListNotifier(this._service, this.projectId)
      : super(const DownloadListState());

  Future<void> load() async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final tasks = await _service.getProjectDownloads(projectId);
      state = state.copyWith(tasks: tasks, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<DownloadTask> createTask(String videoUrl) async {
    try {
      final task = await _service.createDownloadTask(projectId, videoUrl);
      state = state.copyWith(tasks: [...state.tasks, task]);
      return task;
    } catch (e) {
      state = state.copyWith(error: e.toString());
      rethrow;
    }
  }

  Future<void> startDownload(
    String taskId,
    String savePath,
    void Function(int, int) onProgress,
  ) async {
    try {
      await _service.startDownload(taskId, savePath, onProgress);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
      await load();
    }
  }

  Future<void> cancelTask(String taskId) async {
    try {
      await _service.cancelDownloadTask(taskId);
      state = state.copyWith(
        tasks: state.tasks.where((t) => t.id != taskId).toList(),
      );
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  void updateTaskProgress(String taskId, int downloaded, int total) {
    final tasks = state.tasks.map((task) {
      if (task.id == taskId) {
        return DownloadTask(
          id: task.id,
          projectId: task.projectId,
          videoUrl: task.videoUrl,
          status: DownloadStatus.downloading,
          progress: total > 0 ? ((downloaded / total) * 100).round() : 0,
          fileSize: total,
          downloaded: downloaded,
          localPath: task.localPath,
          createdAt: task.createdAt,
        );
      }
      return task;
    }).toList();
    state = state.copyWith(tasks: tasks);
  }
}

final downloadListProvider = StateNotifierProvider.family<DownloadListNotifier,
    DownloadListState, String>(
  (ref, projectId) {
    final service = ref.watch(outputServiceProvider);
    return DownloadListNotifier(service, projectId);
  },
);

// ========== 分享状态管理 ==========

class ShareState {
  final bool isLoading;
  final String? shareUrl;
  final String? error;

  const ShareState({
    this.isLoading = false,
    this.shareUrl,
    this.error,
  });

  ShareState copyWith({
    bool? isLoading,
    String? shareUrl,
    String? error,
  }) {
    return ShareState(
      isLoading: isLoading ?? this.isLoading,
      shareUrl: shareUrl ?? this.shareUrl,
      error: error,
    );
  }
}

class ShareNotifier extends StateNotifier<ShareState> {
  final OutputService _service;
  final String projectId;

  ShareNotifier(this._service, this.projectId) : super(const ShareState());

  Future<void> createLink(ShareConfig config) async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final url = await _service.createShareLink(projectId, config);
      state = state.copyWith(shareUrl: url, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> shareToPlatform(
    SharePlatform platform,
    ShareConfig config,
  ) async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      await _service.shareToPlatform(projectId, platform, config);
      state = state.copyWith(isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  void clear() {
    state = const ShareState();
  }
}

final shareProvider =
    StateNotifierProvider.family<ShareNotifier, ShareState, String>(
  (ref, projectId) {
    final service = ref.watch(outputServiceProvider);
    return ShareNotifier(service, projectId);
  },
);

// ========== 导出状态管理 ==========

class ExportState {
  final bool isExporting;
  final String? taskId;
  final int progress;
  final String? exportUrl;
  final String? error;

  const ExportState({
    this.isExporting = false,
    this.taskId,
    this.progress = 0,
    this.exportUrl,
    this.error,
  });

  ExportState copyWith({
    bool? isExporting,
    String? taskId,
    int? progress,
    String? exportUrl,
    String? error,
  }) {
    return ExportState(
      isExporting: isExporting ?? this.isExporting,
      taskId: taskId ?? this.taskId,
      progress: progress ?? this.progress,
      exportUrl: exportUrl ?? this.exportUrl,
      error: error,
    );
  }
}

class ExportNotifier extends StateNotifier<ExportState> {
  final OutputService _service;
  final String projectId;

  ExportNotifier(this._service, this.projectId) : super(const ExportState());

  Future<void> exportVideo(ExportConfig config) async {
    state = state.copyWith(isExporting: true, error: null);
    try {
      final taskId = await _service.exportVideo(projectId, config);
      state = state.copyWith(taskId: taskId);
      _pollExportTask(taskId);
    } catch (e) {
      state = state.copyWith(isExporting: false, error: e.toString());
    }
  }

  Future<void> _pollExportTask(String taskId) async {
    try {
      while (state.isExporting) {
        final task = await _service.getExportTask(taskId);
        final status = task['status'] as String;
        final progress = task['progress'] as int;

        state = state.copyWith(progress: progress);

        if (status == 'completed') {
          state = state.copyWith(
            isExporting: false,
            exportUrl: task['export_url'] as String?,
          );
          break;
        } else if (status == 'failed') {
          state = state.copyWith(
            isExporting: false,
            error: task['error_message'] as String?,
          );
          break;
        }

        await Future<void>.delayed(const Duration(seconds: 3));
      }
    } catch (e) {
      state = state.copyWith(isExporting: false, error: e.toString());
    }
  }

  void clear() {
    state = const ExportState();
  }
}

final exportProvider =
    StateNotifierProvider.family<ExportNotifier, ExportState, String>(
  (ref, projectId) {
    final service = ref.watch(outputServiceProvider);
    return ExportNotifier(service, projectId);
  },
);
