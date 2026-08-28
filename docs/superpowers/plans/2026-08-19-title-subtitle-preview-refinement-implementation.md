# Kouboo 标题与动态字幕预览完善 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让标题与字幕编辑页稳定使用当前数字人视频第一帧，提供所见即所得的标题编辑、12 色完整调色和六款可直接比较的循环动态字幕模板，同时保持既有生成契约不变。

**Architecture:** 保留现有 `PrototypeStore`、`PrototypeTextStylePage`、`CoverTitlePreview`、`DynamicSubtitlePreview` 和 HSV 调色器。资源层只增加按 ID 刷新单个资源的最小路径；页面以当前 `draft.avatarId` 为唯一身份源，使用请求序号阻止旧异步结果覆盖新数字人，并把同一个 `ImageProvider` 传给主预览和六张模板卡。所有动画继续由 `DynamicSubtitlePreview` 的单一实现驱动，不新增播放器、状态管理框架或第三方调色依赖。

**Tech Stack:** Flutter 3 / Dart 3、Material、Riverpod、Dio、flutter_test、Mockito、现有 Android release 构建链。

---

## 0. 执行边界、责任与依赖

### 文件责任

- `mobile/lib/features/prototype/prototype_state.dart`
  - 只负责重新获取单个资源并原位更新 `PrototypeState.assets`。
  - 不改变项目、草稿、导入、生成或资源排序逻辑。
- `mobile/lib/features/prototype/pages/prototype_text_style_page.dart`
  - 负责按当前 `avatarId` 解析首帧、一次补载、一次自动刷新、显式重试和页面编辑状态。
  - 负责组合标题主预览、字幕主预览、模板卡和颜色控制。
- `mobile/lib/features/prototype/widgets/prototype_text_previews.dart`
  - 负责 9:16 首帧底图、最终像素比例缩放、标题安全区和字幕动画展示。
  - 动画定义保持唯一，不复制第二套 motion switch。
- `mobile/lib/features/prototype/widgets/prototype_color_picker.dart`
  - 负责共享 12 个预设色、页面快捷色和现有 HSV/透明度完整调色。
- `mobile/test/prototype/prototype_state_test.dart`
  - 验证单资源刷新只替换目标资源。
- `mobile/test/prototype/prototype_text_style_page_test.dart`
  - 验证首帧数据流、模板卡、颜色、保存与旧模板兼容。
- `mobile/test/prototype/prototype_text_previews_test.dart`
  - 验证真实首帧、标题边界、缩放、动画和销毁生命周期。
- `docs/acceptance/title-subtitle-preview-refinement.md`
  - 记录本地、隔离环境和 Android 真机硬闸门证据。

### 依赖顺序

```text
单资源刷新 API
    ↓
页面首帧解析状态
    ↓
共享首帧预览 + 12 色控制 + 六张动态模板卡
    ↓
保存/旧模板回归
    ↓
Flutter 全量质量闸门与 release APK
    ↓
独立审查
    ↓
ECS acceptance / RTX 隔离 / Android 真机验收
```

### 执行与安全边界

- [ ] 唯一代码执行者只在 `D:\kouboo\.worktrees\title-subtitle-customization` 工作；不修改脏主工作区 `D:\kouboo`。
- [ ] 本计划不新增依赖，不修改 `pubspec.yaml`，不创建视频播放器或新状态管理框架。
- [ ] 不修改抖音导入、AI 文案、声音、LstmSync、字幕切句、全屏素材、FFmpeg、登录注册、项目、资源、播放和保存相册实现。
- [ ] 不修改 `docs/acceptance/memory.yaml`；只有用户亲自完成真机验收后才能另行锁定新基线。
- [ ] 不自动合并到 `main/master`，不 push、force-push、rebase、`git reset --hard`、`git clean -fd` 或删除用户文件。
- [ ] 数据库迁移、正式 ECS/Caddy/API、正式 RTX Worker 和正式 Android 包切换不在本计划默认授权内，必须在候选证据齐全后单独批准。

## Task 1: 增加按 ID 刷新数字人资源的最小状态路径

**Files:**
- Modify: `mobile/lib/features/prototype/prototype_state.dart:773-808,1456-1483,1902-1915`
- Test: `mobile/test/prototype/prototype_state_test.dart`

- [ ] **Step 1: 写单资源刷新失败测试**

在 `prototype_state_test.dart` 增加测试，复用现有 `MockApiClient` 和资源 JSON helper：

```dart
test('refreshRemoteAsset replaces only the requested asset', () async {
  final apiClient = MockApiClient();
  when(apiClient.get<Map<String, dynamic>>('/assets/31')).thenAnswer(
    (_) async => Response<Map<String, dynamic>>(
      requestOptions: RequestOptions(path: '/assets/31'),
      data: const {
        'id': 31,
        'filename': 'avatar-31.mp4',
        'asset_type': 'video',
        'asset_role': 'avatar',
        'mime_type': 'video/mp4',
        'status': 'ready',
        'thumbnail_url': 'https://cdn.example/avatar-31-refreshed.jpg',
        'created_at': '2026-08-19T00:00:00Z',
        'updated_at': '2026-08-19T00:00:00Z',
      },
    ),
  );
  final initial = demoPrototypeState().copyWith(
    remoteMode: true,
    assets: const [
      PrototypeAsset(
        id: '31',
        name: '数字人 31',
        kind: PrototypeAssetKind.avatar,
        description: '数字人物',
        thumbnailUrl: 'https://cdn.example/avatar-31-expired.jpg',
      ),
      PrototypeAsset(
        id: '32',
        name: '数字人 32',
        kind: PrototypeAssetKind.avatar,
        description: '数字人物',
        thumbnailUrl: 'https://cdn.example/avatar-32.jpg',
      ),
    ],
  );
  final store = PrototypeStore(
    initialState: initial,
    remoteCoordinator: RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
    ),
  );

  expect(await store.refreshRemoteAsset('31'), isTrue);
  expect(store.state.assets.first.thumbnailUrl,
      'https://cdn.example/avatar-31-refreshed.jpg');
  expect(store.state.assets.last.thumbnailUrl,
      'https://cdn.example/avatar-32.jpg');
  verify(apiClient.get<Map<String, dynamic>>('/assets/31')).called(1);
});
```

- [ ] **Step 2: 运行定向测试，确认 RED**

从 `mobile` 执行：

```powershell
flutter test --no-pub test/prototype/prototype_state_test.dart --plain-name "refreshRemoteAsset replaces only the requested asset"
```

预期：FAIL，错误明确指出 `PrototypeStore.refreshRemoteAsset` 尚未定义。

- [ ] **Step 3: 在 RemoteCoordinator 和 Store 中实现最小刷新路径**

在 `RemoteCoordinator` 增加：

```dart
Future<remote_asset.Asset> refreshAsset(String id) async {
  final assets = _assets;
  if (assets == null) throw StateError('资源服务不可用');
  final asset = await assets.getAsset(id);
  _libraryAssets = {..._libraryAssets, asset.id: asset};
  return asset;
}
```

在 `PrototypeStore` 增加：

```dart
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
```

不要改变 `loadRemoteLibraries()`；资源列表缺失时页面仍复用它完成唯一一次补载。

- [ ] **Step 4: 运行定向和现有资源状态测试，确认 GREEN**

```powershell
flutter test --no-pub test/prototype/prototype_state_test.dart
```

预期：全部 PASS；除 `/assets/31` 外没有新增请求，非目标资源保持不变。

- [ ] **Step 5: 提交 Task 1**

```powershell
git add mobile/lib/features/prototype/prototype_state.dart mobile/test/prototype/prototype_state_test.dart
git commit -m "fix: refresh selected avatar thumbnail"
```

## Task 2: 建立当前数字人首帧的一次补载、一次刷新和显式重试状态

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart:23-61,89-286`
- Modify: `mobile/lib/features/prototype/widgets/prototype_text_previews.dart:7-145,147-326`
- Test: `mobile/test/prototype/prototype_text_style_page_test.dart`

- [ ] **Step 1: 写首帧来源、补载、刷新上限和旧结果隔离测试**

在 `prototype_text_style_page_test.dart` 增加四个 Widget 测试：

测试文件增加：

```dart
import 'dart:async';

import 'package:kouboo/features/projects/models/project.dart'
    show ProjectStatus;
```

```dart
testWidgets('editor uses selected avatar thumbnail instead of project cover',
    (tester) async {
  final state = demoPrototypeState().copyWith(
    projectId: 7,
    projects: [
      PrototypeProjectSummary(
        id: '7',
        title: '旧项目',
        status: ProjectStatus.draft,
        updatedAt: DateTime.utc(2026, 8, 19),
        coverUrl: 'https://cdn.example/old-project-cover.jpg',
      ),
    ],
    draft: demoPrototypeState().draft.copyWith(avatarId: '31'),
    assets: const [
      PrototypeAsset(
        id: '31',
        name: '当前数字人',
        kind: PrototypeAssetKind.avatar,
        description: '数字人物',
        thumbnailUrl: 'https://cdn.example/current-avatar.jpg',
      ),
    ],
  );
  final store = PrototypeStore(initialState: state);
  await pumpEditor(tester, store, TextStyleKind.title);
  await tester.pump();

  final preview = tester.widget<CoverTitlePreview>(
    find.byType(CoverTitlePreview),
  );
  expect((preview.thumbnail as NetworkImage).url,
      'https://cdn.example/current-avatar.jpg');
});

testWidgets('missing avatar loads libraries once', (tester) async {
  final apiClient = MockApiClient();
  when(apiClient.get<List<dynamic>>('/projects')).thenAnswer(
    (_) async => Response<List<dynamic>>(
      requestOptions: RequestOptions(path: '/projects'),
      data: const [],
    ),
  );
  when(apiClient.get<List<dynamic>>('/assets')).thenAnswer(
    (_) async => Response<List<dynamic>>(
      requestOptions: RequestOptions(path: '/assets'),
      data: const [
        {
          'id': 31,
          'filename': 'avatar-31.mp4',
          'asset_type': 'video',
          'asset_role': 'avatar',
          'mime_type': 'video/mp4',
          'status': 'ready',
          'thumbnail_url': 'https://cdn.example/avatar-31.jpg',
          'created_at': '2026-08-19T00:00:00Z',
          'updated_at': '2026-08-19T00:00:00Z',
        },
      ],
    ),
  );
  final base = demoPrototypeState();
  final store = PrototypeStore(
    initialState: base.copyWith(
      remoteMode: true,
      assets: const [],
      draft: base.draft.copyWith(avatarId: '31'),
    ),
    remoteCoordinator: RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
    ),
  );
  await pumpEditor(tester, store, TextStyleKind.title);
  await tester.pumpAndSettle();

  verify(apiClient.get<List<dynamic>>('/assets')).called(1);
  final preview = tester.widget<CoverTitlePreview>(
    find.byType(CoverTitlePreview),
  );
  expect((preview.thumbnail as NetworkImage).url,
      'https://cdn.example/avatar-31.jpg');
});

testWidgets('broken thumbnail refreshes once then exposes retry',
    (tester) async {
  final apiClient = MockApiClient();
  when(apiClient.get<Map<String, dynamic>>('/assets/31')).thenAnswer(
    (_) async => Response<Map<String, dynamic>>(
      requestOptions: RequestOptions(path: '/assets/31'),
      data: const {
        'id': 31,
        'filename': 'avatar-31.mp4',
        'asset_type': 'video',
        'asset_role': 'avatar',
        'mime_type': 'video/mp4',
        'status': 'ready',
        'thumbnail_url': 'https://cdn.example/avatar-31-new.jpg',
        'created_at': '2026-08-19T00:00:00Z',
        'updated_at': '2026-08-19T00:00:00Z',
      },
    ),
  );
  final base = demoPrototypeState();
  final store = PrototypeStore(
    initialState: base.copyWith(
      remoteMode: true,
      draft: base.draft.copyWith(avatarId: '31'),
      assets: const [
        PrototypeAsset(
          id: '31',
          name: '数字人 31',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/avatar-31-expired.jpg',
        ),
      ],
    ),
    remoteCoordinator: RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
    ),
  );
  await pumpEditor(tester, store, TextStyleKind.title);
  await tester.pump();
  var preview = tester.widget<CoverTitlePreview>(
    find.byType(CoverTitlePreview),
  );
  preview.onThumbnailError?.call();
  await tester.pumpAndSettle();
  preview = tester.widget<CoverTitlePreview>(find.byType(CoverTitlePreview));
  preview.onThumbnailError?.call();
  await tester.pump();

  verify(apiClient.get<Map<String, dynamic>>('/assets/31')).called(1);
  expect(find.byKey(const Key('avatar-thumbnail-retry')), findsOneWidget);
});

testWidgets('late refresh for old avatar cannot replace current avatar',
    (tester) async {
  final apiClient = MockApiClient();
  final oldRefresh = Completer<Response<Map<String, dynamic>>>();
  when(apiClient.get<Map<String, dynamic>>('/assets/31'))
      .thenAnswer((_) => oldRefresh.future);
  final base = demoPrototypeState();
  final store = PrototypeStore(
    initialState: base.copyWith(
      remoteMode: true,
      draft: base.draft.copyWith(avatarId: '31'),
      assets: const [
        PrototypeAsset(
          id: '31',
          name: '数字人 31',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/avatar-31-expired.jpg',
        ),
        PrototypeAsset(
          id: '32',
          name: '数字人 32',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/avatar-32.jpg',
        ),
      ],
    ),
    remoteCoordinator: RemoteCoordinator(
      ProjectService(apiClient),
      AssetService(apiClient: apiClient),
    ),
  );
  await pumpEditor(tester, store, TextStyleKind.title);
  await tester.pump();
  tester
      .widget<CoverTitlePreview>(find.byType(CoverTitlePreview))
      .onThumbnailError
      ?.call();
  store.selectAvatar('32');
  await tester.pump();
  oldRefresh.complete(Response<Map<String, dynamic>>(
    requestOptions: RequestOptions(path: '/assets/31'),
    data: const {
      'id': 31,
      'filename': 'avatar-31.mp4',
      'asset_type': 'video',
      'asset_role': 'avatar',
      'mime_type': 'video/mp4',
      'status': 'ready',
      'thumbnail_url': 'https://cdn.example/avatar-31-new.jpg',
      'created_at': '2026-08-19T00:00:00Z',
      'updated_at': '2026-08-19T00:00:00Z',
    },
  ));
  await tester.pumpAndSettle();

  final preview = tester.widget<CoverTitlePreview>(
    find.byType(CoverTitlePreview),
  );
  expect((preview.thumbnail as NetworkImage).url,
      'https://cdn.example/avatar-32.jpg');
});
```

给 `PrototypeTextStylePage` 增加可选图片 provider builder：

```dart
typedef PreviewImageProviderBuilder = ImageProvider Function(String url);

class PrototypeTextStylePage extends ConsumerStatefulWidget {
  const PrototypeTextStylePage({
    required this.kind,
    this.imageProviderBuilder,
    super.key,
  });

  final TextStyleKind kind;
  final PreviewImageProviderBuilder? imageProviderBuilder;
}
```

测试 helper 同步变为：

```dart
Future<void> pumpEditor(
  WidgetTester tester,
  PrototypeStore store,
  TextStyleKind kind, {
  PreviewImageProviderBuilder? imageProviderBuilder,
}) {
  return tester.pumpWidget(
    ProviderScope(
      overrides: [prototypeStoreProvider.overrideWith((ref) => store)],
      child: MaterialApp(
        home: PrototypeTextStylePage(
          kind: kind,
          imageProviderBuilder: imageProviderBuilder,
        ),
      ),
    ),
  );
}
```

正式默认仍为 `NetworkImage.new`。普通来源测试不传 builder；Task 4 的共享 provider 测试传入同一个 `MemoryImage`。

- [ ] **Step 2: 运行四个测试，确认 RED**

```powershell
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "editor uses selected avatar thumbnail instead of project cover"
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "missing avatar loads libraries once"
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "broken thumbnail refreshes once then exposes retry"
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "late refresh for old avatar cannot replace current avatar"
```

预期：至少分别因仍优先 `coverUrl`、没有补载状态、没有单次刷新/重试入口、没有请求序号保护而 FAIL。

- [ ] **Step 3: 在页面实现最小首帧状态机**

在 `_PrototypeTextStylePageState` 增加以下页面局部字段；不把短生命周期 UI 状态塞进全局 Riverpod：

```dart
ImageProvider? _avatarThumbnail;
String? _resolvedAvatarId;
var _thumbnailLoading = true;
var _thumbnailFailed = false;
var _libraryLoadAttempted = false;
var _automaticRefreshAttempted = false;
var _thumbnailRequest = 0;
```

在 `initState()` 末尾安排首帧解析：

```dart
WidgetsBinding.instance.addPostFrameCallback((_) => _resolveAvatarThumbnail());
```

用当前 `draft.avatarId` 作为唯一来源：

```dart
PrototypeAsset? _selectedAvatar(PrototypeState state) {
  final id = state.draft.avatarId;
  if (id == null) return null;
  return state.assets
      .where((asset) =>
          asset.id == id && asset.kind == PrototypeAssetKind.avatar)
      .firstOrNull;
}

Future<void> _resolveAvatarThumbnail() async {
  final request = ++_thumbnailRequest;
  final store = ref.read(prototypeStoreProvider.notifier);
  var state = ref.read(prototypeStoreProvider);
  final avatarId = state.draft.avatarId;
  if (avatarId == null) {
    if (mounted && request == _thumbnailRequest) {
      setState(() {
        _thumbnailLoading = false;
        _thumbnailFailed = true;
      });
    }
    return;
  }
  var asset = _selectedAvatar(state);
  if ((asset == null || asset.thumbnailUrl == null) &&
      !_libraryLoadAttempted &&
      state.remoteMode) {
    _libraryLoadAttempted = true;
    await store.loadRemoteLibraries();
    state = ref.read(prototypeStoreProvider);
    asset = _selectedAvatar(state);
  }
  if (!mounted || request != _thumbnailRequest ||
      avatarId != ref.read(prototypeStoreProvider).draft.avatarId) return;
  final url = asset?.thumbnailUrl;
  setState(() {
    _resolvedAvatarId = avatarId;
    _avatarThumbnail = url == null
        ? null
        : (widget.imageProviderBuilder ?? NetworkImage.new)(url);
    _thumbnailLoading = false;
    _thumbnailFailed = url == null;
  });
}
```

在 `build()` 中用 Riverpod 现有监听能力观察当前 ID；ID 变化时立即使旧请求失效，并在下一帧重置本轮上限和重新解析：

```dart
ref.listen<String?>(
  prototypeStoreProvider.select((state) => state.draft.avatarId),
  (previous, next) {
    if (previous == next) return;
    final invalidation = ++_thumbnailRequest;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || invalidation != _thumbnailRequest) return;
      setState(() {
        _resolvedAvatarId = null;
        _libraryLoadAttempted = false;
        _automaticRefreshAttempted = false;
        _thumbnailLoading = true;
        _thumbnailFailed = false;
      });
      _resolveAvatarThumbnail();
    });
  },
);
```

图像解码错误调用 `_handleThumbnailError()`；自动路径最多调用一次 `store.refreshRemoteAsset(id)`，失败后显示重试。显式重试重新开始一轮，但同一轮仍只刷新一次：

```dart
Future<void> _handleThumbnailError() async {
  if (_automaticRefreshAttempted) {
    if (mounted) setState(() => _thumbnailFailed = true);
    return;
  }
  _automaticRefreshAttempted = true;
  final request = ++_thumbnailRequest;
  final id = ref.read(prototypeStoreProvider).draft.avatarId;
  if (id == null) return;
  final refreshed = await ref
      .read(prototypeStoreProvider.notifier)
      .refreshRemoteAsset(id);
  if (!mounted || request != _thumbnailRequest ||
      id != ref.read(prototypeStoreProvider).draft.avatarId) return;
  if (!refreshed) {
    setState(() => _thumbnailFailed = true);
    return;
  }
  await _resolveAvatarThumbnail();
}

Future<void> _retryThumbnail() async {
  if (_thumbnailLoading) return;
  setState(() {
    _thumbnailLoading = true;
    _thumbnailFailed = false;
    _automaticRefreshAttempted = false;
  });
  await _handleThumbnailError();
}
```

删除 `_coverThumbnail()`，彻底移除项目 `coverUrl` 作为编辑器底图的回退路径。页面销毁时递增 `_thumbnailRequest`，让晚到结果失效；任何失败只改变预览状态，不清空标题、字幕或选择值。

标题主预览和字幕主预览统一传入当前页面状态：

```dart
thumbnail: _avatarThumbnail,
thumbnailLoading: _thumbnailLoading,
thumbnailFailed: _thumbnailFailed,
onThumbnailError: _handleThumbnailError,
onThumbnailRetry: _retryThumbnail,
```

模板卡只传 `thumbnail: _avatarThumbnail`；卡片点击不触发网络请求。

- [ ] **Step 4: 为两个预览增加统一的首帧状态参数**

给 `CoverTitlePreview` 与 `DynamicSubtitlePreview` 增加：

```dart
final ImageProvider? thumbnail;
final bool thumbnailLoading;
final bool thumbnailFailed;
final VoidCallback? onThumbnailError;
final VoidCallback? onThumbnailRetry;
```

两个组件的新增构造参数使用 `this.thumbnailLoading = false`、`this.thumbnailFailed = false`、`this.onThumbnailError`、`this.onThumbnailRetry`，保持现有离线调用方可编译；正式页面把 `onThumbnailRetry` 绑定到 `_retryThumbnail`。

在 `prototype_text_previews.dart` 内创建一个私有 `_AvatarFrameBackdrop`，两个公开组件复用它：

```dart
class _AvatarFrameBackdrop extends StatelessWidget {
  const _AvatarFrameBackdrop({
    required this.thumbnail,
    required this.loading,
    required this.failed,
    required this.onError,
    required this.onRetry,
    required this.imageKey,
  });

  final ImageProvider? thumbnail;
  final bool loading;
  final bool failed;
  final VoidCallback? onError;
  final VoidCallback? onRetry;
  final Key imageKey;

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (failed || thumbnail == null) {
      return Center(
        child: TextButton.icon(
          key: const Key('avatar-thumbnail-retry'),
          onPressed: onRetry,
          icon: const Icon(Icons.refresh),
          label: const Text('封面加载失败，点击重试'),
        ),
      );
    }
    return Image(
      key: imageKey,
      image: thumbnail!,
      fit: BoxFit.cover,
      errorBuilder: (_, __, ___) {
        WidgetsBinding.instance.addPostFrameCallback((_) => onError?.call());
        return const ColoredBox(color: Color(0xFF202124));
      },
    );
  }
}
```

默认参数保持现有离线测试兼容；正式页面显式传入页面状态和回调。不要回退渐变、项目封面或假文字背景。

- [ ] **Step 5: 运行定向测试与页面回归，确认 GREEN**

```powershell
flutter test --no-pub test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_text_previews_test.dart
```

预期：全部 PASS；`/assets` 最多补载一次，`/assets/{id}` 每轮最多自动刷新一次，旧请求不能覆盖当前 ID。

- [ ] **Step 6: 提交 Task 2**

```powershell
git add mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/lib/features/prototype/widgets/prototype_text_previews.dart mobile/test/prototype/prototype_text_style_page_test.dart mobile/test/prototype/prototype_text_previews_test.dart
git commit -m "feat: show selected avatar frame in text editors"
```

## Task 3: 统一 12 色快捷选择与完整 HSV/透明度调色

**Files:**
- Modify: `mobile/lib/features/prototype/widgets/prototype_color_picker.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart:158-162,253-257,288-305`
- Test: `mobile/test/prototype/prototype_text_previews_test.dart`
- Test: `mobile/test/prototype/prototype_text_style_page_test.dart`

- [ ] **Step 1: 写 12 色和实时预览失败测试**

```dart
testWidgets('color controls expose twelve presets and custom picker',
    (tester) async {
  var selected = 0xFFFFFFFF;
  await tester.pumpWidget(MaterialApp(
    home: StatefulBuilder(builder: (context, setState) {
      return PrototypeColorControls(
        keyPrefix: 'test',
        value: selected,
        onChanged: (value) => setState(() => selected = value),
      );
    }),
  ));

  expect(prototypeColorPresets, hasLength(12));
  for (final color in prototypeColorPresets) {
    expect(find.byKey(ValueKey('test-color-$color')), findsOneWidget);
  }
  expect(find.byKey(const Key('test-custom-color')), findsOneWidget);
});

testWidgets('text color updates the live preview before save',
    (tester) async {
  final titleStore = PrototypeStore(initialState: demoPrototypeState());
  await pumpEditor(tester, titleStore, TextStyleKind.title);
  await tester.tap(
    find.byKey(const ValueKey('cover-color-4294921566')),
  );
  await tester.pump();
  expect(
    tester
        .widget<CoverTitlePreview>(find.byType(CoverTitlePreview))
        .colorValue,
    0xFFFF4D5E,
  );

  final subtitleStore = PrototypeStore(initialState: demoPrototypeState());
  await pumpEditor(tester, subtitleStore, TextStyleKind.subtitle);
  await tester.tap(
    find.byKey(const ValueKey('subtitle-color-4294921566')),
  );
  await tester.pump();
  expect(
    tester
        .widget<DynamicSubtitlePreview>(find.byType(DynamicSubtitlePreview))
        .colorValue,
    0xFFFF4D5E,
  );
});
```

- [ ] **Step 2: 运行测试，确认 RED**

```powershell
flutter test --no-pub test/prototype/prototype_text_previews_test.dart --plain-name "color controls expose twelve presets and custom picker"
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "text color updates the live preview before save"
```

预期：FAIL，因为当前只有弹窗内 6 色，且没有 `PrototypeColorControls`。

- [ ] **Step 3: 实现共享 12 色常量和页面控制组件**

在 `prototype_color_picker.dart` 顶层定义唯一颜色表：

```dart
const prototypeColorPresets = <int>[
  0xFFFFFFFF,
  0xFF181818,
  0xFFFFE044,
  0xFFFF4D5E,
  0xFF34E7EB,
  0xFFF5C451,
  0xFF5B8CFF,
  0xFF7C4DFF,
  0xFFFF8A3D,
  0xFF38C976,
  0xFFFF78C8,
  0xFFB9C0CC,
];
```

让现有 `PrototypeColorPickerDialog` 复用该常量，并新增 `PrototypeColorControls`：

```dart
class PrototypeColorControls extends StatelessWidget {
  const PrototypeColorControls({
    required this.keyPrefix,
    required this.value,
    required this.onChanged,
    super.key,
  });

  final String keyPrefix;
  final int value;
  final ValueChanged<int> onChanged;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 10,
      runSpacing: 10,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        for (final color in prototypeColorPresets)
          InkWell(
            key: ValueKey('$keyPrefix-color-$color'),
            onTap: () => onChanged(color),
            borderRadius: BorderRadius.circular(20),
            child: CircleAvatar(
              radius: value == color ? 20 : 18,
              backgroundColor: Color(color),
              child: value == color
                  ? const Icon(Icons.check, size: 16)
                  : null,
            ),
          ),
        OutlinedButton.icon(
          key: Key('$keyPrefix-custom-color'),
          onPressed: () async {
            final color = await showPrototypeColorPicker(
              context,
              initialColor: value,
            );
            if (color != null) onChanged(color);
          },
          icon: const Icon(Icons.palette_outlined),
          label: const Text('更多颜色'),
        ),
      ],
    );
  }
}
```

标题页使用 `keyPrefix: 'cover'`，字幕页使用 `keyPrefix: 'subtitle'`。删除页面私有 `_colorButton()`，避免两套颜色入口。

- [ ] **Step 4: 运行颜色、页面和保存测试，确认 GREEN**

```powershell
flutter test --no-pub test/prototype/prototype_text_previews_test.dart test/prototype/prototype_text_style_page_test.dart
```

预期：全部 PASS；12 个预设和 HSV/透明度调色均可用，选择后主预览立即变化。

- [ ] **Step 5: 提交 Task 3**

```powershell
git add mobile/lib/features/prototype/widgets/prototype_color_picker.dart mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/test/prototype/prototype_text_previews_test.dart mobile/test/prototype/prototype_text_style_page_test.dart
git commit -m "feat: expand title and subtitle color controls"
```

## Task 4: 把六个字幕 ChoiceChip 改为共享首帧的动态模板卡

**Files:**
- Modify: `mobile/lib/features/prototype/widgets/prototype_text_previews.dart:147-326`
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart:171-225`
- Test: `mobile/test/prototype/prototype_text_previews_test.dart`
- Test: `mobile/test/prototype/prototype_text_style_page_test.dart`

- [ ] **Step 1: 写模板卡首帧、动画规格和生命周期失败测试**

```dart
testWidgets('six template cards share the main preview image provider',
    (tester) async {
  final image = MemoryImage(Uint8List.fromList(const <int>[1, 2, 3]));
  final base = demoPrototypeState();
  final store = PrototypeStore(
    initialState: base.copyWith(
      draft: base.draft.copyWith(avatarId: '31'),
      assets: const [
        PrototypeAsset(
          id: '31',
          name: '数字人 31',
          kind: PrototypeAssetKind.avatar,
          description: '数字人物',
          thumbnailUrl: 'https://cdn.example/avatar-31.jpg',
        ),
      ],
    ),
  );
  await pumpEditor(
    tester,
    store,
    TextStyleKind.subtitle,
    imageProviderBuilder: (_) => image,
  );
  await tester.pump();

  final previews = tester
      .widgetList<DynamicSubtitlePreview>(find.byType(DynamicSubtitlePreview))
      .toList();
  expect(previews, hasLength(7));
  expect(previews.every((preview) => identical(preview.thumbnail, image)), isTrue);
  for (final template in prototypeSubtitleTemplates) {
    expect(find.byKey(ValueKey('subtitle-template-${template.id}')),
        findsOneWidget);
  }
});

testWidgets('template cards bind the six accepted motion specs',
    (tester) async {
  final image = MemoryImage(Uint8List.fromList(const <int>[1, 2, 3]));
  await tester.pumpWidget(MaterialApp(
    home: SingleChildScrollView(
      child: Row(
        children: [
          for (final template in prototypeSubtitleTemplates)
            SubtitleTemplateCard(
              key: ValueKey('card-${template.id}'),
              template: template,
              thumbnail: image,
              selected: false,
              onTap: () {},
            ),
        ],
      ),
    ),
  ));

  final ids = tester
      .widgetList<DynamicSubtitlePreview>(find.byType(DynamicSubtitlePreview))
      .map((preview) => preview.template.id)
      .toList();
  expect(ids, const [
    'simple_fade',
    'yellow_bounce',
    'serif_rise',
    'red_zoom',
    'cyan_slide',
    'gold_float',
  ]);
});

testWidgets('subtitle animations stop outside TickerMode and dispose cleanly',
    (tester) async {
  await tester.pumpWidget(MaterialApp(
    home: TickerMode(
      enabled: false,
      child: Row(
        children: [
          for (final template in prototypeSubtitleTemplates)
            SizedBox(
              width: 100,
              child: DynamicSubtitlePreview(
                template: template,
                text: '字幕预览',
                fontSize: 72,
                colorValue: template.colorValue,
                position: 'bottom',
              ),
            ),
        ],
      ),
    ),
  ));
  await tester.pumpWidget(const SizedBox.shrink());
  await tester.pump();

  expect(tester.takeException(), isNull);
});
```

- [ ] **Step 2: 运行测试，确认 RED**

```powershell
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "six template cards share the main preview image provider"
flutter test --no-pub test/prototype/prototype_text_previews_test.dart --plain-name "template cards bind the six accepted motion specs"
flutter test --no-pub test/prototype/prototype_text_previews_test.dart --plain-name "subtitle animations stop outside TickerMode and dispose cleanly"
```

预期：前两项因模板仍是 `ChoiceChip` 且预览无首帧参数而 FAIL；生命周期测试在实现卡片前不得伪造通过。

- [ ] **Step 3: 让 DynamicSubtitlePreview 使用首帧并按 1080 像素坐标缩放**

将当前纯色 `ColoredBox` 改为 `Stack`，底层复用 `_AvatarFrameBackdrop`，字幕层继续复用现有 `_caption()` 和 `_motion()`。在 `LayoutBuilder` 内按画布宽度缩放字幕字号：

```dart
fontSize: math.max(8, widget.fontSize * constraints.maxWidth / 1080),
```

主预览和卡片只因宽度不同而自然缩放；不要保留 `widget.fontSize / 4`，不要直接把最终 72px 当成手机逻辑像素。

- [ ] **Step 4: 新增薄封装 SubtitleTemplateCard，不复制动画逻辑**

在同一文件增加：

```dart
class SubtitleTemplateCard extends StatelessWidget {
  const SubtitleTemplateCard({
    required this.template,
    required this.thumbnail,
    required this.selected,
    required this.onTap,
    super.key,
  });

  final PrototypeSubtitleTemplateSpec template;
  final ImageProvider? thumbnail;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 112,
      child: Card(
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(
          side: BorderSide(
            color: selected
                ? Theme.of(context).colorScheme.primary
                : Colors.transparent,
            width: 2,
          ),
          borderRadius: BorderRadius.circular(12),
        ),
        child: InkWell(
          onTap: onTap,
          child: Column(
            children: [
              DynamicSubtitlePreview(
                template: template,
                thumbnail: thumbnail,
                text: '字幕预览',
                fontSize: 72,
                colorValue: template.colorValue,
                position: 'bottom',
              ),
              Padding(
                padding: const EdgeInsets.all(8),
                child: Text(template.label,
                    style: TextStyle(fontFamily: template.fontFamily)),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
```

六张卡共用页面的 `_avatarThumbnail` 对象，不创建 `VideoPlayerController`，不做六次 URL 解析。模板卡预览只传 `thumbnail`，保持默认的非加载、非失败状态；错误回调统一由主预览触发并受页面的一次刷新上限保护。

- [ ] **Step 5: 页面用六张卡替换 ChoiceChip 并保持旧模板卡**

保留旧模板 ID 的只读兼容提示。六个新模板用：

```dart
for (final template in prototypeSubtitleTemplates)
  Padding(
    padding: const EdgeInsets.only(right: 10),
    child: SubtitleTemplateCard(
      key: ValueKey('subtitle-template-${template.id}'),
      template: template,
      thumbnail: _avatarThumbnail,
      selected: _template == template.id,
      onTap: () => setState(() {
        _template = template.id;
        _subtitleColor = template.colorValue;
      }),
    ),
  ),
```

字幕主预览与模板卡传入同一个 `ImageProvider`。主预览传入当前 `_subtitleFontSize`、颜色和位置；模板卡只展示各模板默认字体/颜色和整条出现/消失动画。

- [ ] **Step 6: 运行模板、动画和页面全量测试，确认 GREEN**

```powershell
flutter test --no-pub test/prototype/prototype_text_previews_test.dart test/prototype/prototype_text_style_page_test.dart
```

预期：全部 PASS；主预览加六张卡共 7 个 `DynamicSubtitlePreview`，使用同一首帧 provider，关闭动画或页面销毁后无 ticker 异常。

- [ ] **Step 7: 提交 Task 4**

```powershell
git add mobile/lib/features/prototype/widgets/prototype_text_previews.dart mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/test/prototype/prototype_text_previews_test.dart mobile/test/prototype/prototype_text_style_page_test.dart
git commit -m "feat: preview animated subtitle templates"
```

## Task 5: 完成标题安全区、实时编辑和保存兼容回归

**Files:**
- Modify: `mobile/lib/features/prototype/widgets/prototype_text_previews.dart:45-145`
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart:89-169,307-360`
- Test: `mobile/test/prototype/prototype_text_previews_test.dart`
- Test: `mobile/test/prototype/prototype_text_style_page_test.dart`

- [ ] **Step 1: 写标题尺寸安全区和远程保存失败不丢状态测试**

```dart
testWidgets('cover title stays fully inside the five percent safe area',
    (tester) async {
  Offset? position;
  await tester.pumpWidget(MaterialApp(
    home: Center(
      child: SizedBox(
        width: 230,
        child: CoverTitlePreview(
          title: '第一行标题\n第二行标题',
          fontFamily: 'Noto Sans SC',
          fontSize: 120,
          colorValue: 0xFFFFFFFF,
          xNormalized: .5,
          yNormalized: .5,
          onPositionChanged: (x, y) => position = Offset(x, y),
        ),
      ),
    ),
  ));
  final previewSize = tester.getSize(find.byType(CoverTitlePreview));
  final titleSize = tester.getSize(
    find.byKey(const Key('cover-title-drag-target')),
  );
  final minX = .05 + titleSize.width / previewSize.width / 2;
  final maxX = .95 - titleSize.width / previewSize.width / 2;
  final minY = .05 + titleSize.height / previewSize.height / 2;
  final maxY = .95 - titleSize.height / previewSize.height / 2;

  for (final delta in const [
    Offset(-1000, -1000),
    Offset(2000, 0),
    Offset(0, 2000),
    Offset(-2000, 0),
  ]) {
    await tester.drag(
      find.byKey(const Key('cover-title-drag-target')),
      delta,
    );
    expect(position!.dx, inInclusiveRange(minX, maxX));
    expect(position!.dy, inInclusiveRange(minY, maxY));
  }
});

testWidgets('font size color and position update before save and survive error',
    (tester) async {
  final apiClient = MockApiClient();
  when(apiClient.post<Map<String, dynamic>>(
    '/projects',
    data: anyNamed('data'),
  )).thenThrow(StateError('backend unavailable'));
  final base = demoPrototypeState();
  final store = PrototypeStore(
    initialState: base.copyWith(remoteMode: true),
    remoteCoordinator: RemoteCoordinator(ProjectService(apiClient)),
  );
  await pumpEditor(tester, store, TextStyleKind.title);
  await tester.tap(find.byKey(const ValueKey('cover-font-Noto Serif SC')));
  tester
      .widget<Slider>(find.byKey(const Key('cover-size-slider')))
      .onChanged!(96);
  await tester.pump();
  await tester.tap(find.byKey(const ValueKey('cover-color-4294959172')));
  await tester.drag(
    find.byKey(const Key('cover-title-drag-target')),
    const Offset(20, 30),
  );
  await tester.tap(find.byKey(const Key('text-style-save')));
  await tester.pumpAndSettle();

  final preview = tester.widget<CoverTitlePreview>(
    find.byType(CoverTitlePreview),
  );
  expect(find.byType(PrototypeTextStylePage), findsOneWidget);
  expect(preview.fontFamily, 'Noto Serif SC');
  expect(preview.fontSize, 96);
  expect(preview.colorValue, 0xFFFFE044);
  expect(preview.xNormalized, isNot(.5));
});
```

- [ ] **Step 2: 运行测试，确认 RED 或记录现有覆盖证据**

```powershell
flutter test --no-pub test/prototype/prototype_text_previews_test.dart --plain-name "cover title stays fully inside the five percent safe area"
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart --plain-name "font size color and position update before save and survive error"
```

预期：新增完整边界断言至少一项 FAIL；若现有 `_move()` 已使边界测试直接 PASS，保留该测试作为回归证据，不为制造失败而改正确代码。

- [ ] **Step 3: 仅修正测试暴露的安全区或实时状态缺口**

保留最终像素换算：

```dart
fontSize: math.max(8, widget.fontSize * width / 1080),
```

保留标题测量后的边界公式：

```dart
final minX = .05 + titleSize.width / width / 2;
final maxX = .95 - titleSize.width / width / 2;
final minY = .05 + titleSize.height / height / 2;
final maxY = .95 - titleSize.height / height / 2;
```

仅在实测发现字号或文字改变后当前位置越界时，在 `didUpdateWidget` 后安排一次 post-frame clamp；不要引入通用几何框架。保存失败继续只显示 `_error`，不得 pop 页面或重建本地编辑值。

- [ ] **Step 4: 运行旧模板、保存和交互回归**

```powershell
flutter test --no-pub test/prototype/prototype_text_style_page_test.dart
flutter test --no-pub test/prototype/prototype_text_previews_test.dart
```

预期：全部 PASS，包括旧模板 ID 原样保存、标题同步项目名称、远程保存失败留在当前页、动画销毁无异常。

- [ ] **Step 5: 提交 Task 5**

```powershell
git add mobile/lib/features/prototype/widgets/prototype_text_previews.dart mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/test/prototype/prototype_text_previews_test.dart mobile/test/prototype/prototype_text_style_page_test.dart
git commit -m "test: lock text editor preview behavior"
```

## Task 6: 运行 Flutter 全量质量闸门并构建统一 release APK

**Files:**
- Modify: only Task 1-5 files if formatting/analyze identifies errors caused by this candidate
- Create: `docs/acceptance/title-subtitle-preview-refinement.md`

- [ ] **Step 1: 格式检查**

从 `mobile` 执行：

```powershell
dart format lib/features/prototype/prototype_state.dart lib/features/prototype/pages/prototype_text_style_page.dart lib/features/prototype/widgets/prototype_text_previews.dart lib/features/prototype/widgets/prototype_color_picker.dart test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_text_previews_test.dart
dart format --output=none --set-exit-if-changed lib/features/prototype/prototype_state.dart lib/features/prototype/pages/prototype_text_style_page.dart lib/features/prototype/widgets/prototype_text_previews.dart lib/features/prototype/widgets/prototype_color_picker.dart test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_text_previews_test.dart
```

预期：第二条命令 exit 0，输出 `Formatted 7 files (0 changed)`。

- [ ] **Step 2: 运行定向测试矩阵**

```powershell
flutter test --no-pub test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_text_previews_test.dart
```

预期：exit 0，所有测试 PASS。

- [ ] **Step 3: 运行锁定能力回归**

```powershell
flutter test --no-pub test/auth test/imports test/assets test/projects test/prototype
```

预期：exit 0；抖音导入、AI 文案、数字人、声音、场景、生成、项目、资源、登录注册相关测试全部 PASS。

- [ ] **Step 4: 静态分析**

```powershell
flutter analyze --no-fatal-infos --no-pub
```

预期：exit 0；没有 error 或 warning。既有 info 不作为本候选新增问题，必须记录数量并确认本次 diff 未新增 info。

- [ ] **Step 5: 构建正式域名 release APK**

```powershell
flutter build apk --release --no-pub --dart-define=API_BASE_URL=https://huameiwenhua.cn/api/v1
```

预期：exit 0，生成 `mobile/build/app/outputs/flutter-apk/app-release.apk`；用 `Get-FileHash -Algorithm SHA256` 记录哈希，不安装、不清手机数据。

- [ ] **Step 6: 写本地验收证据**

创建 `docs/acceptance/title-subtitle-preview-refinement.md`。用 `git rev-parse HEAD`、测试器最终摘要、`flutter analyze` 最终摘要和 `Get-FileHash -Algorithm SHA256 mobile/build/app/outputs/flutter-apk/app-release.apk` 的真实输出记录候选 commit、定向测试、锁定能力回归、静态分析、APK 绝对路径与 SHA-256；同时明确写入 `Production deployment: not performed` 和 `Android data cleared: no`。禁止提交待填充字段。

- [ ] **Step 7: 提交 Task 6**

```powershell
git add docs/acceptance/title-subtitle-preview-refinement.md
git commit -m "docs: record text preview local gates"
```

不要提交 `mobile/build/`、`.dart_tool/` 或 APK 二进制。

## Task 7: 独立代码审查与候选冻结

**Files:**
- Review: all commits after `dacd06c`
- Modify: only files already owned by Tasks 1-6 when a verified defect is found

- [ ] **Step 1: 主架构线程检查提交和工作区**

```powershell
git status --short
git log --oneline dacd06c..HEAD
git diff --stat dacd06c..HEAD
git diff --check dacd06c..HEAD
```

预期：工作区干净；只包含计划列出的产品、测试和验收文档；`git diff --check` exit 0。

- [ ] **Step 2: 审查不可回归边界**

```powershell
git diff --name-only dacd06c..HEAD
git diff dacd06c..HEAD -- docs/acceptance/memory.yaml mobile/lib/features/imports mobile/lib/features/auth gpu_worker app
rg -n "VideoPlayerController|video_player|StateNotifierProvider|ProviderScope" mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/lib/features/prototype/widgets/prototype_text_previews.dart
```

预期：锁定模块和 `memory.yaml` 无 diff；标题/字幕预览没有新增播放器或状态框架。

- [ ] **Step 3: 审查资源请求与动画唯一性**

确认：

```text
1. editor background never reads project.coverUrl;
2. missing asset calls loadRemoteLibraries at most once;
3. decode failure calls refreshRemoteAsset at most once per retry round;
4. request token and avatar ID both guard late async results;
5. seven previews share one ImageProvider instance;
6. only DynamicSubtitlePreview contains the animation switch;
7. dispose/TickerMode/disableAnimations stop animations cleanly.
```

- [ ] **Step 4: 审查者重跑核心证据**

```powershell
cd mobile
flutter test --no-pub test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_text_previews_test.dart
flutter analyze --no-fatal-infos --no-pub
```

预期：与 Task 6 一致。代码执行者不能成为唯一审查者；主架构线程必须查看 diff 并重跑证据。

- [ ] **Step 5: 修复审查缺陷并形成最终候选提交**

若审查发现具体缺陷，先增加能复现该缺陷的测试，再做最小修复，重跑 Step 4 后提交：

```powershell
git add mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/lib/features/prototype/widgets/prototype_text_previews.dart mobile/lib/features/prototype/widgets/prototype_color_picker.dart mobile/test/prototype/prototype_state_test.dart mobile/test/prototype/prototype_text_style_page_test.dart mobile/test/prototype/prototype_text_previews_test.dart docs/acceptance/title-subtitle-preview-refinement.md
git commit -m "fix: address text preview review findings"
```

若无缺陷，不创建空提交。向用户报告候选 commit 列表、APK 哈希和测试证据；未得到合并批准不得合并。

## Task 8: 隔离环境与 Android 真机硬闸门

**Files:**
- Modify: `docs/acceptance/title-subtitle-preview-refinement.md` only after each gate has real evidence
- Deploy: no source modification

- [ ] **Step 1: 冻结候选和回滚身份**

记录统一候选 commit、release archive SHA-256、APK SHA-256、当前 ECS acceptance commit、当前 RTX 正式/隔离 Worker commit、PID、cwd、Python、env、runtime、健康端口和仅用 TERM 的恢复命令。缺任何一项不得进入部署。

- [ ] **Step 2: 部署 ECS acceptance 隔离候选**

只部署隔离端口；验证 `/health`、迁移版本、认证、资源列表和项目保存接口。不修改正式数据库、正式 Caddy/API 或域名入口。任一项失败立即停止 acceptance 候选并恢复原隔离候选。

- [ ] **Step 3: 部署 RTX 隔离 Worker 并验证注册领取**

候选只连接 ECS acceptance，使用独立 env、runtime 和健康端口。若需要暂停正式 Worker，只能记录后使用 TERM，并在任何失败后按已验证命令恢复；禁止 KILL、pkill、killall。验证健康、注册、领取和回滚能力。

- [ ] **Step 4: 真实 FFmpeg/ASS 生成硬闸门**

使用同一固定输入分别生成六款模板，验证：

```text
- completed terminal state;
- OSS main object and preview exist;
- 1080×1920;
- 25 fps;
- exact target frame count;
- full ffmpeg decode;
- |audio duration - video duration| <= 120 ms;
- four Chinese fonts render without fallback tofu;
- whole-line fade/bounce/rise/zoom/slide/float animation visible;
- no per-character color/highlight;
- one-line punctuation-segmented subtitles remain inside safe area;
- cover title and project preview match saved position/font/size/color.
```

任一失败停止隔离候选并恢复已记录环境，不切正式流量。

- [ ] **Step 5: 覆盖安装 Android APK，不清用户数据**

```powershell
adb devices -l
adb install -r D:\kouboo\.worktrees\title-subtitle-customization\mobile\build\app\outputs\flutter-apk\app-release.apk
adb shell pm list packages | Select-String cn.huameiwenhua.kouboo
```

预期：设备为 `device`，安装 `Success`，正式 application ID 存在；不卸载、不执行 `pm clear`。

- [ ] **Step 6: Android 真机人工 E2E**

按顺序验证：

```text
1. 打开已有项目，当前数字人首帧出现在标题预览；
2. 标题拖到四个区域，切四字体、多字号、12 色和自定义色，始终不越界；
3. 字幕主预览与六张卡使用同一首帧，六种整条动画可直接比较；
4. 切换模板、字号、颜色和位置，主预览立即更新；
5. 保存、退出、重进，配置保持一致；
6. 完成真实生成，项目封面和成品字幕与配置一致；
7. 成品可播放并保存到相册；
8. 抖音导入、AI 文案、声音、数字人、素材、项目、资源、登录注册快速回归通过。
```

- [ ] **Step 7: 更新隔离验收证据并停止隔离环境**

在验收文档记录任务 ID、OSS key、ffprobe/ffmpeg 输出、A/V 差值、设备序列号、APK 哈希、截图/录像绝对路径和回滚结果。验收结束后 TERM 停止隔离 Worker，确认原 Worker 健康；停止 ECS acceptance 候选或恢复原隔离候选。

- [ ] **Step 8: 单独申请正式切换批准**

向用户用中文报告候选 commits、测试通过数、APK 哈希、ECS/RTX/真机证据、回滚版本和剩余风险。正式数据库、Caddy/API、RTX Worker、Android 正式包切换必须另行取得明确批准；本计划不得把隔离验收自动扩大为生产切换。
