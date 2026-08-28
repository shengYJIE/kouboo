// 字幕样式
class SubtitleStyle {
  final String? fontFamily;
  final double fontSize;
  final String fontColor;
  final String? backgroundColor;
  final double opacity;
  final SubtitlePosition position;
  final bool bold;
  final bool italic;
  final bool shadow;

  const SubtitleStyle({
    this.fontFamily,
    required this.fontSize,
    required this.fontColor,
    this.backgroundColor,
    required this.opacity,
    required this.position,
    this.bold = false,
    this.italic = false,
    this.shadow = false,
  });

  factory SubtitleStyle.fromJson(Map<String, dynamic> json) {
    return SubtitleStyle(
      fontFamily: json['font_family'] as String?,
      fontSize: (json['font_size'] as num).toDouble(),
      fontColor: json['font_color'] as String,
      backgroundColor: json['background_color'] as String?,
      opacity: (json['opacity'] as num).toDouble(),
      position: SubtitlePosition.values.firstWhere(
        (e) => e.name == json['position'],
        orElse: () => SubtitlePosition.bottom,
      ),
      bold: json['bold'] as bool? ?? false,
      italic: json['italic'] as bool? ?? false,
      shadow: json['shadow'] as bool? ?? false,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'font_family': fontFamily,
      'font_size': fontSize,
      'font_color': fontColor,
      'background_color': backgroundColor,
      'opacity': opacity,
      'position': position.name,
      'bold': bold,
      'italic': italic,
      'shadow': shadow,
    };
  }

  SubtitleStyle copyWith({
    String? fontFamily,
    double? fontSize,
    String? fontColor,
    String? backgroundColor,
    double? opacity,
    SubtitlePosition? position,
    bool? bold,
    bool? italic,
    bool? shadow,
  }) {
    return SubtitleStyle(
      fontFamily: fontFamily ?? this.fontFamily,
      fontSize: fontSize ?? this.fontSize,
      fontColor: fontColor ?? this.fontColor,
      backgroundColor: backgroundColor ?? this.backgroundColor,
      opacity: opacity ?? this.opacity,
      position: position ?? this.position,
      bold: bold ?? this.bold,
      italic: italic ?? this.italic,
      shadow: shadow ?? this.shadow,
    );
  }
}

enum SubtitlePosition {
  top, // 顶部
  middle, // 中部
  bottom, // 底部
}

// 字幕条目
class SubtitleEntry {
  final String id;
  final int startTime; // 毫秒
  final int endTime; // 毫秒
  final String text;

  const SubtitleEntry({
    required this.id,
    required this.startTime,
    required this.endTime,
    required this.text,
  });

  factory SubtitleEntry.fromJson(Map<String, dynamic> json) {
    return SubtitleEntry(
      id: json['id'] as String,
      startTime: json['start_time'] as int,
      endTime: json['end_time'] as int,
      text: json['text'] as String,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'start_time': startTime,
      'end_time': endTime,
      'text': text,
    };
  }

  int get duration => endTime - startTime;

  SubtitleEntry copyWith({
    String? id,
    int? startTime,
    int? endTime,
    String? text,
  }) {
    return SubtitleEntry(
      id: id ?? this.id,
      startTime: startTime ?? this.startTime,
      endTime: endTime ?? this.endTime,
      text: text ?? this.text,
    );
  }
}

// 字幕轨道
class SubtitleTrack {
  final String id;
  final String projectId;
  final bool enabled;
  final SubtitleStyle style;
  final List<SubtitleEntry> entries;

  const SubtitleTrack({
    required this.id,
    required this.projectId,
    required this.enabled,
    required this.style,
    required this.entries,
  });

  factory SubtitleTrack.fromJson(Map<String, dynamic> json) {
    return SubtitleTrack(
      id: json['id'] as String,
      projectId: json['project_id'] as String,
      enabled: json['enabled'] as bool,
      style: SubtitleStyle.fromJson(json['style'] as Map<String, dynamic>),
      entries: (json['entries'] as List<dynamic>)
          .map((e) => SubtitleEntry.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'project_id': projectId,
      'enabled': enabled,
      'style': style.toJson(),
      'entries': entries.map((e) => e.toJson()).toList(),
    };
  }
}
