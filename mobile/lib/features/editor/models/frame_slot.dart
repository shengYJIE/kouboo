// 画面槽
class FrameSlot {
  final String id;
  final String projectId;
  final String name;
  final FrameSlotType type;
  final FramePosition position;
  final FrameSize size;
  final int zIndex;
  final String? materialId; // 素材ID
  final TimeRange timeRange;
  final FrameAnimation? animation;

  const FrameSlot({
    required this.id,
    required this.projectId,
    required this.name,
    required this.type,
    required this.position,
    required this.size,
    required this.zIndex,
    this.materialId,
    required this.timeRange,
    this.animation,
  });

  factory FrameSlot.fromJson(Map<String, dynamic> json) {
    return FrameSlot(
      id: json['id'] as String,
      projectId: json['project_id'] as String,
      name: json['name'] as String,
      type: FrameSlotType.values.firstWhere(
        (e) => e.name == json['type'],
        orElse: () => FrameSlotType.image,
      ),
      position:
          FramePosition.fromJson(json['position'] as Map<String, dynamic>),
      size: FrameSize.fromJson(json['size'] as Map<String, dynamic>),
      zIndex: json['z_index'] as int,
      materialId: json['material_id'] as String?,
      timeRange: TimeRange.fromJson(json['time_range'] as Map<String, dynamic>),
      animation: json['animation'] != null
          ? FrameAnimation.fromJson(json['animation'] as Map<String, dynamic>)
          : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'project_id': projectId,
      'name': name,
      'type': type.name,
      'position': position.toJson(),
      'size': size.toJson(),
      'z_index': zIndex,
      'material_id': materialId,
      'time_range': timeRange.toJson(),
      'animation': animation?.toJson(),
    };
  }
}

enum FrameSlotType {
  image, // 图片
  video, // 视频
}

// 位置（归一化坐标 0-1）
class FramePosition {
  final double x;
  final double y;

  const FramePosition({
    required this.x,
    required this.y,
  });

  factory FramePosition.fromJson(Map<String, dynamic> json) {
    return FramePosition(
      x: (json['x'] as num).toDouble(),
      y: (json['y'] as num).toDouble(),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'x': x,
      'y': y,
    };
  }

  FramePosition copyWith({double? x, double? y}) {
    return FramePosition(
      x: x ?? this.x,
      y: y ?? this.y,
    );
  }
}

// 尺寸（归一化 0-1）
class FrameSize {
  final double width;
  final double height;

  const FrameSize({
    required this.width,
    required this.height,
  });

  factory FrameSize.fromJson(Map<String, dynamic> json) {
    return FrameSize(
      width: (json['width'] as num).toDouble(),
      height: (json['height'] as num).toDouble(),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'width': width,
      'height': height,
    };
  }

  FrameSize copyWith({double? width, double? height}) {
    return FrameSize(
      width: width ?? this.width,
      height: height ?? this.height,
    );
  }
}

// 时间范围（毫秒）
class TimeRange {
  final int startTime;
  final int endTime;

  const TimeRange({
    required this.startTime,
    required this.endTime,
  });

  factory TimeRange.fromJson(Map<String, dynamic> json) {
    return TimeRange(
      startTime: json['start_time'] as int,
      endTime: json['end_time'] as int,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'start_time': startTime,
      'end_time': endTime,
    };
  }

  int get duration => endTime - startTime;

  bool contains(int time) => time >= startTime && time <= endTime;

  bool overlaps(TimeRange other) {
    return startTime < other.endTime && endTime > other.startTime;
  }

  TimeRange copyWith({int? startTime, int? endTime}) {
    return TimeRange(
      startTime: startTime ?? this.startTime,
      endTime: endTime ?? this.endTime,
    );
  }
}

// 动画
class FrameAnimation {
  final AnimationType type;
  final int duration; // 毫秒
  final AnimationEasing easing;

  const FrameAnimation({
    required this.type,
    required this.duration,
    this.easing = AnimationEasing.easeInOut,
  });

  factory FrameAnimation.fromJson(Map<String, dynamic> json) {
    return FrameAnimation(
      type: AnimationType.values.firstWhere(
        (e) => e.name == json['type'],
        orElse: () => AnimationType.fadeIn,
      ),
      duration: json['duration'] as int,
      easing: AnimationEasing.values.firstWhere(
        (e) => e.name == json['easing'],
        orElse: () => AnimationEasing.easeInOut,
      ),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'type': type.name,
      'duration': duration,
      'easing': easing.name,
    };
  }
}

enum AnimationType {
  fadeIn, // 淡入
  fadeOut, // 淡出
  slideLeft, // 左滑
  slideRight, // 右滑
  slideUp, // 上滑
  slideDown, // 下滑
  zoomIn, // 放大
  zoomOut, // 缩小
}

enum AnimationEasing {
  linear, // 线性
  easeIn, // 先慢后快
  easeOut, // 先快后慢
  easeInOut, // 两端慢中间快
}

// 画中画配置
class PictureInPictureConfig {
  final String id;
  final String projectId;
  final bool enabled;
  final PipPosition position;
  final double scale; // 0-1
  final double opacity; // 0-1
  final bool rounded;
  final double borderWidth;
  final String? borderColor;

  const PictureInPictureConfig({
    required this.id,
    required this.projectId,
    required this.enabled,
    required this.position,
    required this.scale,
    required this.opacity,
    this.rounded = false,
    this.borderWidth = 0,
    this.borderColor,
  });

  factory PictureInPictureConfig.fromJson(Map<String, dynamic> json) {
    return PictureInPictureConfig(
      id: json['id'] as String,
      projectId: json['project_id'] as String,
      enabled: json['enabled'] as bool,
      position: PipPosition.values.firstWhere(
        (e) => e.name == json['position'],
        orElse: () => PipPosition.bottomRight,
      ),
      scale: (json['scale'] as num).toDouble(),
      opacity: (json['opacity'] as num).toDouble(),
      rounded: json['rounded'] as bool? ?? false,
      borderWidth: (json['border_width'] as num?)?.toDouble() ?? 0,
      borderColor: json['border_color'] as String?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'project_id': projectId,
      'enabled': enabled,
      'position': position.name,
      'scale': scale,
      'opacity': opacity,
      'rounded': rounded,
      'border_width': borderWidth,
      'border_color': borderColor,
    };
  }

  PictureInPictureConfig copyWith({
    String? id,
    String? projectId,
    bool? enabled,
    PipPosition? position,
    double? scale,
    double? opacity,
    bool? rounded,
    double? borderWidth,
    String? borderColor,
  }) {
    return PictureInPictureConfig(
      id: id ?? this.id,
      projectId: projectId ?? this.projectId,
      enabled: enabled ?? this.enabled,
      position: position ?? this.position,
      scale: scale ?? this.scale,
      opacity: opacity ?? this.opacity,
      rounded: rounded ?? this.rounded,
      borderWidth: borderWidth ?? this.borderWidth,
      borderColor: borderColor ?? this.borderColor,
    );
  }
}

enum PipPosition {
  topLeft, // 左上
  topRight, // 右上
  bottomLeft, // 左下
  bottomRight, // 右下
}
