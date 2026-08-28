import 'dart:io';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:kouboo/core/upload/multipart_uploader.dart';
import 'package:kouboo/features/assets/models/asset.dart';
import 'package:kouboo/features/assets/asset_service.dart';

/// 资源列表状态
class AssetListState {
  final List<Asset> assets;
  final bool isLoading;
  final bool hasMore;
  final String? errorMessage;

  AssetListState({
    this.assets = const [],
    this.isLoading = false,
    this.hasMore = true,
    this.errorMessage,
  });

  AssetListState copyWith({
    List<Asset>? assets,
    bool? isLoading,
    bool? hasMore,
    String? errorMessage,
  }) {
    return AssetListState(
      assets: assets ?? this.assets,
      isLoading: isLoading ?? this.isLoading,
      hasMore: hasMore ?? this.hasMore,
      errorMessage: errorMessage,
    );
  }
}

/// 资源列表 Notifier
class AssetListNotifier extends StateNotifier<AssetListState> {
  final AssetService _assetService;
  final AssetType? filterType;

  int _currentPage = 1;
  static const int _pageSize = 20;

  AssetListNotifier({
    required AssetService assetService,
    this.filterType,
  })  : _assetService = assetService,
        super(AssetListState());

  /// 加载资源列表
  Future<void> loadAssets({bool refresh = false}) async {
    if (state.isLoading) return;

    if (refresh) {
      _currentPage = 1;
      state = AssetListState(isLoading: true);
    } else {
      if (!state.hasMore) return;
      state = state.copyWith(isLoading: true, errorMessage: null);
    }

    try {
      final response = await _assetService.getAssets(
        type: filterType,
        page: _currentPage,
        pageSize: _pageSize,
      );

      final newAssets =
          refresh ? response.assets : [...state.assets, ...response.assets];

      state = AssetListState(
        assets: newAssets,
        isLoading: false,
        hasMore: response.hasMore,
      );

      _currentPage++;
    } on AssetServiceException catch (e) {
      state = state.copyWith(
        isLoading: false,
        errorMessage: e.message,
      );
    }
  }

  /// 更新单个资源
  void updateAsset(Asset asset) {
    final index = state.assets.indexWhere((a) => a.id == asset.id);
    if (index != -1) {
      final newAssets = [...state.assets];
      newAssets[index] = asset;
      state = state.copyWith(assets: newAssets);
    } else {
      // 新资源添加到列表开头
      state = state.copyWith(assets: [asset, ...state.assets]);
    }
  }

  /// 删除资源
  void removeAsset(String assetId) {
    final newAssets = state.assets.where((a) => a.id != assetId).toList();
    state = state.copyWith(assets: newAssets);
  }

  /// 清除错误
  void clearError() {
    state = state.copyWith(errorMessage: null);
  }
}

/// 上传任务状态
class UploadTaskState {
  final String uploadId;
  final String fileName;
  final AssetType type;
  final UploadProgress progress;
  final File file;

  UploadTaskState({
    required this.uploadId,
    required this.fileName,
    required this.type,
    required this.progress,
    required this.file,
  });

  bool get canPause => progress.isUploading;
  bool get canResume => progress.isPaused;
  bool get canCancel => !progress.isComplete;

  UploadTaskState copyWith({
    UploadProgress? progress,
  }) {
    return UploadTaskState(
      uploadId: uploadId,
      fileName: fileName,
      type: type,
      progress: progress ?? this.progress,
      file: file,
    );
  }
}

/// 上传管理器 Notifier
class UploadManagerNotifier extends StateNotifier<List<UploadTaskState>> {
  final AssetService _assetService;

  UploadManagerNotifier({
    required AssetService assetService,
  })  : _assetService = assetService,
        super([]);

  /// 开始上传
  Future<String> startUpload({
    required File file,
    required AssetType type,
    AssetRole? role,
    Map<String, dynamic>? metadata,
  }) async {
    final fileName = file.path.split(Platform.pathSeparator).last;

    // 临时 uploadId，上传开始后会更新
    final tempUploadId = 'temp_${DateTime.now().millisecondsSinceEpoch}';

    final tempTask = UploadTaskState(
      uploadId: tempUploadId,
      fileName: fileName,
      type: type,
      file: file,
      progress: UploadProgress(
        uploadId: tempUploadId,
        totalBytes: await file.length(),
        uploadedBytes: 0,
        status: UploadStatus.idle,
      ),
    );

    state = [...state, tempTask];

    try {
      String? realUploadId;
      final uploadId = await _assetService.uploadAsset(
        file: file,
        type: type,
        role: role,
        metadata: metadata,
        onProgress: (progress) {
          _updateProgress(tempUploadId, progress, realUploadId);
          // 保存真实的 uploadId
          if (progress.uploadId != tempUploadId) {
            realUploadId = progress.uploadId;
          }
        },
      );

      return uploadId;
    } catch (e) {
      _removeTask(tempUploadId);
      rethrow;
    }
  }

  /// 暂停上传
  void pauseUpload(String uploadId) {
    _assetService.pauseUpload(uploadId);

    final taskIndex = state.indexWhere((t) => t.uploadId == uploadId);
    if (taskIndex != -1) {
      final task = state[taskIndex];
      final newProgress = task.progress.copyWith(status: UploadStatus.paused);
      _updateTaskAtIndex(taskIndex, task.copyWith(progress: newProgress));
    }
  }

  /// 恢复上传
  Future<void> resumeUpload(String uploadId) async {
    final taskIndex = state.indexWhere((t) => t.uploadId == uploadId);
    if (taskIndex == -1) return;

    final task = state[taskIndex];

    await _assetService.resumeUpload(
      uploadId: uploadId,
      file: task.file,
      onProgress: (progress) {
        _updateProgress(uploadId, progress, uploadId);
      },
    );
  }

  /// 取消上传
  Future<void> cancelUpload(String uploadId) async {
    await _assetService.cancelUpload(uploadId);
    _removeTask(uploadId);
  }

  /// 更新进度
  void _updateProgress(
    String currentId,
    UploadProgress progress,
    String? realUploadId,
  ) {
    final taskIndex = state.indexWhere((t) => t.uploadId == currentId);
    if (taskIndex == -1) return;

    final task = state[taskIndex];

    // 如果有真实的 uploadId，更新任务
    if (realUploadId != null && realUploadId != currentId) {
      final updatedTask = UploadTaskState(
        uploadId: realUploadId,
        fileName: task.fileName,
        type: task.type,
        file: task.file,
        progress: UploadProgress(
          uploadId: realUploadId,
          totalBytes: progress.totalBytes,
          uploadedBytes: progress.uploadedBytes,
          status: progress.status,
          errorMessage: progress.errorMessage,
        ),
      );
      _updateTaskAtIndex(taskIndex, updatedTask);
    } else {
      _updateTaskAtIndex(taskIndex, task.copyWith(progress: progress));
    }

    // 如果上传完成，3秒后自动移除
    if (progress.isComplete) {
      Future.delayed(const Duration(seconds: 3), () {
        _removeTask(realUploadId ?? currentId);
      });
    }
  }

  /// 更新任务
  void _updateTaskAtIndex(int index, UploadTaskState task) {
    final newState = [...state];
    newState[index] = task;
    state = newState;
  }

  /// 移除任务
  void _removeTask(String uploadId) {
    state = state.where((t) => t.uploadId != uploadId).toList();
  }

  /// 清除所有已完成的任务
  void clearCompleted() {
    state = state.where((t) => !t.progress.isComplete).toList();
  }
}

/// Provider 定义
/// 注意：这些 provider 需要在实际使用时传入依赖
/// 这里仅作为示例结构

// 全部资源列表
final allAssetsProvider =
    StateNotifierProvider<AssetListNotifier, AssetListState>((ref) {
  return AssetListNotifier(assetService: ref.watch(assetServiceProvider));
});

// 声音资源列表
final voiceAssetsProvider =
    StateNotifierProvider<AssetListNotifier, AssetListState>((ref) {
  return AssetListNotifier(
    assetService: ref.watch(assetServiceProvider),
    filterType: AssetType.voice,
  );
});

// 数字人资源列表
final avatarAssetsProvider =
    StateNotifierProvider<AssetListNotifier, AssetListState>((ref) {
  return AssetListNotifier(
    assetService: ref.watch(assetServiceProvider),
    filterType: AssetType.avatar,
  );
});

// 素材资源列表
final materialAssetsProvider =
    StateNotifierProvider<AssetListNotifier, AssetListState>((ref) {
  return AssetListNotifier(
    assetService: ref.watch(assetServiceProvider),
    filterType: AssetType.material,
  );
});

// 上传管理器
final uploadManagerProvider =
    StateNotifierProvider<UploadManagerNotifier, List<UploadTaskState>>((ref) {
  return UploadManagerNotifier(assetService: ref.watch(assetServiceProvider));
});
