/// 资源类型
enum AssetType {
  voice, // 声音
  avatar, // 数字人
  material, // 素材
}

enum AssetRole { source, voice, avatar, material, output }

/// 资源状态
enum AssetStatus {
  uploading, // 上传中
  processing, // 处理中
  ready, // 就绪
  failed, // 失败
}

/// 资源项
class Asset {
  final String id;
  final int? projectId;
  final bool isTemporary;
  final String name;
  final AssetType type;
  final AssetRole role;
  final AssetStatus status;
  final String? url;
  final String? thumbnailUrl;
  final int? librarySequence;
  final String mimeType;
  final int? fileSize;
  final int? duration; // 音频/视频时长（秒）
  final Map<String, dynamic>? metadata;
  final Map<String, dynamic>? validationResult;
  final String? voiceReferenceText;
  final String? errorMessage;
  final DateTime createdAt;
  final DateTime updatedAt;

  Asset({
    required this.id,
    this.projectId,
    this.isTemporary = false,
    required this.name,
    required this.type,
    this.role = AssetRole.material,
    required this.status,
    this.url,
    this.thumbnailUrl,
    this.librarySequence,
    this.mimeType = 'application/octet-stream',
    this.fileSize,
    this.duration,
    this.metadata,
    this.validationResult,
    this.voiceReferenceText,
    this.errorMessage,
    required this.createdAt,
    required this.updatedAt,
  });

  bool get isReady => status == AssetStatus.ready;
  bool get isFailed => status == AssetStatus.failed;
  bool get isProcessing =>
      status == AssetStatus.processing || status == AssetStatus.uploading;

  factory Asset.fromJson(Map<String, dynamic> json) {
    final backendType = (json['asset_type'] ?? json['type']).toString();
    final backendRole = (json['asset_role'] ?? '').toString();
    final backendStatus = (json['status'] ?? '').toString();
    final validationResult =
        json['validation_result'] as Map<String, dynamic>? ??
            json['validationResult'] as Map<String, dynamic>?;
    return Asset(
      id: json['id'].toString(),
      projectId: (json['project_id'] as num?)?.toInt(),
      isTemporary: json['is_temporary'] as bool? ?? false,
      name: (json['filename'] ?? json['name'] ?? '未命名资源').toString(),
      type: switch (backendRole) {
        'voice' => AssetType.voice,
        'avatar' => AssetType.avatar,
        _ => AssetType.material,
      },
      role: AssetRole.values.firstWhere(
        (role) => role.name == backendRole,
        orElse: () => switch (backendType) {
          'audio' => AssetRole.voice,
          'video' => AssetRole.avatar,
          _ => AssetRole.material,
        },
      ),
      status: switch (backendStatus) {
        'uploading' => AssetStatus.uploading,
        'processing' => AssetStatus.processing,
        'failed' => AssetStatus.failed,
        _ => AssetStatus.ready,
      },
      url: json['url'] as String?,
      thumbnailUrl:
          json['thumbnail_url'] as String? ?? json['thumbnailUrl'] as String?,
      librarySequence: (json['library_sequence'] as num?)?.toInt() ??
          (json['librarySequence'] as num?)?.toInt(),
      mimeType:
          (json['mime_type'] ?? json['mimeType'] ?? 'application/octet-stream')
              .toString(),
      fileSize: (json['size_bytes'] as num?)?.toInt() ??
          (json['fileSize'] as num?)?.toInt(),
      duration: (json['duration'] as num?)?.toInt(),
      metadata: json['metadata'] as Map<String, dynamic>?,
      validationResult: validationResult,
      voiceReferenceText: json['voice_reference_text'] as String? ??
          json['voiceReferenceText'] as String?,
      errorMessage: json['errorMessage'] as String? ??
          validationResult?['error_message'] as String?,
      createdAt: DateTime.parse(
        (json['created_at'] ?? json['createdAt']) as String,
      ),
      updatedAt: DateTime.parse(
        (json['updated_at'] ?? json['updatedAt']) as String,
      ),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      if (projectId != null) 'projectId': projectId,
      'isTemporary': isTemporary,
      'name': name,
      'type': type.name,
      'role': role.name,
      'status': status.name,
      if (url != null) 'url': url,
      if (thumbnailUrl != null) 'thumbnailUrl': thumbnailUrl,
      if (librarySequence != null) 'librarySequence': librarySequence,
      'mimeType': mimeType,
      if (fileSize != null) 'fileSize': fileSize,
      if (duration != null) 'duration': duration,
      if (metadata != null) 'metadata': metadata,
      if (validationResult != null) 'validationResult': validationResult,
      if (voiceReferenceText != null) 'voiceReferenceText': voiceReferenceText,
      if (errorMessage != null) 'errorMessage': errorMessage,
      'createdAt': createdAt.toIso8601String(),
      'updatedAt': updatedAt.toIso8601String(),
    };
  }

  Asset copyWith({
    String? name,
    AssetStatus? status,
    String? url,
    String? thumbnailUrl,
    int? librarySequence,
    String? mimeType,
    int? fileSize,
    int? duration,
    Map<String, dynamic>? metadata,
    Map<String, dynamic>? validationResult,
    String? voiceReferenceText,
    String? errorMessage,
    DateTime? updatedAt,
  }) {
    return Asset(
      id: id,
      projectId: projectId,
      isTemporary: isTemporary,
      name: name ?? this.name,
      type: type,
      role: role,
      status: status ?? this.status,
      url: url ?? this.url,
      thumbnailUrl: thumbnailUrl ?? this.thumbnailUrl,
      librarySequence: librarySequence ?? this.librarySequence,
      mimeType: mimeType ?? this.mimeType,
      fileSize: fileSize ?? this.fileSize,
      duration: duration ?? this.duration,
      metadata: metadata ?? this.metadata,
      validationResult: validationResult ?? this.validationResult,
      voiceReferenceText: voiceReferenceText ?? this.voiceReferenceText,
      errorMessage: errorMessage ?? this.errorMessage,
      createdAt: createdAt,
      updatedAt: updatedAt ?? DateTime.now(),
    );
  }
}

/// 资源列表响应
class AssetsResponse {
  final List<Asset> assets;
  final int total;
  final int page;
  final int pageSize;

  AssetsResponse({
    required this.assets,
    required this.total,
    required this.page,
    required this.pageSize,
  });

  bool get hasMore => (page * pageSize) < total;

  factory AssetsResponse.fromJson(Map<String, dynamic> json) {
    return AssetsResponse(
      assets: (json['assets'] as List)
          .map((item) => Asset.fromJson(item as Map<String, dynamic>))
          .toList(),
      total: json['total'] as int,
      page: json['page'] as int,
      pageSize: json['pageSize'] as int,
    );
  }

  factory AssetsResponse.fromList(List<dynamic> json) {
    final assets = json
        .map((item) => Asset.fromJson(item as Map<String, dynamic>))
        .toList();
    return AssetsResponse(
      assets: assets,
      total: assets.length,
      page: 1,
      pageSize: assets.length,
    );
  }
}

/// 资源上传请求
class AssetUploadRequest {
  final String fileName;
  final int fileSize;
  final AssetType type;
  final Map<String, dynamic>? metadata;

  AssetUploadRequest({
    required this.fileName,
    required this.fileSize,
    required this.type,
    this.metadata,
  });

  Map<String, dynamic> toJson() {
    return {
      'fileName': fileName,
      'fileSize': fileSize,
      'assetType': type.name,
      if (metadata != null) 'metadata': metadata,
    };
  }
}
