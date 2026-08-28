import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../assets/asset_service.dart';
import '../assets/models/asset.dart' as remote_asset;
import '../imports/import_service.dart';
import '../projects/models/project.dart';
import '../projects/project_service.dart';
import 'speech_segments.dart';

const Object _unset = Object();

const approvedVoiceSampleText = '大家好，我是你们的老朋友。今天想和大家分享一个让我特别惊喜的发现，'
    '如果你也觉得有用，记得告诉我。';

String generationStageLabel(int progress) => switch (progress) {
      < 30 => '语音合成',
      < 70 => '口型同步',
      < 85 => '画面合成',
      < 100 => '字幕封面',
      _ => '成品完成',
    };

String serverGenerationStageLabel(String? stage, String? errorMessage) =>
    const {
      'queued': '等待算力',
      'resources': '下载并校验资源',
      'speech': '生成并校验语音',
      'lipsync': '同步数字人口型',
      'render': '合成字幕和全屏素材',
      'finalize': '校验并上传成品',
      'retrying': '正在自动重试',
      'completed': '成品已生成',
      'cancelled': '已取消',
    }[stage] ??
    errorMessage ??
    '处理中';

String _generationErrorMessage(Object error) {
  if (error is DioException) {
    final responseData = error.response?.data;
    final data = responseData is Map && responseData['detail'] is Map
        ? responseData['detail'] as Map
        : responseData;
    if (data is Map) {
      final message = data['message']?.toString().trim() ?? '';
      final code = data['code']?.toString().trim() ?? '';
      if (code == 'USER_QUEUE_LIMIT') {
        return '当前账号已有 2 个未完成生成任务';
      }
      if (code == 'QUEUE_FULL') {
        return '生成队列已满，请稍后重试';
      }
      if (message.isNotEmpty) {
        return code.isEmpty ? message : '$message（$code）';
      }
    }
    if (error.type == DioExceptionType.connectionError) {
      return '网络连接失败，请检查网络';
    }
    if (error.type == DioExceptionType.connectionTimeout ||
        error.type == DioExceptionType.sendTimeout ||
        error.type == DioExceptionType.receiveTimeout) {
      return '请求超时，请稍后重试';
    }
  }
  return '生成失败，请稍后重试';
}

enum GenerationStatus { idle, running, failed, cancelled, completed }

enum SyncStatus { offline, syncing, synced, error }

enum PrototypeAssetKind { avatar, voice, image, video }

enum PrototypeSceneMode { fullScreen, pip }

enum ExtractSource { douyin, video, audio }

enum ComplianceStatus { unchecked, checking, passed, needsChanges }

enum PipPosition { topLeft, topRight, bottomLeft, bottomRight }

class ExtractionState {
  const ExtractionState({
    required this.source,
    required this.sourceValue,
    required this.completed,
    this.isLoading = false,
    this.stage,
    this.error,
  });

  final ExtractSource source;
  final String sourceValue;
  final bool completed;
  final bool isLoading;
  final String? stage;
  final String? error;

  ExtractionState copyWith({
    ExtractSource? source,
    String? sourceValue,
    bool? completed,
    bool? isLoading,
    Object? stage = _unset,
    Object? error = _unset,
  }) {
    return ExtractionState(
      source: source ?? this.source,
      sourceValue: sourceValue ?? this.sourceValue,
      completed: completed ?? this.completed,
      isLoading: isLoading ?? this.isLoading,
      stage: identical(stage, _unset) ? this.stage : stage as String?,
      error: identical(error, _unset) ? this.error : error as String?,
    );
  }
}

class ProductionSettings {
  const ProductionSettings({
    required this.titleTemplate,
    required this.titleEnabled,
    required this.titleDuration,
    required this.subtitleEnabled,
    required this.businessCardEnabled,
    required this.music,
    required this.videoSpeed,
  });

  final String titleTemplate;
  final bool titleEnabled;
  final String titleDuration;
  final bool subtitleEnabled;
  final bool businessCardEnabled;
  final String music;
  final double videoSpeed;

  ProductionSettings copyWith({
    String? titleTemplate,
    bool? titleEnabled,
    String? titleDuration,
    bool? subtitleEnabled,
    bool? businessCardEnabled,
    String? music,
    double? videoSpeed,
  }) {
    return ProductionSettings(
      titleTemplate: titleTemplate ?? this.titleTemplate,
      titleEnabled: titleEnabled ?? this.titleEnabled,
      titleDuration: titleDuration ?? this.titleDuration,
      subtitleEnabled: subtitleEnabled ?? this.subtitleEnabled,
      businessCardEnabled: businessCardEnabled ?? this.businessCardEnabled,
      music: music ?? this.music,
      videoSpeed: videoSpeed ?? this.videoSpeed,
    );
  }
}

class PrototypeAsset {
  const PrototypeAsset({
    required this.id,
    required this.name,
    required this.kind,
    required this.description,
    this.quality = '质检通过',
    this.status = remote_asset.AssetStatus.ready,
    this.thumbnailUrl,
    this.librarySequence,
    this.mimeType = 'application/octet-stream',
    this.durationSeconds,
    this.validationResult,
    this.voiceReferenceText,
    this.errorMessage,
  });

  final String id;
  final String name;
  final PrototypeAssetKind kind;
  final String description;
  final String quality;
  final remote_asset.AssetStatus status;
  final String? thumbnailUrl;
  final int? librarySequence;
  final String mimeType;
  final int? durationSeconds;
  final Map<String, dynamic>? validationResult;
  final String? voiceReferenceText;
  final String? errorMessage;

  bool get isReady => status == remote_asset.AssetStatus.ready;
  bool get isFailed => status == remote_asset.AssetStatus.failed;
  bool get isProcessing =>
      status == remote_asset.AssetStatus.processing ||
      status == remote_asset.AssetStatus.uploading;
}

class PrototypeScene {
  const PrototypeScene({
    required this.id,
    required this.title,
    required this.assetId,
    required this.mode,
    required this.position,
    required this.startSeconds,
    required this.endSeconds,
    this.scriptSegment = '',
    this.pipPosition = PipPosition.bottomRight,
  });

  final String id;
  final String title;
  final String? assetId;
  final PrototypeSceneMode mode;
  final String position;
  final int startSeconds;
  final int endSeconds;
  final String scriptSegment;
  final PipPosition pipPosition;

  PrototypeScene copyWith({
    String? title,
    Object? assetId = _unset,
    PrototypeSceneMode? mode,
    String? position,
    int? startSeconds,
    int? endSeconds,
    String? scriptSegment,
    PipPosition? pipPosition,
  }) {
    return PrototypeScene(
      id: id,
      title: title ?? this.title,
      assetId: identical(assetId, _unset) ? this.assetId : assetId as String?,
      mode: mode ?? this.mode,
      position: position ?? this.position,
      startSeconds: startSeconds ?? this.startSeconds,
      endSeconds: endSeconds ?? this.endSeconds,
      scriptSegment: scriptSegment ?? this.scriptSegment,
      pipPosition: pipPosition ?? this.pipPosition,
    );
  }
}

class PrototypeSubtitle {
  const PrototypeSubtitle({
    required this.enabled,
    required this.template,
    required this.fontSize,
    required this.colorValue,
    required this.position,
  });

  final bool enabled;
  final String template;
  final double fontSize;
  final int colorValue;
  final String position;

  PrototypeSubtitle copyWith({
    bool? enabled,
    String? template,
    double? fontSize,
    int? colorValue,
    String? position,
  }) {
    return PrototypeSubtitle(
      enabled: enabled ?? this.enabled,
      template: template ?? this.template,
      fontSize: fontSize ?? this.fontSize,
      colorValue: colorValue ?? this.colorValue,
      position: position ?? this.position,
    );
  }
}

class PrototypeCover {
  const PrototypeCover({
    required this.mode,
    required this.title,
    required this.assetId,
    this.enabled = false,
    this.fontFamily = 'Noto Sans SC',
    this.fontSize = 72,
    this.colorValue = 0xFFFFFFFF,
    this.xNormalized = 0.5,
    this.yNormalized = 0.18,
  });

  final String mode;
  final String title;
  final String? assetId;
  final bool enabled;
  final String fontFamily;
  final double fontSize;
  final int colorValue;
  final double xNormalized;
  final double yNormalized;

  PrototypeCover copyWith({
    String? mode,
    String? title,
    Object? assetId = _unset,
    bool? enabled,
    String? fontFamily,
    double? fontSize,
    int? colorValue,
    double? xNormalized,
    double? yNormalized,
  }) {
    return PrototypeCover(
      mode: mode ?? this.mode,
      title: title ?? this.title,
      assetId: identical(assetId, _unset) ? this.assetId : assetId as String?,
      enabled: enabled ?? this.enabled,
      fontFamily: fontFamily ?? this.fontFamily,
      fontSize: fontSize ?? this.fontSize,
      colorValue: colorValue ?? this.colorValue,
      xNormalized: xNormalized ?? this.xNormalized,
      yNormalized: yNormalized ?? this.yNormalized,
    );
  }
}

String normalizeSubtitlePosition(Object? value) {
  return switch (value?.toString()) {
    'top' || '顶部' => 'top',
    'middle' || '居中' => 'middle',
    'bottom' || '底部' => 'bottom',
    _ => 'bottom',
  };
}

class PrototypeGeneration {
  const PrototypeGeneration({
    required this.status,
    required this.progress,
    required this.stage,
    this.videoUrl,
    this.outputAssetId,
    this.durationMs,
    this.taskId,
    this.queuePosition,
    this.aheadCount,
    this.estimatedWaitSeconds,
    this.serverStage,
    this.stageProgress = 0,
    this.retryCount = 0,
    this.maxRetries = 1,
    this.queuedAt,
    this.startedAt,
    this.completedAt,
  });

  final GenerationStatus status;
  final int progress;
  final String stage;
  final String? videoUrl;
  final int? outputAssetId;
  final int? durationMs;
  final int? taskId;
  final int? queuePosition;
  final int? aheadCount;
  final int? estimatedWaitSeconds;
  final String? serverStage;
  final int stageProgress;
  final int retryCount;
  final int maxRetries;
  final DateTime? queuedAt;
  final DateTime? startedAt;
  final DateTime? completedAt;

  PrototypeGeneration copyWith({
    GenerationStatus? status,
    int? progress,
    String? stage,
    Object? videoUrl = _unset,
    Object? outputAssetId = _unset,
    Object? durationMs = _unset,
    Object? taskId = _unset,
    Object? queuePosition = _unset,
    Object? aheadCount = _unset,
    Object? estimatedWaitSeconds = _unset,
    Object? serverStage = _unset,
    int? stageProgress,
    int? retryCount,
    int? maxRetries,
    Object? queuedAt = _unset,
    Object? startedAt = _unset,
    Object? completedAt = _unset,
  }) {
    return PrototypeGeneration(
      status: status ?? this.status,
      progress: progress ?? this.progress,
      stage: stage ?? this.stage,
      videoUrl:
          identical(videoUrl, _unset) ? this.videoUrl : videoUrl as String?,
      outputAssetId: identical(outputAssetId, _unset)
          ? this.outputAssetId
          : outputAssetId as int?,
      durationMs:
          identical(durationMs, _unset) ? this.durationMs : durationMs as int?,
      taskId: identical(taskId, _unset) ? this.taskId : taskId as int?,
      queuePosition: identical(queuePosition, _unset)
          ? this.queuePosition
          : queuePosition as int?,
      aheadCount:
          identical(aheadCount, _unset) ? this.aheadCount : aheadCount as int?,
      estimatedWaitSeconds: identical(estimatedWaitSeconds, _unset)
          ? this.estimatedWaitSeconds
          : estimatedWaitSeconds as int?,
      serverStage: identical(serverStage, _unset)
          ? this.serverStage
          : serverStage as String?,
      stageProgress: stageProgress ?? this.stageProgress,
      retryCount: retryCount ?? this.retryCount,
      maxRetries: maxRetries ?? this.maxRetries,
      queuedAt:
          identical(queuedAt, _unset) ? this.queuedAt : queuedAt as DateTime?,
      startedAt: identical(startedAt, _unset)
          ? this.startedAt
          : startedAt as DateTime?,
      completedAt: identical(completedAt, _unset)
          ? this.completedAt
          : completedAt as DateTime?,
    );
  }
}

class PrototypeDraft {
  const PrototypeDraft({
    required this.title,
    required this.script,
    required this.avatarId,
    required this.voiceId,
    required this.speed,
    required this.volume,
    required this.scenes,
    this.speechSegments = const [],
    required this.subtitle,
    required this.cover,
    this.sourceVideoAssetId,
    this.sourceAudioAssetId,
    this.voiceReferenceText = '',
  });

  final String title;
  final String script;
  final String? avatarId;
  final String? voiceId;
  final double speed;
  final double volume;
  final List<PrototypeScene> scenes;
  final List<SpeechSegment> speechSegments;
  final PrototypeSubtitle subtitle;
  final PrototypeCover cover;
  final int? sourceVideoAssetId;
  final int? sourceAudioAssetId;
  final String voiceReferenceText;

  PrototypeDraft copyWith({
    String? title,
    String? script,
    Object? avatarId = _unset,
    Object? voiceId = _unset,
    double? speed,
    double? volume,
    List<PrototypeScene>? scenes,
    List<SpeechSegment>? speechSegments,
    PrototypeSubtitle? subtitle,
    PrototypeCover? cover,
    Object? sourceVideoAssetId = _unset,
    Object? sourceAudioAssetId = _unset,
    String? voiceReferenceText,
  }) {
    return PrototypeDraft(
      title: title ?? this.title,
      script: script ?? this.script,
      avatarId:
          identical(avatarId, _unset) ? this.avatarId : avatarId as String?,
      voiceId: identical(voiceId, _unset) ? this.voiceId : voiceId as String?,
      speed: speed ?? this.speed,
      volume: volume ?? this.volume,
      scenes: scenes ?? this.scenes,
      speechSegments: speechSegments ?? this.speechSegments,
      subtitle: subtitle ?? this.subtitle,
      cover: cover ?? this.cover,
      sourceVideoAssetId: identical(sourceVideoAssetId, _unset)
          ? this.sourceVideoAssetId
          : sourceVideoAssetId as int?,
      sourceAudioAssetId: identical(sourceAudioAssetId, _unset)
          ? this.sourceAudioAssetId
          : sourceAudioAssetId as int?,
      voiceReferenceText: voiceReferenceText ?? this.voiceReferenceText,
    );
  }
}

class PrototypeState {
  const PrototypeState({
    required this.draft,
    required this.assets,
    required this.rewritePreview,
    required this.generation,
    required this.selectedTab,
    this.extraction = const ExtractionState(
      source: ExtractSource.douyin,
      sourceValue: '',
      completed: false,
    ),
    this.compliance = ComplianceStatus.unchecked,
    this.production = const ProductionSettings(
      titleTemplate: '简约高亮',
      titleEnabled: true,
      titleDuration: '默认',
      subtitleEnabled: true,
      businessCardEnabled: true,
      music: '无音乐',
      videoSpeed: 1,
    ),
    this.remoteMode = false,
    this.projectId,
    this.configVersion = 1,
    this.syncStatus = SyncStatus.offline,
    this.syncError,
    this.projects = const [],
    this.libraryStatus = SyncStatus.offline,
    this.libraryError,
  });

  final PrototypeDraft draft;
  final List<PrototypeAsset> assets;
  final String? rewritePreview;
  final PrototypeGeneration generation;
  final int selectedTab;
  final ExtractionState extraction;
  final ComplianceStatus compliance;
  final ProductionSettings production;
  final bool remoteMode;
  final int? projectId;
  final int configVersion;
  final SyncStatus syncStatus;
  final String? syncError;
  final List<PrototypeProjectSummary> projects;
  final SyncStatus libraryStatus;
  final String? libraryError;

  PrototypeState copyWith({
    PrototypeDraft? draft,
    List<PrototypeAsset>? assets,
    Object? rewritePreview = _unset,
    PrototypeGeneration? generation,
    int? selectedTab,
    ExtractionState? extraction,
    ComplianceStatus? compliance,
    ProductionSettings? production,
    bool? remoteMode,
    Object? projectId = _unset,
    int? configVersion,
    SyncStatus? syncStatus,
    Object? syncError = _unset,
    List<PrototypeProjectSummary>? projects,
    SyncStatus? libraryStatus,
    Object? libraryError = _unset,
  }) {
    return PrototypeState(
      draft: draft ?? this.draft,
      assets: assets ?? this.assets,
      rewritePreview: identical(rewritePreview, _unset)
          ? this.rewritePreview
          : rewritePreview as String?,
      generation: generation ?? this.generation,
      selectedTab: selectedTab ?? this.selectedTab,
      extraction: extraction ?? this.extraction,
      compliance: compliance ?? this.compliance,
      production: production ?? this.production,
      remoteMode: remoteMode ?? this.remoteMode,
      projectId:
          identical(projectId, _unset) ? this.projectId : projectId as int?,
      configVersion: configVersion ?? this.configVersion,
      syncStatus: syncStatus ?? this.syncStatus,
      syncError:
          identical(syncError, _unset) ? this.syncError : syncError as String?,
      projects: projects ?? this.projects,
      libraryStatus: libraryStatus ?? this.libraryStatus,
      libraryError: identical(libraryError, _unset)
          ? this.libraryError
          : libraryError as String?,
    );
  }
}

class PrototypeProjectSummary {
  const PrototypeProjectSummary({
    this.id = '',
    required this.title,
    required this.status,
    required this.updatedAt,
    this.coverUrl,
    this.progress,
    this.outputAssetId,
  });

  final String id;
  final String title;
  final ProjectStatus status;
  final DateTime updatedAt;
  final String? coverUrl;
  final int? progress;
  final int? outputAssetId;
}

class RemoteLibraries {
  const RemoteLibraries({required this.projects, required this.assets});

  final List<Project> projects;
  final List<remote_asset.Asset> assets;
}

class ImportedSource {
  const ImportedSource({
    required this.project,
    required this.title,
    required this.script,
    required this.videoAssetId,
    required this.audioAssetId,
  });

  final Project project;
  final String title;
  final String script;
  final int? videoAssetId;
  final int? audioAssetId;
}

class PrototypeStore extends StateNotifier<PrototypeState> {
  PrototypeStore({
    required PrototypeState initialState,
    this.generationDuration = const Duration(seconds: 8),
    RemoteCoordinator? remoteCoordinator,
    this.remoteCoordinatorLoader,
  }) : super(initialState) {
    _remoteCoordinator = remoteCoordinator;
  }

  final Duration generationDuration;
  RemoteCoordinator? _remoteCoordinator;
  final RemoteCoordinator Function()? remoteCoordinatorLoader;

  RemoteCoordinator? get remoteCoordinator {
    if (_remoteCoordinator != null) return _remoteCoordinator;
    try {
      _remoteCoordinator = remoteCoordinatorLoader?.call();
    } catch (_) {
      // Offline prototype mode has no initialized session provider.
    }
    return _remoteCoordinator;
  }

  Timer? _generationTimer;

  void attachGenerationView() => remoteCoordinator?.attachGenerationView();

  void detachGenerationView() => remoteCoordinator?.detachGenerationView();

  void setGenerationForeground(bool foreground) =>
      remoteCoordinator?.setGenerationForeground(foreground);

  Future<void> importDouyinSource(String shareText) {
    return _importSource(
      source: ExtractSource.douyin,
      sourceValue: shareText,
      run: (coordinator) => coordinator.importDouyin(
        shareText,
        onStage: (stage) {
          state = state.copyWith(
            extraction: state.extraction.copyWith(stage: stage),
          );
        },
      ),
    );
  }

  Future<void> importLocalSource(File file, ExtractSource source) {
    if (source == ExtractSource.douyin) {
      throw ArgumentError.value(source, 'source', 'must be local media');
    }
    return _importSource(
      source: source,
      sourceValue: file.path,
      run: (coordinator) => coordinator.importUploaded(file),
    );
  }

  Future<void> _importSource({
    required ExtractSource source,
    required String sourceValue,
    required Future<ImportedSource> Function(RemoteCoordinator) run,
  }) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) {
      const message = '后端服务初始化失败，请重新登录后重试';
      state = state.copyWith(
        remoteMode: true,
        syncStatus: SyncStatus.error,
        syncError: message,
        extraction: state.extraction.copyWith(
          completed: false,
          isLoading: false,
          error: message,
        ),
      );
      return;
    }
    state = state.copyWith(
      syncStatus: SyncStatus.syncing,
      syncError: null,
      extraction: state.extraction.copyWith(
        source: source,
        sourceValue: sourceValue,
        completed: false,
        isLoading: true,
        stage: source == ExtractSource.douyin ? '解析链接' : '上传素材',
        error: null,
      ),
    );
    try {
      final imported = await run(coordinator);
      state = state.copyWith(
        remoteMode: true,
        projectId: int.tryParse(imported.project.id),
        configVersion: imported.project.configVersion,
        syncStatus: SyncStatus.synced,
        draft: _draftForImportedSource(
          imported.script,
          title: imported.title,
          sourceVideoAssetId: imported.videoAssetId,
          sourceAudioAssetId: imported.audioAssetId,
        ),
        rewritePreview: null,
        generation: const PrototypeGeneration(
          status: GenerationStatus.idle,
          progress: 0,
          stage: '等待生成',
        ),
        extraction: state.extraction.copyWith(
          completed: true,
          isLoading: false,
          stage: null,
          error: null,
        ),
      );
    } catch (error) {
      state = state.copyWith(
        remoteMode: true,
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
        extraction: state.extraction.copyWith(
          completed: false,
          isLoading: false,
          stage: null,
          error: error.toString(),
        ),
      );
    }
  }

  Future<void> loadRemoteLibraries() async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) return;
    state = state.copyWith(
      libraryStatus: SyncStatus.syncing,
      libraryError: null,
    );
    try {
      final libraries = await coordinator.loadLibraries();
      state = state.copyWith(
        remoteMode: true,
        projects: libraries.projects
            .map(
              (project) => PrototypeProjectSummary(
                id: project.id,
                title: project.name,
                status: project.status,
                updatedAt: project.updatedAt,
                coverUrl: project.coverUrl,
                progress: project.taskProgress,
                outputAssetId: project.outputAssetId,
              ),
            )
            .toList(),
        assets: libraries.assets.map(_prototypeAsset).toList(),
        libraryStatus: SyncStatus.synced,
        libraryError: null,
      );
    } catch (error) {
      state = state.copyWith(
        remoteMode: true,
        libraryStatus: SyncStatus.error,
        libraryError: error.toString(),
      );
    }
  }

  Future<bool> refreshRemoteAsset(String id) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) return false;
    try {
      final refreshed = _prototypeAsset(await coordinator.refreshAsset(id));
      final exists = state.assets.any((asset) => asset.id == id);
      state = state.copyWith(
        assets: exists
            ? [
                for (final asset in state.assets)
                  if (asset.id == id) refreshed else asset,
              ]
            : [refreshed, ...state.assets],
        libraryError: null,
      );
      return true;
    } catch (error) {
      state = state.copyWith(libraryError: error.toString());
      return false;
    }
  }

  Future<bool> openRemoteProject(String projectId) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null || state.syncStatus == SyncStatus.syncing) {
      return false;
    }
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final project = await coordinator.getProject(projectId);
      _generationTimer?.cancel();
      final config = project.rawConfig;
      final avatarId = _readyAssetId(
        config['avatar_asset_id'],
        PrototypeAssetKind.avatar,
      );
      final voiceId = _readyAssetId(
        config['voice_asset_id'],
        PrototypeAssetKind.voice,
      );
      final voice = voiceId == null
          ? null
          : state.assets.where((asset) => asset.id == voiceId).firstOrNull;
      final subtitle = config['subtitle'] is Map
          ? Map<String, dynamic>.from(config['subtitle'] as Map)
          : const <String, dynamic>{};
      final cover = config['cover'] is Map
          ? Map<String, dynamic>.from(config['cover'] as Map)
          : const <String, dynamic>{};
      final draft = PrototypeDraft(
        title: project.name,
        script: config['script']?.toString() ?? '',
        avatarId: avatarId,
        voiceId: voiceId,
        sourceVideoAssetId: _strictPositiveInt(config['source_video_asset_id']),
        sourceAudioAssetId: _strictPositiveInt(config['source_audio_asset_id']),
        voiceReferenceText: voice?.voiceReferenceText?.trim() ?? '',
        speed: _number(config['speed']) ?? 1,
        volume: _number(config['volume']) ?? 0.8,
        subtitle: PrototypeSubtitle(
          enabled: subtitle['enabled'] as bool? ?? true,
          template: subtitle['template']?.toString() ?? 'simple_white',
          fontSize: normalizeSubtitleFontSize(subtitle['font_size']),
          colorValue: _positiveInt(subtitle['color_value']) ?? 0xFFFFFFFF,
          position: normalizeSubtitlePosition(subtitle['position']),
        ),
        scenes: _restoreScenes(config['scenes']),
        speechSegments: _restoreSpeechSegments(
          config['speech_segments'],
          config['script']?.toString() ?? '',
        ),
        cover: PrototypeCover(
          mode: cover['cover_type']?.toString() ?? '自动截帧',
          title: cover['title']?.toString() ?? project.name,
          assetId: cover['asset_id']?.toString(),
          enabled: cover.isNotEmpty && (cover['enabled'] as bool? ?? true),
          fontFamily: cover['title_font_family']?.toString() ?? 'Noto Sans SC',
          fontSize: _number(cover['title_font_size']) ?? 72,
          colorValue: _argbValue(cover['title_color']) ?? 0xFFFFFFFF,
          xNormalized: _number(cover['title_x']) ?? 0.5,
          yNormalized: _number(cover['title_y']) ?? 0.18,
        ),
      );
      coordinator.useProject(project);
      state = state.copyWith(
        draft: draft,
        projectId: int.tryParse(project.id),
        configVersion: project.configVersion,
        rewritePreview: null,
        generation: project.status == ProjectStatus.completed &&
                project.outputAssetId != null
            ? PrototypeGeneration(
                status: GenerationStatus.completed,
                progress: 100,
                stage: '成品已生成',
                outputAssetId: project.outputAssetId,
              )
            : const PrototypeGeneration(
                status: GenerationStatus.idle,
                progress: 0,
                stage: '等待生成',
              ),
        production: ProductionSettings(
          titleTemplate: '简约高亮',
          titleEnabled: draft.cover.enabled,
          titleDuration: '默认',
          subtitleEnabled: draft.subtitle.enabled,
          businessCardEnabled: true,
          music: '无音乐',
          videoSpeed: 1,
        ),
        extraction: const ExtractionState(
          source: ExtractSource.douyin,
          sourceValue: '',
          completed: false,
        ),
        compliance: ComplianceStatus.unchecked,
        syncStatus: SyncStatus.synced,
        syncError: null,
      );
      return true;
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
      return false;
    }
  }

  String? _readyAssetId(Object? value, PrototypeAssetKind kind) {
    final id = _strictPositiveInt(value)?.toString();
    if (id == null) return null;
    final assets = state.assets.where(
      (asset) => asset.id == id && asset.kind == kind && asset.isReady,
    );
    if (assets.isEmpty) return null;
    if (kind == PrototypeAssetKind.voice &&
        (assets.first.voiceReferenceText?.trim().isEmpty ?? true)) {
      return null;
    }
    return id;
  }

  static int? _positiveInt(Object? value) {
    final parsed = value is num ? value.toInt() : int.tryParse('$value');
    return parsed != null && parsed > 0 ? parsed : null;
  }

  static int? _argbValue(Object? value) {
    if (value is num) {
      final parsed = value.toInt();
      return parsed >= 0 && parsed <= 0xFFFFFFFF ? parsed : null;
    }
    if (value is Map) {
      final r = _colorComponent(value['r']);
      final g = _colorComponent(value['g']);
      final b = _colorComponent(value['b']);
      final alpha = value['a'] is num
          ? ((value['a'] as num).toDouble() * 255).round()
          : 255;
      if (r == null || g == null || b == null || alpha < 0 || alpha > 255) {
        return null;
      }
      return (alpha << 24) | (r << 16) | (g << 8) | b;
    }
    return null;
  }

  static int? _colorComponent(Object? value) {
    final parsed = value is num ? value.toInt() : int.tryParse('$value');
    return parsed != null && parsed >= 0 && parsed <= 255 ? parsed : null;
  }

  static int? _strictPositiveInt(Object? value) {
    final parsed = value is int ? value : int.tryParse('$value');
    return parsed != null && parsed > 0 ? parsed : null;
  }

  static double? _number(Object? value) =>
      value is num ? value.toDouble() : double.tryParse('$value');

  static List<PrototypeScene> _restoreScenes(Object? value) {
    if (value is! List) return const [];
    return [
      for (final item in value)
        if (item is Map)
          PrototypeScene(
            id: item['id']?.toString() ?? '',
            title: item['title']?.toString() ?? '',
            assetId: _strictPositiveInt(item['asset_id'])?.toString(),
            mode: item['mode'] == 'pip'
                ? PrototypeSceneMode.pip
                : PrototypeSceneMode.fullScreen,
            position: item['position']?.toString() ?? '居中',
            startSeconds: _positiveInt(item['start_seconds']) ?? 0,
            endSeconds: _positiveInt(item['end_seconds']) ?? 0,
            pipPosition: switch (item['pip_position']) {
              'top_left' => PipPosition.topLeft,
              'top_right' => PipPosition.topRight,
              'bottom_left' => PipPosition.bottomLeft,
              _ => PipPosition.bottomRight,
            },
          ),
    ];
  }

  static List<SpeechSegment> _restoreSpeechSegments(
    Object? value,
    String script,
  ) {
    if (value is! List) return splitSpeechSegments(script);
    final restored = <SpeechSegment>[];
    for (final item in value) {
      if (item is! Map) continue;
      final text = item['text']?.toString().trim() ?? '';
      if (text.isEmpty) continue;
      restored.add(SpeechSegment(
        id: item['id']?.toString() ?? 'segment-${restored.length + 1}',
        text: text,
        order: item['order'] is num
            ? (item['order'] as num).toInt()
            : restored.length,
        overlayAssetId: _strictPositiveInt(item['overlay_asset_id']),
        insertAssetId: _strictPositiveInt(item['insert_asset_id']),
        overlayPosition: item['overlay_position']?.toString() ?? 'top_right',
        insertDurationSeconds:
            _positiveInt(item['insert_duration_seconds']) ?? 3,
      ));
    }
    return restored.isEmpty ? splitSpeechSegments(script) : restored;
  }

  static PrototypeAsset _prototypeAsset(remote_asset.Asset asset) {
    return PrototypeAsset(
      id: asset.id,
      name: asset.name,
      kind: switch (asset.role) {
        remote_asset.AssetRole.avatar => PrototypeAssetKind.avatar,
        remote_asset.AssetRole.voice => PrototypeAssetKind.voice,
        _ when asset.mimeType.startsWith('video/') => PrototypeAssetKind.video,
        _ => PrototypeAssetKind.image,
      },
      description: switch (asset.role) {
        remote_asset.AssetRole.source => '源素材',
        remote_asset.AssetRole.voice => '克隆声音',
        remote_asset.AssetRole.avatar => '数字人物',
        remote_asset.AssetRole.material => '画面素材',
        remote_asset.AssetRole.output => '生成成品',
      },
      status: asset.status,
      thumbnailUrl: asset.thumbnailUrl,
      librarySequence: asset.librarySequence,
      mimeType: asset.mimeType,
      durationSeconds: asset.duration,
      validationResult: asset.validationResult,
      voiceReferenceText: asset.voiceReferenceText,
      errorMessage: asset.errorMessage,
    );
  }

  List<String> validateBeforeGeneration() {
    final missing = <String>[];
    if (state.draft.script.trim().isEmpty) {
      missing.add('文案');
    }
    if (state.draft.avatarId == null) {
      missing.add('人物');
    } else if (state.remoteMode &&
        !_isReadyAsset(
          state.draft.avatarId!,
          PrototypeAssetKind.avatar,
        )) {
      missing.add('已就绪人物');
    }
    if (state.draft.voiceId == null) {
      missing.add('声音');
    } else if (state.remoteMode &&
        !_isReadyAsset(
          state.draft.voiceId!,
          PrototypeAssetKind.voice,
        )) {
      missing.add('已就绪声音');
    } else if (state.remoteMode &&
        state.draft.voiceReferenceText.trim().isEmpty) {
      missing.add('声音转写');
    }
    if (state.remoteMode &&
        state.draft.script.trim().isEmpty &&
        state.draft.sourceAudioAssetId == null) {
      missing.add('源音频');
    }
    return missing;
  }

  bool _isReadyAsset(String id, PrototypeAssetKind kind) {
    return state.assets.any(
      (asset) => asset.id == id && asset.kind == kind && asset.isReady,
    );
  }

  void updateScript(String value) {
    state = state.copyWith(
      draft: _draftWithScript(value),
      compliance: ComplianceStatus.unchecked,
    );
  }

  PrototypeDraft _draftWithScript(String script) => state.draft.copyWith(
        script: script,
        speechSegments: matchSpeechSegments(
          state.draft.speechSegments,
          script,
        ),
      );

  PrototypeDraft _draftForImportedSource(
    String script, {
    required String title,
    required int? sourceVideoAssetId,
    required int? sourceAudioAssetId,
  }) {
    return state.draft.copyWith(
      title: title,
      script: script,
      sourceVideoAssetId: sourceVideoAssetId,
      sourceAudioAssetId: sourceAudioAssetId,
      scenes: const [],
      speechSegments: splitSpeechSegments(script),
      subtitle: state.draft.subtitle.copyWith(fontSize: 72),
    );
  }

  void updateTitle(String value) {
    state = state.copyWith(draft: state.draft.copyWith(title: value));
  }

  void setExtractSource(ExtractSource value) {
    state = state.copyWith(
      extraction: state.extraction.copyWith(
        source: value,
        sourceValue: '',
        completed: false,
        error: null,
      ),
    );
  }

  void setSourceValue(String value) {
    state = state.copyWith(
      extraction:
          state.extraction.copyWith(sourceValue: value, completed: false),
    );
  }

  void completeExtraction() {
    if (state.extraction.sourceValue.trim().isEmpty) return;
    state = state.copyWith(
      extraction: state.extraction.copyWith(completed: true),
      draft: _draftWithScript(
        '这个夏天，让日常多一点轻盈。全新系列从真实生活出发，用舒适材质和简洁设计，陪你开启每一天。',
      ),
      compliance: ComplianceStatus.passed,
    );
  }

  void runComplianceCheck() {
    state = state.copyWith(
      compliance: state.draft.script.contains('违禁')
          ? ComplianceStatus.needsChanges
          : ComplianceStatus.passed,
    );
  }

  void previewRewrite(String style) {
    state = state.copyWith(
      rewritePreview: 'AI $style版：把重点说得更自然，让观众更容易记住。',
    );
  }

  Future<void> saveRemote() async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) return;
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final project = await coordinator.saveDraft(state.draft);
      state = state.copyWith(
        remoteMode: true,
        projectId: int.tryParse(project.id),
        configVersion: project.configVersion,
        syncStatus: SyncStatus.synced,
        syncError: null,
      );
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
    }
  }

  Future<void> previewRewriteRemote(
    RewriteStyle style, {
    String? displayStyle,
  }) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) {
      if (!state.remoteMode) {
        previewRewrite(displayStyle ?? style.name);
        return;
      }
      const message = '后端服务初始化失败，请重新登录后重试';
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: message,
        rewritePreview: null,
      );
      return;
    }
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final response = await coordinator.rewrite(state.draft, style);
      state = state.copyWith(
        rewritePreview: response.rewritten,
        remoteMode: true,
        syncStatus: SyncStatus.synced,
      );
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
      if (!state.remoteMode) previewRewrite(displayStyle ?? style.name);
    }
  }

  Future<bool> generateMarketingCopy(CopywritingBrief brief) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) {
      const message = '后端服务初始化失败，请重新登录后重试';
      state = state.copyWith(
        remoteMode: true,
        syncStatus: SyncStatus.error,
        syncError: message,
      );
      return false;
    }
    state = state.copyWith(
      remoteMode: true,
      syncStatus: SyncStatus.syncing,
      syncError: null,
    );
    try {
      final response = await coordinator.generateCopywriting(
        state.draft,
        brief,
      );
      final draft = _draftWithScript(response.generatedText);
      state = state.copyWith(
        draft: draft,
        compliance: ComplianceStatus.passed,
        syncStatus: SyncStatus.synced,
        syncError: null,
      );
      return true;
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: _generationErrorMessage(error),
      );
      return false;
    }
  }

  Future<void> startConfiguredGeneration() async {
    if (state.generation.status == GenerationStatus.running) return;
    if (!state.remoteMode) {
      startGeneration();
      return;
    }
    if (validateBeforeGeneration().isNotEmpty) return;
    final avatarId = int.tryParse(state.draft.avatarId ?? '');
    final voiceId = int.tryParse(state.draft.voiceId ?? '');
    final sourceAudioId = state.draft.sourceAudioAssetId;
    if (avatarId == null || voiceId == null) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: '请选择已上传的数字人物和声音',
      );
      return;
    }
    final voiceReferenceText = state.draft.voiceReferenceText.trim();
    await startRemoteGeneration(
      ProjectGenerateRequest(
        sourceAudioAssetId: sourceAudioId,
        voiceAssetId: voiceId,
        voiceReferenceText: voiceReferenceText,
        avatarAssetId: avatarId,
        idempotencyKey: const Uuid().v4(),
      ),
    );
  }

  Future<void> startRemoteGeneration(ProjectGenerateRequest request) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) {
      if (!state.remoteMode) {
        startGeneration();
        return;
      }
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: '后端服务尚未就绪',
        generation: const PrototypeGeneration(
          status: GenerationStatus.failed,
          progress: 0,
          stage: '无法连接后端服务',
        ),
      );
      return;
    }
    if (validateBeforeGeneration().isNotEmpty) return;
    state = state.copyWith(
      remoteMode: true,
      syncStatus: SyncStatus.syncing,
      syncError: null,
      generation: const PrototypeGeneration(
        status: GenerationStatus.running,
        progress: 0,
        stage: '提交生成任务',
      ),
    );
    try {
      final task = await coordinator.generate(
        state.draft,
        request,
        onUpdate: (task) {
          final retrying = task.stage == 'retrying';
          state = state.copyWith(
            generation: state.generation.copyWith(
              progress: task.progress,
              stage: retrying
                  ? '正在自动重试 ${task.retryCount}/${task.maxRetries}'
                  : serverGenerationStageLabel(task.stage, task.errorMessage),
              taskId: task.id,
              queuePosition: task.queuePosition,
              aheadCount: task.aheadCount,
              estimatedWaitSeconds: task.estimatedWaitSeconds,
              serverStage: task.stage,
              stageProgress: task.stageProgress,
              retryCount: task.retryCount,
              maxRetries: task.maxRetries,
              queuedAt: task.queuedAt,
              startedAt: task.startedAt,
              completedAt: task.completedAt,
            ),
          );
        },
      );
      state = state.copyWith(
        syncStatus: SyncStatus.synced,
        generation: PrototypeGeneration(
          status: switch (task.status.name) {
            'completed' => GenerationStatus.completed,
            'cancelled' => GenerationStatus.cancelled,
            _ => GenerationStatus.failed,
          },
          progress: task.progress,
          stage: task.errorMessage ??
              (task.status.name == 'cancelled' ? '已取消' : '成品已生成'),
          videoUrl: task.videoUrl,
          outputAssetId: task.outputAssetId,
          durationMs: task.durationMs,
          taskId: task.id,
          queuePosition: task.queuePosition,
          aheadCount: task.aheadCount,
          estimatedWaitSeconds: task.estimatedWaitSeconds,
          serverStage: task.stage,
          stageProgress: task.stageProgress,
          retryCount: task.retryCount,
          maxRetries: task.maxRetries,
          queuedAt: task.queuedAt,
          startedAt: task.startedAt,
          completedAt: task.completedAt,
        ),
      );
      if (task.status.name == 'completed') {
        await loadRemoteLibraries();
      }
    } catch (error) {
      final message = _generationErrorMessage(error);
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: message,
        generation: state.generation.copyWith(
          status: GenerationStatus.failed,
          stage: message,
        ),
      );
    }
  }

  void confirmRewrite() {
    final preview = state.rewritePreview;
    if (preview == null) {
      return;
    }
    state = state.copyWith(
      draft: _draftWithScript(preview),
      rewritePreview: null,
    );
  }

  void discardRewrite() {
    state = state.copyWith(rewritePreview: null);
  }

  void selectAvatar(String id) {
    state = state.copyWith(draft: state.draft.copyWith(avatarId: id));
  }

  void selectVoice(String id) {
    final matches = state.assets.where(
      (asset) =>
          asset.id == id &&
          asset.kind == PrototypeAssetKind.voice &&
          asset.isReady,
    );
    state = state.copyWith(
      draft: state.draft.copyWith(
        voiceId: id,
        voiceReferenceText: matches.isEmpty
            ? ''
            : matches.first.voiceReferenceText?.trim() ?? '',
      ),
    );
  }

  Future<void> uploadAvatar(File file) {
    return _uploadOwnedAsset(file, remote_asset.AssetRole.avatar);
  }

  Future<void> uploadVoice(File file) {
    return _uploadOwnedAsset(file, remote_asset.AssetRole.voice);
  }

  Future<void> uploadMaterial(File file) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) return;
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final asset = await coordinator.uploadLibraryMaterial(file);
      final prototype = _prototypeAsset(asset);
      state = state.copyWith(
        assets: [
          prototype,
          ...state.assets.where((item) => item.id != prototype.id),
        ],
        syncStatus: SyncStatus.synced,
      );
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
    }
  }

  Future<String> resolveAssetUrl(String id) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) throw StateError('资源服务不可用');
    return coordinator.getAssetDownloadUrl(id);
  }

  /// 重新触发质检并轮询结果，更新库中对应资源。
  Future<void> reprepareAsset(String id) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) return;
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final asset = await coordinator.prepareAsset(id);
      final prototype = _prototypeAsset(asset);
      state = state.copyWith(
        assets: [
          for (final item in state.assets)
            if (item.id == id) prototype else item,
        ],
        syncStatus: SyncStatus.synced,
      );
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
    }
  }

  Future<void> _uploadOwnedAsset(
    File file,
    remote_asset.AssetRole role,
  ) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) return;
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final asset = await coordinator.uploadAsset(file, role);
      if (role == remote_asset.AssetRole.voice) {
        _adoptReadyVoice(asset);
        return;
      }
      final prototype = _prototypeAsset(asset);
      state = state.copyWith(
        assets: [
          prototype,
          ...state.assets.where((item) => item.id != prototype.id),
        ],
        draft: role == remote_asset.AssetRole.avatar
            ? state.draft.copyWith(avatarId: asset.id)
            : state.draft.copyWith(voiceId: asset.id),
        syncStatus: SyncStatus.synced,
      );
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
    }
  }

  /// 录音提交流程：upload voice -> prepare -> poll，ready 后采用 Worker
  /// 返回的实际转写并自动选中。
  Future<remote_asset.Asset> submitVoiceRecording(
    File file,
  ) async {
    final coordinator = remoteCoordinator;
    if (coordinator == null) {
      throw StateError('后端服务初始化失败，请重新登录后重试');
    }
    state = state.copyWith(syncStatus: SyncStatus.syncing, syncError: null);
    try {
      final asset = await coordinator.uploadAsset(
        file,
        remote_asset.AssetRole.voice,
      );
      _adoptReadyVoice(asset);
      return asset;
    } catch (error) {
      state = state.copyWith(
        syncStatus: SyncStatus.error,
        syncError: error.toString(),
      );
      rethrow;
    }
  }

  void _adoptReadyVoice(remote_asset.Asset asset) {
    final referenceText = asset.voiceReferenceText?.trim() ?? '';
    if (referenceText.isEmpty) {
      throw AssetServiceException(
        '声音转写不可用，请重新录制',
        code: 'VOICE_TRANSCRIPTION_MISSING',
      );
    }
    final prototype = _prototypeAsset(asset);
    state = state.copyWith(
      assets: [
        prototype,
        ...state.assets.where((item) => item.id != prototype.id),
      ],
      draft: state.draft.copyWith(
        voiceId: asset.id,
        voiceReferenceText: referenceText,
      ),
      syncStatus: SyncStatus.synced,
      syncError: null,
    );
  }

  void setSpeed(double value) {
    state = state.copyWith(draft: state.draft.copyWith(speed: value));
  }

  void setVolume(double value) {
    state = state.copyWith(draft: state.draft.copyWith(volume: value));
  }

  void setTitleEnabled(bool value) {
    state = state.copyWith(
      production: state.production.copyWith(titleEnabled: value),
      draft: state.draft.copyWith(
        cover: state.draft.cover.copyWith(enabled: value),
      ),
    );
  }

  void setBusinessCardEnabled(bool value) {
    state = state.copyWith(
      production: state.production.copyWith(businessCardEnabled: value),
    );
  }

  void setSubtitleEnabled(bool value) {
    state = state.copyWith(
      production: state.production.copyWith(subtitleEnabled: value),
      draft: state.draft.copyWith(
        subtitle: state.draft.subtitle.copyWith(enabled: value),
      ),
    );
  }

  void selectTitleTemplate(String value) {
    state = state.copyWith(
      production: state.production.copyWith(titleTemplate: value),
    );
  }

  void selectSubtitleTemplate(String value) {
    state = state.copyWith(
      production: state.production.copyWith(),
      draft: state.draft.copyWith(
        subtitle: state.draft.subtitle.copyWith(template: value),
      ),
    );
  }

  void updateSubtitleStyle({
    String? template,
    double? fontSize,
    int? colorValue,
    String? position,
  }) {
    state = state.copyWith(
      draft: state.draft.copyWith(
        subtitle: state.draft.subtitle.copyWith(
          template: template,
          fontSize:
              fontSize == null ? null : normalizeSubtitleFontSize(fontSize),
          colorValue: colorValue,
          position: position,
        ),
      ),
    );
  }

  void updateCoverTitleStyle({
    String? text,
    String? fontFamily,
    double? fontSize,
    int? colorValue,
    double? xNormalized,
    double? yNormalized,
  }) {
    final nextText = text ?? state.draft.cover.title;
    state = state.copyWith(
      draft: state.draft.copyWith(
        title: nextText,
        cover: state.draft.cover.copyWith(
          title: nextText,
          fontFamily: fontFamily,
          fontSize: fontSize,
          colorValue: colorValue,
          xNormalized: xNormalized,
          yNormalized: yNormalized,
        ),
      ),
    );
  }

  void setTitleDuration(String value) {
    state = state.copyWith(
      production: state.production.copyWith(titleDuration: value),
    );
  }

  void setMusic(String value) {
    state = state.copyWith(
      production: state.production.copyWith(music: value),
    );
  }

  void setVideoSpeed(double value) {
    state = state.copyWith(
      production: state.production.copyWith(videoSpeed: value),
    );
  }

  void selectSceneAsset(String sceneId, String assetId) {
    updateScene(sceneId, (scene) => scene.copyWith(assetId: assetId));
  }

  void setSceneMode(String sceneId, PrototypeSceneMode value) {
    updateScene(sceneId, (scene) => scene.copyWith(mode: value));
  }

  void setScenePosition(String sceneId, PipPosition value) {
    updateScene(sceneId, (scene) => scene.copyWith(pipPosition: value));
  }

  void updateScene(
    String id,
    PrototypeScene Function(PrototypeScene) update,
  ) {
    state = state.copyWith(
      draft: state.draft.copyWith(
        scenes: [
          for (final scene in state.draft.scenes)
            if (scene.id == id) update(scene) else scene,
        ],
      ),
    );
  }

  void addScene() {
    final scenes = state.draft.scenes;
    final number = scenes.length + 1;
    final start = scenes.isEmpty ? 0 : scenes.last.endSeconds;
    state = state.copyWith(
      draft: state.draft.copyWith(
        scenes: [
          ...scenes,
          PrototypeScene(
            id: 'scene-$number',
            title: '场景 $number',
            assetId: null,
            mode: PrototypeSceneMode.fullScreen,
            position: '居中',
            startSeconds: start,
            endSeconds: start + 8,
          ),
        ],
      ),
    );
  }

  Future<void> attachTemporaryMaterial(
    String segmentId,
    File file, {
    required bool insert,
  }) async {
    final coordinator = remoteCoordinator;
    final projectId = state.projectId;
    if (coordinator == null || projectId == null) {
      throw StateError('请先保存项目后再添加相册素材');
    }
    final assetId = await coordinator.uploadTemporaryMaterial(file, projectId);
    state = state.copyWith(
      draft: state.draft.copyWith(
        speechSegments: [
          for (final segment in state.draft.speechSegments)
            if (segment.id == segmentId)
              insert
                  ? segment.copyWith(insertAssetId: assetId)
                  : segment.copyWith(overlayAssetId: assetId)
            else
              segment,
        ],
      ),
    );
  }

  void setSegmentOverlayPosition(String segmentId, String position) {
    state = state.copyWith(
      draft: state.draft.copyWith(
        speechSegments: [
          for (final segment in state.draft.speechSegments)
            if (segment.id == segmentId)
              segment.copyWith(overlayPosition: position)
            else
              segment,
        ],
      ),
    );
  }

  void setSubtitle(PrototypeSubtitle value) {
    state = state.copyWith(draft: state.draft.copyWith(subtitle: value));
  }

  void setCover(PrototypeCover value) {
    state = state.copyWith(draft: state.draft.copyWith(cover: value));
  }

  void selectTab(int value) {
    state = state.copyWith(selectedTab: value);
  }

  void startGeneration() {
    if (validateBeforeGeneration().isNotEmpty) {
      return;
    }
    _generationTimer?.cancel();
    state = state.copyWith(
      generation: const PrototypeGeneration(
        status: GenerationStatus.running,
        progress: 0,
        stage: '语音合成',
      ),
    );
    final tick = Duration(
      milliseconds: (generationDuration.inMilliseconds / 5).round(),
    );
    _generationTimer = Timer.periodic(tick, (timer) {
      const stages = ['语音合成', '口型同步', '画面合成', '字幕封面', '成品完成'];
      final progress = (state.generation.progress + 20).clamp(0, 100);
      final completed = progress == 100;
      state = state.copyWith(
        generation: PrototypeGeneration(
          status:
              completed ? GenerationStatus.completed : GenerationStatus.running,
          progress: progress,
          stage: stages[(progress ~/ 20 - 1).clamp(0, stages.length - 1)],
        ),
      );
      if (completed) {
        timer.cancel();
      }
    });
  }

  Future<void> cancelGeneration() async {
    _generationTimer?.cancel();
    if (state.remoteMode) {
      await remoteCoordinator?.cancelGeneration();
    }
    state = state.copyWith(
      generation: state.generation.copyWith(
        status: GenerationStatus.cancelled,
        stage: '已取消',
      ),
    );
  }

  void failGeneration() {
    _generationTimer?.cancel();
    state = state.copyWith(
      generation: state.generation.copyWith(
        status: GenerationStatus.failed,
        stage: '生成失败',
      ),
    );
  }

  Future<void> retryGeneration() {
    return startConfiguredGeneration();
  }

  void duplicateProject() {
    _generationTimer?.cancel();
    state = state.copyWith(
      draft: state.draft.copyWith(title: '${state.draft.title} 副本'),
      generation: const PrototypeGeneration(
        status: GenerationStatus.idle,
        progress: 0,
        stage: '等待生成',
      ),
      rewritePreview: null,
    );
  }

  @override
  void dispose() {
    _generationTimer?.cancel();
    super.dispose();
  }
}

class RemoteCoordinator {
  RemoteCoordinator(this._projects, [this._assets, this._imports]);

  final ProjectService _projects;
  final AssetService? _assets;
  final ImportService? _imports;
  Project? _project;
  int? _generationTaskId;
  bool _generationForeground = true;
  bool _generationViewAttached = true;
  Completer<void>? _generationWake;
  Map<String, remote_asset.Asset> _libraryAssets = const {};

  int? get projectId => _project == null ? null : int.tryParse(_project!.id);
  int get configVersion => _project?.configVersion ?? 1;

  void attachGenerationView() {
    _generationViewAttached = true;
    _wakeGenerationPoll();
  }

  void detachGenerationView() {
    _generationViewAttached = false;
    _wakeGenerationPoll();
  }

  void setGenerationForeground(bool foreground) {
    _generationForeground = foreground;
    if (foreground) _wakeGenerationPoll();
  }

  void _wakeGenerationPoll() {
    final wake = _generationWake;
    if (wake != null && !wake.isCompleted) wake.complete();
  }

  Future<void> _waitForGenerationPoll(Duration duration) async {
    while (!_generationViewAttached) {
      final wake = Completer<void>();
      _generationWake = wake;
      await wake.future;
    }
    final wake = Completer<void>();
    _generationWake = wake;
    await Future.any<void>([Future<void>.delayed(duration), wake.future]);
    if (identical(_generationWake, wake)) _generationWake = null;
  }

  Future<RemoteLibraries> loadLibraries() async {
    final assets = _assets;
    if (assets == null) throw StateError('asset service is unavailable');
    final results = await Future.wait([
      _projects.getProjects(),
      assets.getAssets(),
    ]);
    final libraryAssets = (results[1] as remote_asset.AssetsResponse).assets;
    _libraryAssets = {for (final asset in libraryAssets) asset.id: asset};
    return RemoteLibraries(
      projects: (results[0] as ProjectsResponse).items,
      assets: libraryAssets,
    );
  }

  Future<remote_asset.Asset> refreshAsset(String id) async {
    final assets = _assets;
    if (assets == null) throw StateError('资源服务不可用');
    final asset = await assets.getAsset(id);
    _libraryAssets = {..._libraryAssets, asset.id: asset};
    return asset;
  }

  Future<Project> getProject(String projectId) async {
    final project = await _projects.getProject(projectId);
    final schemaVersion = project.rawConfig['schema_version'];
    if (schemaVersion != null &&
        (schemaVersion is! int || schemaVersion != 1)) {
      throw StateError('项目配置版本过新，请升级应用后再打开');
    }
    return project;
  }

  void useProject(Project project) => _project = project;

  Future<ImportedSource> importDouyin(
    String shareText, {
    void Function(String stage)? onStage,
  }) async {
    final imports = _imports;
    if (imports == null) throw StateError('import service is unavailable');
    final result = await imports.importDouyin(shareText);
    final script = await imports.waitForTranscription(
      result.transcriptionTaskId,
      onStage: onStage,
    );
    _project = await _projects.getProject(result.projectId.toString());
    return ImportedSource(
      project: _project!,
      title: _project!.name,
      script: script,
      videoAssetId: result.videoAssetId,
      audioAssetId: result.sourceAudioAssetId,
    );
  }

  Future<ImportedSource> importUploaded(File file) async {
    final assets = _assets;
    final imports = _imports;
    if (assets == null || imports == null) {
      throw StateError('upload services are unavailable');
    }
    final assetId = int.parse(
      await assets.uploadAsset(
        file: file,
        type: remote_asset.AssetType.material,
        role: remote_asset.AssetRole.source,
        onProgress: (_) {},
      ),
    );
    final result = await imports.prepareUploadedAsset(assetId);
    final script = await imports.waitForTranscription(
      result.transcriptionTaskId,
    );
    _project = await _projects.getProject(result.projectId.toString());
    final filename = file.uri.pathSegments.last;
    return ImportedSource(
      project: _project!,
      title: filename.contains('.')
          ? filename.substring(0, filename.lastIndexOf('.'))
          : filename,
      script: script,
      videoAssetId: result.videoAssetId,
      audioAssetId: result.sourceAudioAssetId,
    );
  }

  /// 上传数字人/声音资源：upload -> prepare -> poll，上传成功不等于 ready。
  /// 任何阶段失败都映射为 AssetServiceException。
  Future<remote_asset.Asset> uploadAsset(
    File file,
    remote_asset.AssetRole role, {
    Duration pollInterval = const Duration(seconds: 2),
    Duration pollTimeout = const Duration(minutes: 5),
  }) async {
    final assets = _assets;
    if (assets == null) {
      throw AssetServiceException(
        '资源服务不可用',
        code: 'SERVICE_UNAVAILABLE',
      );
    }
    final type = role == remote_asset.AssetRole.avatar
        ? remote_asset.AssetType.avatar
        : remote_asset.AssetType.voice;
    try {
      final assetId = await assets.uploadAsset(
        file: file,
        type: type,
        role: role,
        onProgress: (_) {},
      );
      return prepareAsset(
        assetId,
        pollInterval: pollInterval,
        pollTimeout: pollTimeout,
      );
    } on AssetServiceException {
      rethrow;
    } catch (error) {
      throw AssetServiceException(error.toString(), code: 'UPLOAD_FAILED');
    }
  }

  /// 触发资源质检并轮询到 ready/failed；failed 会抛出可理解的错误。
  Future<remote_asset.Asset> prepareAsset(
    String assetId, {
    Duration pollInterval = const Duration(seconds: 2),
    Duration pollTimeout = const Duration(minutes: 5),
  }) async {
    final assets = _assets;
    if (assets == null) {
      throw AssetServiceException(
        '资源服务不可用',
        code: 'SERVICE_UNAVAILABLE',
      );
    }
    try {
      await assets.prepareAsset(assetId);
      final asset = await assets.pollAssetStatus(
        assetId,
        interval: pollInterval,
        timeout: pollTimeout,
      );
      if (asset.isFailed) {
        throw AssetServiceException(
          asset.errorMessage ?? '资源质检未通过',
          code: 'PREPARATION_FAILED',
        );
      }
      _libraryAssets = {..._libraryAssets, asset.id: asset};
      return asset;
    } on AssetServiceException {
      rethrow;
    } catch (error) {
      throw AssetServiceException(error.toString(), code: 'PREPARATION_FAILED');
    }
  }

  Future<int> uploadTemporaryMaterial(File file, int projectId) async {
    final assets = _assets;
    if (assets == null) {
      throw StateError('资源服务不可用');
    }
    final assetId = await assets.uploadAsset(
      file: file,
      type: remote_asset.AssetType.material,
      role: remote_asset.AssetRole.material,
      projectId: projectId,
      temporary: true,
      onProgress: (_) {},
    );
    return int.parse(assetId);
  }

  Future<remote_asset.Asset> uploadLibraryMaterial(File file) async {
    final assets = _assets;
    if (assets == null) throw StateError('资源服务不可用');
    final assetId = await assets.uploadAsset(
      file: file,
      type: remote_asset.AssetType.material,
      role: remote_asset.AssetRole.material,
      temporary: false,
      onProgress: (_) {},
    );
    final asset = await assets.getAsset(assetId);
    if (asset.mimeType.startsWith('video/')) return prepareAsset(assetId);
    return asset;
  }

  Future<String> getAssetDownloadUrl(String id) async {
    final assets = _assets;
    if (assets == null) throw StateError('资源服务不可用');
    return assets.getDownloadUrl(id);
  }

  Future<Project> saveDraft(PrototypeDraft draft) async {
    final avatar = _readyOwnedAsset(
      draft.avatarId,
      remote_asset.AssetRole.avatar,
    );
    final voice = _readyOwnedAsset(
      draft.voiceId,
      remote_asset.AssetRole.voice,
    );
    final previousConfig = Map<String, dynamic>.from(
      _project?.rawConfig ?? const {},
    )
      ..remove('avatar_asset_id')
      ..remove('voice_asset_id')
      ..remove('voice_reference_text')
      ..remove('source_video_asset_id')
      ..remove('source_audio_asset_id')
      ..remove('cover');
    final previousSubtitle = _configMap(previousConfig['subtitle']);
    final previousScenes = previousConfig['scenes'];
    final configJson = jsonEncode({
      ...previousConfig,
      'schema_version': 1,
      'script': draft.script,
      if (draft.sourceVideoAssetId case final sourceVideoId?)
        'source_video_asset_id': sourceVideoId,
      if (draft.sourceAudioAssetId case final sourceAudioId?)
        'source_audio_asset_id': sourceAudioId,
      if (avatar != null) 'avatar_asset_id': int.parse(avatar.id),
      if (voice != null) 'voice_asset_id': int.parse(voice.id),
      if (voice != null && draft.voiceReferenceText.trim().isNotEmpty)
        'voice_reference_text': draft.voiceReferenceText.trim(),
      'speed': draft.speed,
      'volume': draft.volume,
      'subtitle': {
        ...previousSubtitle,
        'enabled': draft.subtitle.enabled,
        'template': draft.subtitle.template,
        'font_size': draft.subtitle.fontSize.round(),
        'color_value': draft.subtitle.colorValue,
        'position': normalizeSubtitlePosition(draft.subtitle.position),
      },
      if (draft.cover.enabled)
        'cover': {
          'cover_type': 'first_frame',
          'title': draft.title,
          'title_font_family': draft.cover.fontFamily,
          'title_font_size': draft.cover.fontSize.round(),
          'title_color': {
            'r': (draft.cover.colorValue >> 16) & 0xFF,
            'g': (draft.cover.colorValue >> 8) & 0xFF,
            'b': draft.cover.colorValue & 0xFF,
            'a': ((draft.cover.colorValue >> 24) & 0xFF) / 255,
          },
          'title_x': draft.cover.xNormalized,
          'title_y': draft.cover.yNormalized,
        },
      'scenes': [
        for (final scene in draft.scenes)
          if (int.tryParse(scene.assetId ?? '') case final assetId?)
            {
              ..._matchingSceneConfig(previousScenes, scene.id),
              'id': scene.id,
              'title': scene.title,
              'asset_id': assetId,
              'mode': 'fullscreen',
              'start_seconds': scene.startSeconds,
              'end_seconds': scene.endSeconds,
            },
      ],
      'speech_segments': [
        for (final segment in draft.speechSegments)
          {
            'id': segment.id,
            'text': segment.text,
            'order': segment.order,
            if (segment.overlayAssetId case final assetId?)
              'overlay_asset_id': assetId,
            if (segment.insertAssetId case final assetId?)
              'insert_asset_id': assetId,
            'overlay_position': segment.overlayPosition,
            'insert_duration_seconds': segment.insertDurationSeconds,
          },
      ],
    });

    _project = _project == null
        ? await _projects.createProject(
            CreateProjectRequest(name: draft.title, configJson: configJson),
          )
        : await _projects.updateProject(
            _project!.id,
            title: draft.title,
            configJson: configJson,
            configVersion: _project!.configVersion,
          );
    return _project!;
  }

  static Map<String, dynamic> _configMap(Object? value) =>
      value is Map ? Map<String, dynamic>.from(value) : {};

  static Map<String, dynamic> _matchingSceneConfig(
    Object? value,
    String sceneId,
  ) {
    if (value is! List) return {};
    for (final item in value) {
      if (item is Map && item['id']?.toString() == sceneId) {
        return Map<String, dynamic>.from(item);
      }
    }
    return {};
  }

  remote_asset.Asset? _readyOwnedAsset(
    String? id,
    remote_asset.AssetRole role,
  ) {
    final asset = id == null ? null : _libraryAssets[id];
    return asset != null && asset.role == role && asset.isReady ? asset : null;
  }

  Future<RewriteResponse> rewrite(
      PrototypeDraft draft, RewriteStyle style) async {
    final project = await saveDraft(draft);
    final taskId = await _projects.rewriteProject(
      project.id,
      RewriteRequest(text: draft.script, style: style),
    );
    return _projects.pollRewriteTask(taskId);
  }

  Future<CopywritingResponse> generateCopywriting(
    PrototypeDraft draft,
    CopywritingBrief brief,
  ) async {
    final project = await saveDraft(draft);
    final taskId = await _projects.generateCopywriting(project.id, brief);
    return _projects.pollCopywritingTask(taskId);
  }

  Future<GenerationTask> generate(
    PrototypeDraft draft,
    ProjectGenerateRequest request, {
    void Function(GenerationTask)? onUpdate,
  }) async {
    final project = await saveDraft(draft);
    final taskId = await _projects.generateVideo(project.id, request);
    _generationTaskId = taskId;
    return _projects.pollGenerationTask(
      taskId,
      onUpdate: onUpdate,
      nextInterval: () => _generationForeground
          ? const Duration(seconds: 3)
          : const Duration(seconds: 15),
      wait: _waitForGenerationPoll,
    );
  }

  Future<void> cancelGeneration() async {
    final taskId = _generationTaskId;
    if (taskId != null) await _projects.cancelTask(taskId);
  }
}
