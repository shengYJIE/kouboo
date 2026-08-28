import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/api/api_client.dart';
import 'editor_service.dart';
import 'models/subtitle.dart';
import 'models/frame_slot.dart';

// Service provider
final editorServiceProvider = Provider<EditorService>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return EditorService(apiClient);
});

// ========== 字幕状态管理 ==========

class SubtitleState {
  final SubtitleTrack? track;
  final bool isLoading;
  final String? error;

  const SubtitleState({
    this.track,
    this.isLoading = false,
    this.error,
  });

  SubtitleState copyWith({
    SubtitleTrack? track,
    bool? isLoading,
    String? error,
  }) {
    return SubtitleState(
      track: track ?? this.track,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

class SubtitleNotifier extends StateNotifier<SubtitleState> {
  final EditorService _service;
  final String projectId;

  SubtitleNotifier(this._service, this.projectId)
      : super(const SubtitleState());

  Future<void> load() async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final track = await _service.getSubtitleTrack(projectId);
      state = state.copyWith(track: track, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> updateStyle(SubtitleStyle style) async {
    try {
      final track = await _service.updateSubtitleStyle(projectId, style);
      state = state.copyWith(track: track);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> toggle(bool enabled) async {
    try {
      final track = await _service.toggleSubtitle(projectId, enabled);
      state = state.copyWith(track: track);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> addEntry(SubtitleEntry entry) async {
    try {
      await _service.addSubtitleEntry(projectId, entry);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> updateEntry(String entryId, SubtitleEntry entry) async {
    try {
      await _service.updateSubtitleEntry(projectId, entryId, entry);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> deleteEntry(String entryId) async {
    try {
      await _service.deleteSubtitleEntry(projectId, entryId);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> batchUpdateEntries(List<SubtitleEntry> entries) async {
    try {
      await _service.batchUpdateSubtitleEntries(projectId, entries);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }
}

final subtitleProvider =
    StateNotifierProvider.family<SubtitleNotifier, SubtitleState, String>(
        (ref, projectId) {
  final service = ref.watch(editorServiceProvider);
  return SubtitleNotifier(service, projectId);
});

// ========== 画面槽状态管理 ==========

class FrameSlotListState {
  final List<FrameSlot> slots;
  final bool isLoading;
  final String? error;
  final String? selectedSlotId;

  const FrameSlotListState({
    this.slots = const [],
    this.isLoading = false,
    this.error,
    this.selectedSlotId,
  });

  FrameSlotListState copyWith({
    List<FrameSlot>? slots,
    bool? isLoading,
    String? error,
    String? selectedSlotId,
  }) {
    return FrameSlotListState(
      slots: slots ?? this.slots,
      isLoading: isLoading ?? this.isLoading,
      error: error,
      selectedSlotId: selectedSlotId ?? this.selectedSlotId,
    );
  }

  FrameSlot? get selectedSlot => selectedSlotId != null
      ? slots.firstWhere((s) => s.id == selectedSlotId)
      : null;
}

class FrameSlotListNotifier extends StateNotifier<FrameSlotListState> {
  final EditorService _service;
  final String projectId;

  FrameSlotListNotifier(this._service, this.projectId)
      : super(const FrameSlotListState());

  Future<void> load() async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final slots = await _service.getFrameSlots(projectId);
      state = state.copyWith(
        slots: slots..sort((a, b) => a.zIndex.compareTo(b.zIndex)),
        isLoading: false,
      );
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> createSlot(FrameSlot slot) async {
    try {
      await _service.createFrameSlot(projectId, slot);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> updateSlot(String slotId, FrameSlot slot) async {
    try {
      await _service.updateFrameSlot(projectId, slotId, slot);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> deleteSlot(String slotId) async {
    try {
      await _service.deleteFrameSlot(projectId, slotId);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> updatePosition(String slotId, FramePosition position) async {
    try {
      await _service.updateFrameSlotPosition(projectId, slotId, position);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> updateSize(String slotId, FrameSize size) async {
    try {
      await _service.updateFrameSlotSize(projectId, slotId, size);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> updateZIndex(String slotId, int zIndex) async {
    try {
      await _service.updateFrameSlotZIndex(projectId, slotId, zIndex);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> batchUpdateZIndex(Map<String, int> slotZIndexMap) async {
    try {
      await _service.batchUpdateFrameSlotZIndex(projectId, slotZIndexMap);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  void selectSlot(String? slotId) {
    state = state.copyWith(selectedSlotId: slotId);
  }
}

final frameSlotListProvider = StateNotifierProvider.family<
    FrameSlotListNotifier, FrameSlotListState, String>((ref, projectId) {
  final service = ref.watch(editorServiceProvider);
  return FrameSlotListNotifier(service, projectId);
});

// ========== 画中画状态管理 ==========

class PipState {
  final PictureInPictureConfig? config;
  final bool isLoading;
  final String? error;

  const PipState({
    this.config,
    this.isLoading = false,
    this.error,
  });

  PipState copyWith({
    PictureInPictureConfig? config,
    bool? isLoading,
    String? error,
  }) {
    return PipState(
      config: config ?? this.config,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

class PipNotifier extends StateNotifier<PipState> {
  final EditorService _service;
  final String projectId;

  PipNotifier(this._service, this.projectId) : super(const PipState());

  Future<void> load() async {
    state = state.copyWith(isLoading: true, error: null);
    try {
      final config = await _service.getPipConfig(projectId);
      state = state.copyWith(config: config, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> updateConfig(PictureInPictureConfig config) async {
    try {
      final updated = await _service.updatePipConfig(projectId, config);
      state = state.copyWith(config: updated);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> toggle(bool enabled) async {
    try {
      final config = await _service.togglePip(projectId, enabled);
      state = state.copyWith(config: config);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }
}

final pipProvider = StateNotifierProvider.family<PipNotifier, PipState, String>(
    (ref, projectId) {
  final service = ref.watch(editorServiceProvider);
  return PipNotifier(service, projectId);
});
