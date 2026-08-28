// 项目模型
import 'dart:convert';

double normalizeSubtitleFontSize(Object? value) {
  final parsed = value is num ? value.toDouble() : double.tryParse('$value');
  if (parsed == null || parsed < 56) return 72;
  return parsed.clamp(56, 120).toDouble();
}

class Project {
  final String id;
  final String name;
  final String? description;
  final String? coverUrl;
  final ProjectStatus status;
  final DateTime createdAt;
  final DateTime updatedAt;
  final ProjectConfig config;
  final List<ScriptSentence> sentences;
  final int configVersion;
  final int? outputAssetId;
  final int? taskProgress;
  final DateTime? outputExpiresAt;
  final Map<String, dynamic> rawConfig;

  const Project({
    required this.id,
    required this.name,
    this.description,
    this.coverUrl,
    required this.status,
    required this.createdAt,
    required this.updatedAt,
    required this.config,
    required this.sentences,
    this.configVersion = 1,
    this.outputAssetId,
    this.taskProgress,
    this.outputExpiresAt,
    this.rawConfig = const {},
  });

  factory Project.fromJson(Map<String, dynamic> json) {
    final rawConfig = switch (json['config_json']) {
      String value => jsonDecode(value) as Map<String, dynamic>,
      Map<String, dynamic> value => value,
      _ => (json['config'] as Map<String, dynamic>?) ?? <String, dynamic>{},
    };
    final title = (json['title'] ?? json['name'] ?? '未命名项目').toString();
    final taskStatus = json['task_status'] as String?;
    return Project(
      id: json['id'].toString(),
      name: title,
      description: json['description'] as String?,
      coverUrl: json['cover_url'] as String?,
      status: taskStatus == 'pending' || taskStatus == 'processing'
          ? ProjectStatus.processing
          : taskStatus == 'failed' || taskStatus == 'cancelled'
              ? ProjectStatus.failed
              : taskStatus == 'completed'
                  ? ProjectStatus.completed
                  : json['status'] is String
                      ? ProjectStatus.values.firstWhere(
                          (e) => e.name == json['status'],
                          orElse: () => ProjectStatus.draft,
                        )
                      : (json['output_asset_id'] == null
                          ? ProjectStatus.draft
                          : ProjectStatus.completed),
      createdAt: DateTime.parse(json['created_at'] as String),
      updatedAt: DateTime.parse(json['updated_at'] as String),
      config: ProjectConfig.fromJson(rawConfig),
      sentences: (json['sentences'] as List<dynamic>?)
              ?.map((e) => ScriptSentence.fromJson(e as Map<String, dynamic>))
              .toList() ??
          [],
      configVersion: (json['config_version'] as num?)?.toInt() ?? 1,
      outputAssetId: (json['output_asset_id'] as num?)?.toInt(),
      taskProgress: (json['task_progress'] as num?)?.toInt(),
      outputExpiresAt: json['output_expires_at'] == null
          ? null
          : DateTime.parse(json['output_expires_at'] as String),
      rawConfig: rawConfig,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'name': name,
      'description': description,
      'cover_url': coverUrl,
      'status': status.name,
      'created_at': createdAt.toIso8601String(),
      'updated_at': updatedAt.toIso8601String(),
      'config': config.toJson(),
      'sentences': sentences.map((e) => e.toJson()).toList(),
    };
  }
}

// 项目状态
enum ProjectStatus {
  draft, // 草稿
  processing, // 处理中
  completed, // 已完成
  failed, // 失败
}

// 项目配置
class ProjectConfig {
  final String? avatarId; // 数字人ID
  final String? voiceId; // 声音ID
  final BackgroundConfig? background; // 背景配置
  final SubtitleConfig? subtitle; // 字幕配置
  final List<FrameSlot> frameSlots; // 画面槽
  final PipConfig? pip; // 画中画配置

  const ProjectConfig({
    this.avatarId,
    this.voiceId,
    this.background,
    this.subtitle,
    this.frameSlots = const [],
    this.pip,
  });

  factory ProjectConfig.fromJson(Map<String, dynamic> json) {
    return ProjectConfig(
      avatarId: json['avatar_id']?.toString(),
      voiceId: json['voice_id']?.toString(),
      background: json['background'] != null
          ? BackgroundConfig.fromJson(
              json['background'] as Map<String, dynamic>)
          : null,
      subtitle: json['subtitle'] != null
          ? SubtitleConfig.fromJson(json['subtitle'] as Map<String, dynamic>)
          : null,
      frameSlots: (json['frame_slots'] as List<dynamic>?)
              ?.map((e) => FrameSlot.fromJson(e as Map<String, dynamic>))
              .toList() ??
          [],
      pip: json['pip'] != null
          ? PipConfig.fromJson(json['pip'] as Map<String, dynamic>)
          : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'avatar_id': avatarId,
      'voice_id': voiceId,
      'background': background?.toJson(),
      'subtitle': subtitle?.toJson(),
      'frame_slots': frameSlots.map((e) => e.toJson()).toList(),
      'pip': pip?.toJson(),
    };
  }
}

// 背景配置
class BackgroundConfig {
  final BackgroundType type;
  final String? color; // 纯色背景颜色
  final String? imageUrl; // 图片背景URL
  final String? videoUrl; // 视频背景URL

  const BackgroundConfig({
    required this.type,
    this.color,
    this.imageUrl,
    this.videoUrl,
  });

  factory BackgroundConfig.fromJson(Map<String, dynamic> json) {
    return BackgroundConfig(
      type: BackgroundType.values.firstWhere(
        (e) => e.name == json['type'],
        orElse: () => BackgroundType.color,
      ),
      color: json['color'] as String?,
      imageUrl: json['image_url'] as String?,
      videoUrl: json['video_url'] as String?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'type': type.name,
      'color': color,
      'image_url': imageUrl,
      'video_url': videoUrl,
    };
  }
}

enum BackgroundType {
  color, // 纯色
  image, // 图片
  video, // 视频
}

// 字幕配置
class SubtitleConfig {
  final bool enabled;
  final String? fontFamily;
  final double fontSize;
  final String fontColor;
  final String? backgroundColor;
  final SubtitlePosition position;
  final double opacity;

  const SubtitleConfig({
    required this.enabled,
    this.fontFamily,
    required this.fontSize,
    required this.fontColor,
    this.backgroundColor,
    required this.position,
    required this.opacity,
  });

  factory SubtitleConfig.fromJson(Map<String, dynamic> json) {
    final colorValue = json['color_value'];
    return SubtitleConfig(
      enabled: json['enabled'] as bool? ?? true,
      fontFamily: json['font_family'] as String?,
      fontSize: normalizeSubtitleFontSize(json['font_size']),
      fontColor: json['font_color']?.toString() ??
          (colorValue is num
              ? '#${colorValue.toInt().toRadixString(16).padLeft(8, '0').toUpperCase()}'
              : '#FFFFFFFF'),
      backgroundColor: json['background_color'] as String?,
      position: SubtitlePosition.values.firstWhere(
        (e) => e.name == json['position'],
        orElse: () => SubtitlePosition.bottom,
      ),
      opacity: (json['opacity'] as num?)?.toDouble() ?? 1,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'enabled': enabled,
      'font_family': fontFamily,
      'font_size': fontSize,
      'font_color': fontColor,
      'background_color': backgroundColor,
      'position': position.name,
      'opacity': opacity,
    };
  }
}

enum SubtitlePosition {
  top, // 顶部
  middle, // 中部
  bottom, // 底部
}

// 画面槽
class FrameSlot {
  final String id;
  final String name;
  final FrameSlotType type;
  final double x; // 归一化坐标 0-1
  final double y;
  final double width;
  final double height;
  final int zIndex;
  final String? materialId; // 素材ID
  final int startTime; // 开始时间（毫秒）
  final int endTime; // 结束时间（毫秒）

  const FrameSlot({
    required this.id,
    required this.name,
    required this.type,
    required this.x,
    required this.y,
    required this.width,
    required this.height,
    required this.zIndex,
    this.materialId,
    required this.startTime,
    required this.endTime,
  });

  factory FrameSlot.fromJson(Map<String, dynamic> json) {
    return FrameSlot(
      id: json['id'] as String,
      name: json['name'] as String,
      type: FrameSlotType.values.firstWhere(
        (e) => e.name == json['type'],
        orElse: () => FrameSlotType.image,
      ),
      x: (json['x'] as num).toDouble(),
      y: (json['y'] as num).toDouble(),
      width: (json['width'] as num).toDouble(),
      height: (json['height'] as num).toDouble(),
      zIndex: json['z_index'] as int,
      materialId: json['material_id'] as String?,
      startTime: json['start_time'] as int,
      endTime: json['end_time'] as int,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'name': name,
      'type': type.name,
      'x': x,
      'y': y,
      'width': width,
      'height': height,
      'z_index': zIndex,
      'material_id': materialId,
      'start_time': startTime,
      'end_time': endTime,
    };
  }
}

enum FrameSlotType {
  image, // 图片
  video, // 视频
}

// 画中画配置
class PipConfig {
  final bool enabled;
  final PipPosition position;
  final double scale; // 缩放比例 0-1
  final double opacity;

  const PipConfig({
    required this.enabled,
    required this.position,
    required this.scale,
    required this.opacity,
  });

  factory PipConfig.fromJson(Map<String, dynamic> json) {
    return PipConfig(
      enabled: json['enabled'] as bool,
      position: PipPosition.values.firstWhere(
        (e) => e.name == json['position'],
        orElse: () => PipPosition.bottomRight,
      ),
      scale: (json['scale'] as num).toDouble(),
      opacity: (json['opacity'] as num).toDouble(),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'enabled': enabled,
      'position': position.name,
      'scale': scale,
      'opacity': opacity,
    };
  }
}

enum PipPosition {
  topLeft, // 左上
  topRight, // 右上
  bottomLeft, // 左下
  bottomRight, // 右下
}

// 文案句子
class ScriptSentence {
  final String emotion;
  final String id;
  final int index; // 句子序号
  final String text; // 原始文本
  final String? rewrittenText; // 改写后的文本
  final int? duration; // 时长（毫秒）
  final String? audioUrl; // 音频URL
  final SentenceStatus status;

  const ScriptSentence({
    this.emotion = 'neutral',
    required this.id,
    required this.index,
    required this.text,
    this.rewrittenText,
    this.duration,
    this.audioUrl,
    required this.status,
  });

  factory ScriptSentence.fromJson(Map<String, dynamic> json) {
    return ScriptSentence(
      id: json['id'].toString(),
      index: (json['position'] ?? json['index'] ?? 0) as int,
      text: json['text'] as String,
      emotion: json['emotion'] as String? ?? 'neutral',
      rewrittenText: json['rewritten_text'] as String?,
      duration: json['duration'] as int?,
      audioUrl: json['audio_url'] as String?,
      status: SentenceStatus.values.firstWhere(
        (e) => e.name == json['status'],
        orElse: () => SentenceStatus.pending,
      ),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'index': index,
      'text': text,
      'emotion': emotion,
      'rewritten_text': rewrittenText,
      'duration': duration,
      'audio_url': audioUrl,
      'status': status.name,
    };
  }
}

enum SentenceStatus {
  pending, // 待处理
  processing, // 处理中
  completed, // 已完成
  failed, // 失败
}

// 项目列表响应
class ProjectsResponse {
  final List<Project> items;
  final int total;
  final int page;
  final int pageSize;

  const ProjectsResponse({
    required this.items,
    required this.total,
    required this.page,
    required this.pageSize,
  });

  factory ProjectsResponse.fromList(List<dynamic> json) {
    final items =
        json.map((e) => Project.fromJson(e as Map<String, dynamic>)).toList();
    return ProjectsResponse(
      items: items,
      total: items.length,
      page: 1,
      pageSize: items.length,
    );
  }

  factory ProjectsResponse.fromJson(Map<String, dynamic> json) {
    return ProjectsResponse(
      items: (json['items'] as List<dynamic>)
          .map((e) => Project.fromJson(e as Map<String, dynamic>))
          .toList(),
      total: json['total'] as int,
      page: json['page'] as int,
      pageSize: json['page_size'] as int,
    );
  }
}

// 创建项目请求
class CreateProjectRequest {
  final String name;
  final String? description;
  final String? coverUrl;
  final String configJson;

  const CreateProjectRequest({
    required this.name,
    this.description,
    this.coverUrl,
    this.configJson = '{}',
  });

  Map<String, dynamic> toJson() {
    return {
      'title': name,
      'config_json': configJson,
    };
  }
}

// 更新项目配置请求
class UpdateProjectConfigRequest {
  final String? avatarId;
  final String? voiceId;
  final BackgroundConfig? background;
  final SubtitleConfig? subtitle;
  final List<FrameSlot>? frameSlots;
  final PipConfig? pip;

  const UpdateProjectConfigRequest({
    this.avatarId,
    this.voiceId,
    this.background,
    this.subtitle,
    this.frameSlots,
    this.pip,
  });

  Map<String, dynamic> toJson() {
    return {
      if (avatarId != null) 'avatar_id': avatarId,
      if (voiceId != null) 'voice_id': voiceId,
      if (background != null) 'background': background!.toJson(),
      if (subtitle != null) 'subtitle': subtitle!.toJson(),
      if (frameSlots != null)
        'frame_slots': frameSlots!.map((e) => e.toJson()).toList(),
      if (pip != null) 'pip': pip!.toJson(),
    };
  }
}

// AI改写请求
class CopywritingBrief {
  final String template;
  final int maxLength;
  final String productName;
  final String? sellingPoints;
  final String? targetAudience;
  final String? promotion;
  final String? personaStyle;

  const CopywritingBrief({
    required this.template,
    required this.maxLength,
    required this.productName,
    this.sellingPoints,
    this.targetAudience,
    this.promotion,
    this.personaStyle,
  });

  Map<String, dynamic> toJson() => {
        'template': template,
        'max_length': maxLength,
        'product_name': productName,
        if (sellingPoints != null) 'selling_points': sellingPoints,
        if (targetAudience != null) 'target_audience': targetAudience,
        if (promotion != null) 'promotion': promotion,
        if (personaStyle != null) 'persona_style': personaStyle,
      };
}

class CopywritingResponse {
  final String generatedText;
  final double confidence;

  const CopywritingResponse({
    required this.generatedText,
    required this.confidence,
  });

  factory CopywritingResponse.fromJson(Map<String, dynamic> json) {
    final text = json['generated_text']?.toString().trim() ?? '';
    if (text.isEmpty) throw StateError('AI 文案结果为空');
    return CopywritingResponse(
      generatedText: text,
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0,
    );
  }
}

class RewriteRequest {
  final String text;
  final RewriteStyle style;
  final int? maxLength;

  const RewriteRequest({
    required this.text,
    required this.style,
    this.maxLength,
  });

  Map<String, dynamic> toJson() {
    return {
      'text': text,
      'style_prompt': switch (style) {
        RewriteStyle.professional => '专业清晰',
        RewriteStyle.casual => '自然口语',
        RewriteStyle.humorous => '幽默轻松',
        RewriteStyle.formal => '正式稳重',
      },
    };
  }
}

enum RewriteStyle {
  professional, // 专业
  casual, // 轻松
  humorous, // 幽默
  formal, // 正式
}

// AI改写响应
class RewriteResponse {
  final String original;
  final String rewritten;
  final List<String> alternatives;

  const RewriteResponse({
    required this.original,
    required this.rewritten,
    required this.alternatives,
  });

  factory RewriteResponse.fromJson(Map<String, dynamic> json) {
    return RewriteResponse(
      original: json['original'] as String,
      rewritten: json['rewritten'] as String,
      alternatives: (json['alternatives'] as List<dynamic>)
          .map((e) => e as String)
          .toList(),
    );
  }
}
