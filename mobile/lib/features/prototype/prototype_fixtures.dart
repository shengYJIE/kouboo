import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../projects/project_provider.dart';
import '../projects/models/project.dart';
import '../assets/asset_service.dart';
import '../imports/import_service.dart';
import 'prototype_state.dart';
import 'speech_segments.dart';

final prototypePreviewModeProvider = Provider<bool>((_) => false);

final prototypeStoreProvider =
    StateNotifierProvider<PrototypeStore, PrototypeState>((ref) {
  final previewMode = ref.watch(prototypePreviewModeProvider);
  return PrototypeStore(
    initialState: previewMode ? demoPrototypeState() : emptyPrototypeState(),
    remoteCoordinatorLoader: previewMode
        ? null
        : () => RemoteCoordinator(
              ref.read(projectServiceProvider),
              ref.read(assetServiceProvider),
              ref.read(importServiceProvider),
            ),
  );
}, dependencies: [prototypePreviewModeProvider]);

PrototypeState emptyPrototypeState() {
  return PrototypeState(
    draft: const PrototypeDraft(
      title: '新建口播视频',
      script: '',
      avatarId: null,
      voiceId: null,
      speed: 1,
      volume: 0.8,
      scenes: [],
      speechSegments: [],
      subtitle: PrototypeSubtitle(
        enabled: true,
        template: 'simple_white',
        fontSize: 72,
        colorValue: 0xFFFFFFFF,
        position: 'bottom',
      ),
      cover: PrototypeCover(
        mode: '自动截帧',
        title: '新建口播视频',
        assetId: null,
        enabled: true,
      ),
    ),
    assets: const [],
    rewritePreview: null,
    generation: const PrototypeGeneration(
      status: GenerationStatus.idle,
      progress: 0,
      stage: '等待生成',
    ),
    selectedTab: 0,
    remoteMode: true,
  );
}

List<PrototypeAsset> demoAssets() {
  return const [
    PrototypeAsset(
      id: 'avatar-a',
      name: '林汐',
      kind: PrototypeAssetKind.avatar,
      description: '亲和自然 · 商务休闲',
    ),
    PrototypeAsset(
      id: 'avatar-b',
      name: '人物 B',
      kind: PrototypeAssetKind.avatar,
      description: '沉稳专业 · 知识讲解',
    ),
    PrototypeAsset(
      id: 'avatar-local',
      name: '现场拍摄数字人',
      kind: PrototypeAssetKind.avatar,
      description: '本地离线演示素材',
    ),
    PrototypeAsset(
      id: 'voice-a',
      name: '清澈女声',
      kind: PrototypeAssetKind.voice,
      description: '自然 · 温暖 · 普通话',
    ),
    PrototypeAsset(
      id: 'voice-b',
      name: '磁性男声',
      kind: PrototypeAssetKind.voice,
      description: '沉稳 · 有力 · 普通话',
    ),
    PrototypeAsset(
      id: 'voice-local',
      name: '现场录音声音',
      kind: PrototypeAssetKind.voice,
      description: '本地离线演示素材',
    ),
    PrototypeAsset(
      id: 'image-city',
      name: '城市晨光',
      kind: PrototypeAssetKind.image,
      description: '竖版 1080 × 1920',
    ),
    PrototypeAsset(
      id: 'video-office',
      name: '创意办公',
      kind: PrototypeAssetKind.video,
      description: '12 秒 · 竖版视频',
    ),
  ];
}

PrototypeState demoPrototypeState() {
  return PrototypeState(
    draft: PrototypeDraft(
      title: '夏日新品口播',
      script: '这个夏天，让日常多一点轻盈。全新系列从真实生活出发，'
          '用舒适材质和简洁设计，陪你自在开启每一天。',
      avatarId: 'avatar-a',
      voiceId: 'voice-a',
      speed: 1,
      volume: 0.8,
      scenes: [
        PrototypeScene(
          id: 'scene-1',
          title: '开场',
          assetId: 'image-city',
          mode: PrototypeSceneMode.fullScreen,
          position: '居中',
          startSeconds: 0,
          endSeconds: 8,
          scriptSegment: '这个夏天，让日常多一点轻盈。',
        ),
        PrototypeScene(
          id: 'scene-2',
          title: '卖点展示',
          assetId: 'video-office',
          mode: PrototypeSceneMode.pip,
          position: '右下',
          startSeconds: 8,
          endSeconds: 20,
          scriptSegment: '全新系列从真实生活出发，用舒适材质和简洁设计，陪你开启每一天。',
        ),
      ],
      speechSegments: splitSpeechSegments(
        '这个夏天，让日常多一点轻盈。全新系列从真实生活出发，用舒适材质和简洁设计，陪你自在开启每一天。',
      ),
      subtitle: PrototypeSubtitle(
        enabled: true,
        template: 'simple_white',
        fontSize: 72,
        colorValue: 0xFFFFFFFF,
        position: 'bottom',
      ),
      cover: PrototypeCover(
        mode: '自动截帧',
        title: '夏日新品口播',
        assetId: null,
        enabled: true,
      ),
    ),
    assets: demoAssets(),
    rewritePreview: null,
    generation: const PrototypeGeneration(
      status: GenerationStatus.idle,
      progress: 0,
      stage: '等待生成',
    ),
    selectedTab: 0,
  );
}

List<PrototypeProjectSummary> demoProjects() {
  return [
    PrototypeProjectSummary(
      title: '夏日新品口播',
      status: ProjectStatus.draft,
      updatedAt: DateTime(2026, 8, 13),
    ),
    PrototypeProjectSummary(
      title: '品牌故事短片',
      status: ProjectStatus.processing,
      progress: 63,
      updatedAt: DateTime(2026, 8, 12),
    ),
    PrototypeProjectSummary(
      title: '门店活动预告',
      status: ProjectStatus.completed,
      updatedAt: DateTime(2026, 8, 11),
    ),
    PrototypeProjectSummary(
      title: '课程介绍',
      status: ProjectStatus.failed,
      updatedAt: DateTime(2026, 8, 7),
    ),
  ];
}
