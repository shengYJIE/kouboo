import '../../core/api/api_client.dart';
import 'models/subtitle.dart';
import 'models/frame_slot.dart';

/// 编辑器服务
class EditorService {
  final ApiClient _apiClient;

  EditorService(this._apiClient);

  // ========== 字幕相关 ==========

  /// 获取项目字幕轨道
  Future<SubtitleTrack> getSubtitleTrack(String projectId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/projects/$projectId/subtitle',
      );
      return SubtitleTrack.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新字幕样式
  Future<SubtitleTrack> updateSubtitleStyle(
    String projectId,
    SubtitleStyle style,
  ) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/subtitle/style',
        data: style.toJson(),
      );
      return SubtitleTrack.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 启用/禁用字幕
  Future<SubtitleTrack> toggleSubtitle(String projectId, bool enabled) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/subtitle/toggle',
        data: {'enabled': enabled},
      );
      return SubtitleTrack.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 添加字幕条目
  Future<SubtitleEntry> addSubtitleEntry(
    String projectId,
    SubtitleEntry entry,
  ) async {
    try {
      final response = await _apiClient.dio.post<Map<String, dynamic>>(
        '/projects/$projectId/subtitle/entries',
        data: entry.toJson(),
      );
      return SubtitleEntry.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新字幕条目
  Future<SubtitleEntry> updateSubtitleEntry(
    String projectId,
    String entryId,
    SubtitleEntry entry,
  ) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/subtitle/entries/$entryId',
        data: entry.toJson(),
      );
      return SubtitleEntry.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 删除字幕条目
  Future<void> deleteSubtitleEntry(String projectId, String entryId) async {
    try {
      await _apiClient.dio.delete<void>(
        '/projects/$projectId/subtitle/entries/$entryId',
      );
    } catch (e) {
      rethrow;
    }
  }

  /// 批量更新字幕条目
  Future<List<SubtitleEntry>> batchUpdateSubtitleEntries(
    String projectId,
    List<SubtitleEntry> entries,
  ) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/subtitle/entries/batch',
        data: {
          'entries': entries.map((e) => e.toJson()).toList(),
        },
      );
      return (response.data!['entries'] as List<dynamic>)
          .map((e) => SubtitleEntry.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      rethrow;
    }
  }

  // ========== 画面槽相关 ==========

  /// 获取项目画面槽列表
  Future<List<FrameSlot>> getFrameSlots(String projectId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots',
      );
      return (response.data!['slots'] as List<dynamic>)
          .map((e) => FrameSlot.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      rethrow;
    }
  }

  /// 创建画面槽
  Future<FrameSlot> createFrameSlot(
    String projectId,
    FrameSlot slot,
  ) async {
    try {
      final response = await _apiClient.dio.post<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots',
        data: slot.toJson(),
      );
      return FrameSlot.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新画面槽
  Future<FrameSlot> updateFrameSlot(
    String projectId,
    String slotId,
    FrameSlot slot,
  ) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots/$slotId',
        data: slot.toJson(),
      );
      return FrameSlot.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 删除画面槽
  Future<void> deleteFrameSlot(String projectId, String slotId) async {
    try {
      await _apiClient.dio.delete<void>(
        '/projects/$projectId/frame-slots/$slotId',
      );
    } catch (e) {
      rethrow;
    }
  }

  /// 更新画面槽位置
  Future<FrameSlot> updateFrameSlotPosition(
    String projectId,
    String slotId,
    FramePosition position,
  ) async {
    try {
      final response = await _apiClient.dio.patch<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots/$slotId/position',
        data: position.toJson(),
      );
      return FrameSlot.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新画面槽尺寸
  Future<FrameSlot> updateFrameSlotSize(
    String projectId,
    String slotId,
    FrameSize size,
  ) async {
    try {
      final response = await _apiClient.dio.patch<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots/$slotId/size',
        data: size.toJson(),
      );
      return FrameSlot.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新画面槽层级
  Future<FrameSlot> updateFrameSlotZIndex(
    String projectId,
    String slotId,
    int zIndex,
  ) async {
    try {
      final response = await _apiClient.dio.patch<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots/$slotId/z-index',
        data: {'z_index': zIndex},
      );
      return FrameSlot.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 批量更新画面槽层级
  Future<List<FrameSlot>> batchUpdateFrameSlotZIndex(
    String projectId,
    Map<String, int> slotZIndexMap,
  ) async {
    try {
      final response = await _apiClient.dio.patch<Map<String, dynamic>>(
        '/projects/$projectId/frame-slots/z-index/batch',
        data: {'slots': slotZIndexMap},
      );
      return (response.data!['slots'] as List<dynamic>)
          .map((e) => FrameSlot.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (e) {
      rethrow;
    }
  }

  // ========== 画中画相关 ==========

  /// 获取画中画配置
  Future<PictureInPictureConfig> getPipConfig(String projectId) async {
    try {
      final response = await _apiClient.dio.get<Map<String, dynamic>>(
        '/projects/$projectId/pip',
      );
      return PictureInPictureConfig.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 更新画中画配置
  Future<PictureInPictureConfig> updatePipConfig(
    String projectId,
    PictureInPictureConfig config,
  ) async {
    try {
      final response = await _apiClient.dio.put<Map<String, dynamic>>(
        '/projects/$projectId/pip',
        data: config.toJson(),
      );
      return PictureInPictureConfig.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }

  /// 启用/禁用画中画
  Future<PictureInPictureConfig> togglePip(
    String projectId,
    bool enabled,
  ) async {
    try {
      final response = await _apiClient.dio.patch<Map<String, dynamic>>(
        '/projects/$projectId/pip/toggle',
        data: {'enabled': enabled},
      );
      return PictureInPictureConfig.fromJson(response.data!);
    } catch (e) {
      rethrow;
    }
  }
}
