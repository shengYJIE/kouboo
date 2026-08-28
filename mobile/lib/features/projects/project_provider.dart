import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/api/api_client.dart';
import 'models/project.dart';
import 'project_service.dart';

// Service provider
final projectServiceProvider = Provider<ProjectService>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return ProjectService(apiClient);
});

// 项目列表状态
class ProjectListState {
  final List<Project> projects;
  final bool isLoading;
  final String? error;
  final bool hasMore;
  final int currentPage;

  const ProjectListState({
    this.projects = const [],
    this.isLoading = false,
    this.error,
    this.hasMore = true,
    this.currentPage = 1,
  });

  ProjectListState copyWith({
    List<Project>? projects,
    bool? isLoading,
    String? error,
    bool? hasMore,
    int? currentPage,
  }) {
    return ProjectListState(
      projects: projects ?? this.projects,
      isLoading: isLoading ?? this.isLoading,
      error: error,
      hasMore: hasMore ?? this.hasMore,
      currentPage: currentPage ?? this.currentPage,
    );
  }
}

// 项目列表 Notifier
class ProjectListNotifier extends StateNotifier<ProjectListState> {
  final ProjectService _service;
  ProjectStatus? _statusFilter;

  ProjectListNotifier(this._service) : super(const ProjectListState());

  Future<void> loadProjects(
      {ProjectStatus? status, bool refresh = false}) async {
    if (refresh) {
      state = const ProjectListState(isLoading: true);
      _statusFilter = status;
    } else if (state.isLoading || !state.hasMore) {
      return;
    } else {
      state = state.copyWith(isLoading: true, error: null);
    }

    try {
      final page = refresh ? 1 : state.currentPage;
      final response = await _service.getProjects(
        status: status ?? _statusFilter,
        page: page,
        pageSize: 20,
      );

      final newProjects =
          refresh ? response.items : [...state.projects, ...response.items];

      state = state.copyWith(
        projects: newProjects,
        isLoading: false,
        hasMore: response.items.length >= 20,
        currentPage: page + 1,
      );
    } catch (e) {
      state = state.copyWith(
        isLoading: false,
        error: e.toString(),
      );
    }
  }

  Future<void> refresh() => loadProjects(refresh: true);

  Future<void> loadMore() => loadProjects();

  void updateProject(Project project) {
    final index = state.projects.indexWhere((p) => p.id == project.id);
    if (index != -1) {
      final updated = [...state.projects];
      updated[index] = project;
      state = state.copyWith(projects: updated);
    }
  }

  void removeProject(String projectId) {
    state = state.copyWith(
      projects: state.projects.where((p) => p.id != projectId).toList(),
    );
  }
}

final projectListProvider =
    StateNotifierProvider<ProjectListNotifier, ProjectListState>((ref) {
  final service = ref.watch(projectServiceProvider);
  return ProjectListNotifier(service);
});

// 项目详情状态
class ProjectDetailState {
  final Project? project;
  final bool isLoading;
  final String? error;

  const ProjectDetailState({
    this.project,
    this.isLoading = false,
    this.error,
  });

  ProjectDetailState copyWith({
    Project? project,
    bool? isLoading,
    String? error,
  }) {
    return ProjectDetailState(
      project: project ?? this.project,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

// 项目详情 Notifier
class ProjectDetailNotifier extends StateNotifier<ProjectDetailState> {
  final ProjectService _service;
  final String projectId;

  ProjectDetailNotifier(this._service, this.projectId)
      : super(const ProjectDetailState());

  Future<void> load() async {
    state = state.copyWith(isLoading: true, error: null);

    try {
      final project = await _service.getProject(projectId);
      state = state.copyWith(project: project, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> updateConfig(UpdateProjectConfigRequest request) async {
    try {
      final updated = await _service.updateProjectConfig(projectId, request);
      state = state.copyWith(project: updated);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> addSentence(String text, int index) async {
    try {
      await _service.addSentence(projectId, text, index);
      await load(); // Reload to get updated sentences
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> updateSentence(
    String sentenceId,
    Map<String, dynamic> updates,
  ) async {
    try {
      await _service.updateSentence(projectId, sentenceId, updates);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> deleteSentence(String sentenceId) async {
    try {
      await _service.deleteSentence(projectId, sentenceId);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> reorderSentences(List<String> sentenceIds) async {
    try {
      await _service.reorderSentences(projectId, sentenceIds);
      await load();
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }
}

final projectDetailProvider = StateNotifierProvider.family<
    ProjectDetailNotifier, ProjectDetailState, String>((ref, projectId) {
  final service = ref.watch(projectServiceProvider);
  return ProjectDetailNotifier(service, projectId);
});

// AI改写状态
class RewriteState {
  final bool isLoading;
  final RewriteResponse? response;
  final String? error;

  const RewriteState({
    this.isLoading = false,
    this.response,
    this.error,
  });

  RewriteState copyWith({
    bool? isLoading,
    RewriteResponse? response,
    String? error,
  }) {
    return RewriteState(
      isLoading: isLoading ?? this.isLoading,
      response: response ?? this.response,
      error: error,
    );
  }
}

// AI改写 Notifier
class RewriteNotifier extends StateNotifier<RewriteState> {
  final ProjectService _service;

  RewriteNotifier(this._service) : super(const RewriteState());

  Future<void> rewrite(String projectId, String text, RewriteStyle style,
      {int? maxLength}) async {
    state = state.copyWith(isLoading: true, error: null);

    try {
      final request = RewriteRequest(
        text: text,
        style: style,
        maxLength: maxLength,
      );
      final taskId = await _service.rewriteProject(projectId, request);
      final response = await _service.pollRewriteTask(taskId);
      state = state.copyWith(response: response, isLoading: false);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  void clear() {
    state = const RewriteState();
  }
}

final rewriteProvider =
    StateNotifierProvider<RewriteNotifier, RewriteState>((ref) {
  final service = ref.watch(projectServiceProvider);
  return RewriteNotifier(service);
});

// 生成任务状态
class GenerationState {
  final GenerationTask? task;
  final bool isLoading;
  final String? error;

  const GenerationState({
    this.task,
    this.isLoading = false,
    this.error,
  });

  GenerationState copyWith({
    GenerationTask? task,
    bool? isLoading,
    String? error,
  }) {
    return GenerationState(
      task: task ?? this.task,
      isLoading: isLoading ?? this.isLoading,
      error: error,
    );
  }
}

// 生成任务 Notifier
class GenerationNotifier extends StateNotifier<GenerationState> {
  final ProjectService _service;
  final String projectId;

  GenerationNotifier(this._service, this.projectId)
      : super(const GenerationState());

  Future<void> generate(ProjectGenerateRequest request) async {
    state = state.copyWith(isLoading: true, error: null);

    try {
      final taskId = await _service.generateVideo(projectId, request);
      final task = await _service.getGenerationTask(taskId);
      state = state.copyWith(task: task, isLoading: false);

      // Start polling
      _pollTask(taskId);
    } catch (e) {
      state = state.copyWith(isLoading: false, error: e.toString());
    }
  }

  Future<void> _pollTask(int taskId) async {
    try {
      final task = await _service.pollGenerationTask(taskId);
      state = state.copyWith(task: task);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }

  Future<void> checkStatus(int taskId) async {
    try {
      final task = await _service.getGenerationTask(taskId);
      state = state.copyWith(task: task);
    } catch (e) {
      state = state.copyWith(error: e.toString());
    }
  }
}

final generationProvider =
    StateNotifierProvider.family<GenerationNotifier, GenerationState, String>(
        (ref, projectId) {
  final service = ref.watch(projectServiceProvider);
  return GenerationNotifier(service, projectId);
});
