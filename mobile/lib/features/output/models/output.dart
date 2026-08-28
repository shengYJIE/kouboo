// 封面配置
class CoverConfig {
  final String? imageUrl;
  final String? videoUrl;
  final CoverType type;

  const CoverConfig({
    this.imageUrl,
    this.videoUrl,
    required this.type,
  });

  factory CoverConfig.fromJson(Map<String, dynamic> json) {
    return CoverConfig(
      type: CoverType.values.firstWhere(
        (e) => e.name == json['type'],
        orElse: () => CoverType.auto,
      ),
      imageUrl: json['image_url'] as String?,
      videoUrl: json['video_url'] as String?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'type': type.name,
      'image_url': imageUrl,
      'video_url': videoUrl,
    };
  }
}

enum CoverType {
  auto, // 自动截取
  custom, // 自定义图片
  video, // 视频封面
}

// 下载任务
class DownloadTask {
  final String id;
  final String projectId;
  final String videoUrl;
  final DownloadStatus status;
  final int progress; // 0-100
  final int fileSize; // 字节
  final int downloaded; // 已下载字节
  final String? localPath;
  final DateTime createdAt;
  final DateTime? completedAt;
  final String? errorMessage;

  const DownloadTask({
    required this.id,
    required this.projectId,
    required this.videoUrl,
    required this.status,
    required this.progress,
    required this.fileSize,
    required this.downloaded,
    this.localPath,
    required this.createdAt,
    this.completedAt,
    this.errorMessage,
  });

  factory DownloadTask.fromJson(Map<String, dynamic> json) {
    return DownloadTask(
      id: json['id'] as String,
      projectId: json['project_id'] as String,
      videoUrl: json['video_url'] as String,
      status: DownloadStatus.values.firstWhere(
        (e) => e.name == json['status'],
        orElse: () => DownloadStatus.pending,
      ),
      progress: json['progress'] as int,
      fileSize: json['file_size'] as int,
      downloaded: json['downloaded'] as int,
      localPath: json['local_path'] as String?,
      createdAt: DateTime.parse(json['created_at'] as String),
      completedAt: json['completed_at'] != null
          ? DateTime.parse(json['completed_at'] as String)
          : null,
      errorMessage: json['error_message'] as String?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'project_id': projectId,
      'video_url': videoUrl,
      'status': status.name,
      'progress': progress,
      'file_size': fileSize,
      'downloaded': downloaded,
      'local_path': localPath,
      'created_at': createdAt.toIso8601String(),
      'completed_at': completedAt?.toIso8601String(),
      'error_message': errorMessage,
    };
  }

  double get progressPercent =>
      fileSize > 0 ? (downloaded / fileSize) * 100 : 0.0;
}

enum DownloadStatus {
  pending, // 待下载
  downloading, // 下载中
  paused, // 已暂停
  completed, // 已完成
  failed, // 失败
}

// 分享配置
class ShareConfig {
  final String videoUrl;
  final String? title;
  final String? description;
  final String? coverUrl;
  final List<SharePlatform> platforms;

  const ShareConfig({
    required this.videoUrl,
    this.title,
    this.description,
    this.coverUrl,
    this.platforms = const [],
  });

  Map<String, dynamic> toJson() {
    return {
      'video_url': videoUrl,
      'title': title,
      'description': description,
      'cover_url': coverUrl,
      'platforms': platforms.map((e) => e.name).toList(),
    };
  }
}

enum SharePlatform {
  wechat, // 微信
  wechatMoments, // 朋友圈
  weibo, // 微博
  douyin, // 抖音
  kuaishou, // 快手
  bilibili, // B站
  xiaohongshu, // 小红书
  link, // 链接分享
}

// 导出配置
class ExportConfig {
  final ExportFormat format;
  final ExportQuality quality;
  final ExportResolution resolution;
  final int bitrate; // kbps
  final int fps;

  const ExportConfig({
    required this.format,
    required this.quality,
    required this.resolution,
    required this.bitrate,
    required this.fps,
  });

  Map<String, dynamic> toJson() {
    return {
      'format': format.name,
      'quality': quality.name,
      'resolution': resolution.name,
      'bitrate': bitrate,
      'fps': fps,
    };
  }

  factory ExportConfig.fromJson(Map<String, dynamic> json) {
    return ExportConfig(
      format: ExportFormat.values.firstWhere(
        (e) => e.name == json['format'],
        orElse: () => ExportFormat.mp4,
      ),
      quality: ExportQuality.values.firstWhere(
        (e) => e.name == json['quality'],
        orElse: () => ExportQuality.high,
      ),
      resolution: ExportResolution.values.firstWhere(
        (e) => e.name == json['resolution'],
        orElse: () => ExportResolution.hd1080p,
      ),
      bitrate: json['bitrate'] as int,
      fps: json['fps'] as int,
    );
  }
}

enum ExportFormat {
  mp4, // MP4
  mov, // MOV
  avi, // AVI
}

enum ExportQuality {
  low, // 低质量
  medium, // 中质量
  high, // 高质量
  ultra, // 超高质量
}

enum ExportResolution {
  sd480p, // 480p
  hd720p, // 720p
  hd1080p, // 1080p
  uhd4k, // 4K
}
