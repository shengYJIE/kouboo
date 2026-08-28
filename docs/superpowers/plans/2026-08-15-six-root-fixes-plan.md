# Kouboo 六项根因修复实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. 本项目已明确只使用本地 Codex，不调用外部 Agent 团队；因此所有步骤在本 worktree 内由主 Codex 顺序执行。

**Goal:** 在不改变已经验收的抖音解析、Cookie 通道、Qwen3-4B、Whisper、CosyVoice 和 LstmSync 参数的前提下，修复旧成品绑定、停顿卡片、任意录音质检、字幕字号、项目刷新排序、素材封面及抖音临时视频生命周期，并通过本地、ECS 隔离、RTX 隔离和 Android 真机硬闸门。

**Architecture:** 继续使用 `Project -> Task -> Asset` 单一数据流，不新增数据库表或列。Flutter 负责不可变的当前成品 ID、导入状态清空、列表刷新和预览；Backend 负责租户过滤、项目/资源顺序、远程 ASR 结算和临时对象生命周期；GPU Worker 负责一次下载、Whisper 与上传并行、声音实际转写和视频首帧。实现按协议依赖顺序串行完成，所有跨端接口先写契约测试再实现。

**Tech Stack:** Flutter/Riverpod/Dio、FastAPI、SQLAlchemy 2 async、pytest、Whisper、CosyVoice、FFmpeg/ffprobe、现有 OSS StorageClient、Android release APK。

---

## 0. 实施边界、依赖图与验收规则

### 依赖图

```text
T1 Flutter 导入/卡片/字号默认
T2 Flutter 成品 ID/项目刷新
T3 Backend 资源列表/视频首帧准备/历史补帧
T4 Worker material_preview + 远程 ASR 一次下载并行上传
T5 Backend ASR 结算 + 临时清理
T6 voice_prepare 实际转写（Worker -> Backend -> Flutter）
T7 字幕字号 Worker 保护与单行无标点回归
T8 本地统一矩阵 + release APK
T9 ECS green 隔离验收（需单独批准）
T10 RTX 隔离真实 E2E（需单独批准）
T11 Android 真机 E2E（需单独批准）
T12 生产切换（需单独批准）
```

- T1、T2 只写 `mobile/**`，可在本地顺序完成。
- T3 只写 `backend/**`，不得新增 migration；历史补帧复用 `Asset.status`、`preview_object_key` 和现有任务表。
- T4 只写 `gpu_worker/**`，输出字段在 T5 前固定。
- T5 只写 `backend/**`，依赖 T4 的字段契约；不得改抖音解析器。
- T6 修改三端协议，必须先更新 Backend/Worker 测试，再更新 Flutter 调用；不得保留固定文案匹配校验。
- T7 修改字幕默认和渲染边界，不修改 TTS 内容完整性检查。
- T8 之前不连接服务器、不迁移数据库、不切换 Worker。
- T9–T12 是独立批准点；任一失败只停止当前候选并按批准的旧版本回滚，不执行 `KILL`、`pkill`、`killall`，不自动删除用户数据。

### 基线与工作树检查

- [ ] **Step 1: 验证当前 worktree 和基线。**

Run from `D:/AI-Agent-Workspaces/kouboo/worktrees/six-root-fixes`:

```powershell
git rev-parse --show-toplevel
git branch --show-current
git rev-parse HEAD
git status --short
```

Expected: 根目录为当前 worktree，分支为 `codex/six-root-fixes`，HEAD 为 `713628d` 或其后续本计划提交，工作树除本计划外干净。

- [ ] **Step 2: 记录未修改基线测试。**

```powershell
python -m pytest backend/tests/test_assets.py backend/tests/test_projects.py backend/tests/projects/test_temporary_asset_cleanup.py -q
python -m pytest gpu_worker/tests/test_task_handlers.py gpu_worker/tests/test_remote_asr_performance.py gpu_worker/tests/media/test_captions.py -q
Set-Location mobile
flutter test test/prototype/speech_segments_test.dart test/prototype/prototype_state_test.dart test/prototype/prototype_generation_test.dart
flutter analyze --no-fatal-infos --no-fatal-warnings
Set-Location ..
```

Expected: 记录每条命令 exit code 和既有失败；后续不得把基线失败伪装成修复结果。

---

## 1. T1：Flutter 导入状态、停顿卡片和新项目默认字幕

**Files:**

- Modify: `mobile/lib/features/prototype/speech_segments.dart:49-85`
- Modify: `mobile/lib/features/prototype/prototype_state.dart:547-637,924-930`
- Modify: `mobile/lib/features/prototype/prototype_fixtures.dart:35-45,140-155`
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart:112-122`
- Modify: `mobile/lib/features/projects/models/project.dart:197-246`
- Test: `mobile/test/prototype/speech_segments_test.dart`
- Test: `mobile/test/prototype/prototype_state_test.dart`
- Test: `mobile/test/prototype/prototype_text_style_page_test.dart`

### T1.1 先写失败测试

- [ ] **Step 1: 固定卡片只按句号、感叹号、问号结束。**

在 `speech_segments_test.dart` 增加：

```dart
test('creates one material card per sentence stop only', () {
  final result = splitSpeechSegments(
    '这是一段超过四十二字但不应被逗号拆开的文案，继续说明内容；仍然属于同一句。下一句！最后一句？',
  );
  expect(result.map((item) => item.text).toList(), [
    '这是一段超过四十二字但不应被逗号拆开的文案，继续说明内容；仍然属于同一句。',
    '下一句！',
    '最后一句？',
  ]);
});
```

- [ ] **Step 2: 固定新导入不会继承旧成品、场景和素材引用。**

在 `prototype_state_test.dart` 构造已有 `generation.status == completed`、`outputAssetId == 96`、非空 `scenes` 和旧 `speechSegments` 的 store；导入 fake coordinator 返回的项目 99，断言：

```dart
expect(store.state.generation.status, GenerationStatus.idle);
expect(store.state.generation.outputAssetId, isNull);
expect(store.state.draft.scenes, isEmpty);
expect(store.state.draft.speechSegments.map((e) => e.text), ['新句子。']);
expect(store.state.draft.avatarId, '64');
expect(store.state.draft.voiceId, '65');
expect(store.state.draft.subtitle.fontSize, 72);
```

- [ ] **Step 3: 运行定向测试确认 RED。**

```powershell
Set-Location mobile
flutter test test/prototype/speech_segments_test.dart test/prototype/prototype_state_test.dart
```

Expected: 旧实现会在逗号/长度处拆卡片，且导入后保留旧 generation/scenes，测试失败。

### T1.2 最小实现

- [ ] **Step 4: 删除卡片的长度和逗号拆分。**

将 `splitSpeechSegments` 改为：

```dart
List<SpeechSegment> splitSpeechSegments(String script) {
  final normalized = script.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (normalized.isEmpty) return const [];
  final parts = normalized
      .split(RegExp(r'(?<=[。！？.!?])'))
      .map((value) => value.trim())
      .where((value) => value.isNotEmpty)
      .toList();
  return [
    for (var index = 0; index < parts.length; index++)
      SpeechSegment(id: 'segment-${index + 1}', text: parts[index], order: index),
  ];
}
```

删除 `maxCharacters` 参数和 `_splitLongSentence`；`matchSpeechSegments` 继续只按完全相同的 `text` 保留素材引用。

- [ ] **Step 5: 新导入使用干净的 draft。**

在 `PrototypeStore` 增加：

```dart
PrototypeDraft _draftForImportedSource(
  String script, {
  required int? sourceVideoAssetId,
  required int? sourceAudioAssetId,
  required String title,
}) {
  return state.draft.copyWith(
    title: title,
    script: script,
    sourceVideoAssetId: sourceVideoAssetId,
    sourceAudioAssetId: sourceAudioAssetId,
    scenes: const [],
    speechSegments: splitSpeechSegments(script),
    subtitle: state.draft.subtitle.copyWith(fontSize: 72),
  );
}
```

在 `_importSource` 成功分支使用该方法，并同时写入：

```dart
generation: const PrototypeGeneration(
  status: GenerationStatus.idle,
  progress: 0,
  stage: '等待生成',
),
rewritePreview: null,
```

不清除已经就绪的 avatar/voice ID 和 voice reference；不携带旧 `scenes`、旧全屏素材、旧 output ID。

- [ ] **Step 6: 新项目字幕字号和 UI 选择范围统一为 72 / 56–96。**

在 `mobile/lib/features/projects/models/project.dart` 增加唯一规范化函数：

```dart
double normalizeSubtitleFontSize(Object? value) {
  final parsed = value is num ? value.toDouble() : double.tryParse('$value');
  if (parsed == null || parsed < 56) return 72;
  return parsed.clamp(56, 120).toDouble();
}
```

新 draft/fixture 和 `SubtitleConfig.fromJson` 使用该函数；`openRemoteProject` 也调用同一函数。在字幕编辑页 init 时把显示值限制到 56–96，并使用：

```dart
Slider(
  value: _fontSize.clamp(56.0, 96.0),
  min: 56,
  max: 96,
  onChanged: (value) => setState(() => _fontSize = value),
)
```

保存时把小于 56 的历史值写成 72。不得修改字幕模板名称或已验收的简约白字首发模板。

### T1.3 验证与提交

- [ ] **Step 7: 运行 Flutter 定向测试。**

```powershell
flutter test test/prototype/speech_segments_test.dart test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart
```

Expected: PASS；卡片只在 `。！？.!?` 后结束，导入不携带旧输出，默认字号 72。

- [ ] **Step 8: 提交 T1。**

```powershell
git add mobile/lib/features/prototype/speech_segments.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/prototype_fixtures.dart mobile/lib/features/prototype/pages/prototype_text_style_page.dart mobile/lib/features/projects/models/project.dart mobile/test/prototype/speech_segments_test.dart mobile/test/prototype/prototype_state_test.dart mobile/test/prototype/prototype_text_style_page_test.dart
git commit -m "fix(mobile): reset imported drafts and sentence cards"
```

---

## 2. T2：Flutter 成品 ID 不可变绑定、项目刷新和失败保留列表

**Files:**

- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart:38-45,150-369`
- Modify: `mobile/lib/features/prototype/pages/prototype_library_pages.dart:16-78,149-355,455-473`
- Modify: `mobile/lib/features/prototype/prototype_shell.dart:45-52`
- Modify: `mobile/lib/features/prototype/prototype_state.dart:480-496,639-673,1035-1128`
- Test: `mobile/test/prototype/prototype_generation_test.dart`
- Test: `mobile/test/prototype/prototype_module_pages_test.dart`
- Test: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

### T2.1 先写失败测试

- [ ] **Step 1: Result page 必须使用构造时的 outputAssetId。**

将测试页面改为：

```dart
const page = PrototypeResultPage(outputAssetId: 99);
expect(page.outputAssetId, 99);
```

通过 fake AssetService 断言播放和下载只请求 `/assets/99/download`；改变 store 中 `generation.outputAssetId` 为 96 后，页面仍请求 99。

- [ ] **Step 2: 项目卡片携带 outputAssetId，缺少 ID 不进入成品页。**

为 `PrototypeProjectSummary` 加载两个项目：completed + output 99、completed + null。断言第一个进入 `PrototypeResultPage(outputAssetId: 99)`，第二个进入编辑页并显示“成品资源不存在”，不触发播放/下载。

- [ ] **Step 3: 导航刷新和失败保留列表。**

fake coordinator 记录 `loadLibraries` 调用次数；点击“项目”“资源”导航各增加一次调用。随后让刷新抛异常，断言原 projects/assets 仍存在、`libraryStatus == SyncStatus.error`，且页面显示“重试”而不是清空列表。

- [ ] **Step 4: 运行测试确认 RED。**

```powershell
Set-Location mobile
flutter test test/prototype/prototype_generation_test.dart test/prototype/prototype_module_pages_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: 当前页面无构造参数，项目 summary 丢弃 output ID，底部导航不刷新。

### T2.2 最小实现

- [ ] **Step 5: 用不可变资源 ID 驱动 Result page。**

在 `PrototypeResultPage` 增加：

```dart
const PrototypeResultPage({super.key, required this.outputAssetId});
final int? outputAssetId;
```

将 `_remoteVideo`、`_loadVideo`、`_ensureDownloaded`、`_download`、`_share` 的参数删除，统一读取 `widget.outputAssetId`。ID 为 null 时显示“成品资源不存在或已过期”，不显示 completed 播放入口。生成页跳转和项目卡片跳转都传入各自响应中的 output ID。

- [ ] **Step 6: 保留列表并在进入、完成后刷新。**

`PrototypeProjectSummary` 增加 `final int? outputAssetId`，`loadRemoteLibraries()` 映射 `project.outputAssetId`。`PrototypeShell` 导航回调改为：

```dart
onDestinationSelected: (value) {
  final store = ref.read(prototypeStoreProvider.notifier);
  store.selectTab(value);
  if (value == 1 || value == 2) unawaited(store.loadRemoteLibraries());
},
```

生成完成已有 `await loadRemoteLibraries()` 保留。catch 只更新 `libraryStatus/libraryError`，不得将 projects/assets 设为空。

- [ ] **Step 7: 有旧数据时显示错误和重试，不隐藏旧卡片。**

`PrototypeProjectsPage`、`PrototypeResourcesPage` 在有数据且状态 error 时先显示 `_LibraryError`，再继续渲染旧列表。`_SimplePage` 使用 Flutter 原生 `RefreshIndicator` 包裹 `ListView`，不增加依赖。

### T2.3 验证与提交

- [ ] **Step 8: 运行定向测试。**

```powershell
flutter test test/prototype/prototype_generation_test.dart test/prototype/prototype_module_pages_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: PASS；任务 96/99 不复用播放器/下载文件，生成后项目在内存列表首位，刷新失败保留旧列表。

- [ ] **Step 9: 提交 T2。**

```powershell
git add mobile/lib/features/prototype/pages/prototype_generation_pages.dart mobile/lib/features/prototype/pages/prototype_library_pages.dart mobile/lib/features/prototype/prototype_shell.dart mobile/lib/features/prototype/prototype_state.dart mobile/test/prototype/prototype_generation_test.dart mobile/test/prototype/prototype_module_pages_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart
git commit -m "fix(mobile): bind results to immutable output assets"
```

---

## 3. T3：Backend 资源列表、永久素材首帧和历史补帧

**Files:**

- Modify: `backend/app/api/assets.py:1-130,208-304`
- Modify: `backend/app/schemas/asset.py:83-116`
- Modify: `backend/app/assets/preparation_service.py:70-234`
- Modify: `backend/app/api/worker.py:173-244,731-748`
- Modify: `backend/app/maintenance.py:1-166`
- Test: `backend/tests/test_assets.py`
- Test: `backend/tests/test_worker.py`

### T3.1 先写失败测试

- [ ] **Step 1: 资源列表包含临时 source video，但排除 source audio/output。**

构造同一用户的永久 voice/avatar/material、临时 `source/video`、临时 `source/audio` 和 output，调用 `GET /assets`，断言只返回前三类永久资源及临时 source video；跨用户资源不返回。

- [ ] **Step 2: 图片无 preview 时使用自身对象签名 URL。**

```python
response = AssetResponse.from_asset(image_asset, storage)
assert response.thumbnail_url == "https://storage.test/users/1/assets/image.jpg"
```

- [ ] **Step 3: material video 缺 preview 会排队，已有 preview 幂等。**

调用 `POST /assets/{id}/prepare`：首次返回 202 且 task operation 为 `material_preview`；已有 `preview_object_key` 时返回 200，不创建第二个任务。补帧命令只选未删除、永久 material/video、preview null 的资源。

- [ ] **Step 4: 运行测试确认 RED。**

```powershell
Set-Location backend
pytest tests/test_assets.py tests/test_worker.py -k "temporary_source or image_thumbnail or material_preview or backfill" -q
```

Expected: 当前列表排除所有 temporary，图片无 fallback，prepare 只接受 avatar/voice。

### T3.2 最小实现

- [ ] **Step 5: 资源列表使用单一过滤条件。**

```python
library_filter = or_(
    and_(Asset.is_temporary.is_(False),
         Asset.asset_role.in_(LIBRARY_ROLES)),
    and_(Asset.is_temporary.is_(True),
         Asset.asset_role == AssetRole.SOURCE,
         Asset.asset_type == AssetType.VIDEO),
)
```

将其与 owner、未删除条件组合，并保持 `created_at DESC, id DESC`。

- [ ] **Step 6: 图片 thumbnail fallback。**

在 `AssetResponse.from_asset()` 中，preview key 优先；没有 preview 且 `asset_type == IMAGE` 时，对 `asset.s3_key` 生成短期签名 URL。

- [ ] **Step 7: 扩展 preparation service 到 material_preview。**

`_preparation_reference()` 接受 `material_preview`；`current_preparation_asset()` 要求 Material + Video。`prepare_asset()` 对 material video 使用：

```python
if asset.status == AssetPreparationStatus.READY and asset.preview_object_key:
    return None
capability, operation = "avatar", "material_preview"
```

不得要求 voice reference。结算 `material_preview` 必须校验 `users/{owner}/assets/previews/{asset.id}.jpg`；成功设置 READY + preview，失败保持 material READY 以允许重试。

- [ ] **Step 8: 增加历史视频补帧维护命令。**

在 `maintenance.py` 增加 `run_material_preview_backfill_command()`，用 `select + with_for_update(skip_locked=True) + limit(batch_size)` 选择缺 preview 的永久 material/video，逐个复用 `prepare_asset(..., voice_reference_text=None)`，一次 commit 并返回 `selected/queued/skipped/failed`。CLI 名称为 `backfill-material-previews`。

### T3.3 验证与提交

- [ ] **Step 9: 运行 Backend 定向测试。**

```powershell
pytest tests/test_assets.py tests/test_worker.py tests/projects/test_temporary_asset_cleanup.py -q
```

Expected: PASS；source video 可见、source audio 不可见，图片/视频有 preview URL，历史补帧可重复执行。

- [ ] **Step 10: 提交 T3。**

```powershell
git add backend/app/api/assets.py backend/app/schemas/asset.py backend/app/assets/preparation_service.py backend/app/api/worker.py backend/app/maintenance.py backend/tests/test_assets.py backend/tests/test_worker.py backend/tests/projects/test_temporary_asset_cleanup.py
git commit -m "feat(backend): prepare and expose previewable video materials"
```

---

## 4. T4：GPU Worker 永久素材首帧和远程抖音一次下载上传

**Files:**

- Modify: `gpu_worker/worker/task_handlers.py:131-199,270-386`
- Modify: `gpu_worker/worker/storage.py:100-149`
- Modify: `gpu_worker/tests/test_task_handlers.py`
- Modify: `gpu_worker/tests/test_remote_asr_performance.py`

### T4.1 先写失败测试

- [ ] **Step 1: material_preview 只下载、抽第一帧、上传一次。**

用 fake storage 和 `extract_first_frame` 注入，断言 `HANDLERS["avatar"]` 在 operation `material_preview` 下返回 `valid: true`、预览键正确，并且不调用 `avatar_quality_validator`。

- [ ] **Step 2: 远程 ASR 返回完整视频/首帧字段，并只下载一次。**

断言 backend get、download、Whisper 各一次，并断言：

```python
assert result["source_video_s3_key"] == "outputs/imports/users/5/projects/31/tasks/42/source.mp4"
assert result["preview_object_key"] == "outputs/imports/users/5/projects/31/tasks/42/preview.jpg"
assert result["source_video_mime_type"] == "video/mp4"
assert result["source_video_size_bytes"] > 0
```

- [ ] **Step 3: 上传/ASR 任一失败会清理已上传对象。**

fake `upload_to_s3` 第二次抛错，断言 `delete_from_s3` 收到已成功对象键；临时目录结束后为空。

- [ ] **Step 4: 运行测试确认 RED。**

```powershell
Set-Location gpu_worker
pytest tests/test_task_handlers.py tests/test_remote_asr_performance.py -k "material_preview or source_video or upload_cleanup" -q
```

Expected: 当前远程 ASR 没有上传对象，avatar handler 不识别 material_preview。

### T4.2 最小实现

- [ ] **Step 5: 为 StorageClient 增加异步删除。**

```python
async def delete_from_s3(self, s3_key: str) -> None:
    await asyncio.to_thread(
        self._get_s3_client().delete_object,
        Bucket=self.bucket,
        Key=s3_key,
    )
```

不得记录 secret、签名 URL 或完整 query。

- [ ] **Step 6: 添加 material_preview 分支。**

`_handle_material_preview()` 通过租约下载视频，使用注入函数或 FFmpeg 第一帧命令，上传到 `users/{owner}/assets/previews/{asset}.jpg`，返回：

```python
{"valid": True,
 "validation_result": {"media_type": "video"},
 "preview_object_key": preview_object_key}
```

不运行人脸质检。

- [ ] **Step 7: 远程 ASR 一次下载后并行上传。**

严格读取正整数 `owner_user_id`、`project_id`；下载后提取 audio/first frame。Whisper 与以下上传同时运行：

```python
video_key = f"outputs/imports/users/{owner}/projects/{project}/tasks/{ctx.task_id}/source.mp4"
preview_key = f"outputs/imports/users/{owner}/projects/{project}/tasks/{ctx.task_id}/preview.jpg"
upload_results = await asyncio.gather(
    ctx.storage.upload_to_s3(video_path, video_key, "video/mp4"),
    ctx.storage.upload_to_s3(first_frame_path, preview_key, "image/jpeg"),
    return_exceptions=True,
)
```

任一分支失败时删除已成功键并抛错。成功返回 text、两个 key、size、MIME、filename、timings；finally 删除本地视频、音频和首帧。

### T4.3 验证与提交

- [ ] **Step 8: 运行 Worker 定向测试。**

```powershell
pytest tests/test_task_handlers.py tests/test_remote_asr_performance.py tests/test_remote_media.py -q
```

Expected: PASS；一次解析、一次下载、并行上传、失败清理和临时目录清理均有证据。

- [ ] **Step 9: 提交 T4。**

```powershell
git add gpu_worker/worker/task_handlers.py gpu_worker/worker/storage.py gpu_worker/tests/test_task_handlers.py gpu_worker/tests/test_remote_asr_performance.py gpu_worker/tests/test_remote_media.py
git commit -m "feat(worker): upload remote source video and material previews once"
```

---

## 5. T5：Backend 远程 ASR 结算和临时对象生命周期

**Files:**

- Modify: `backend/app/imports/media.py:174-232`
- Modify: `backend/app/api/worker.py:131-170,599-649`
- Modify: `backend/app/services/temporary_asset_cleanup.py:27-124`
- Test: `backend/tests/imports/test_prepare_route.py`
- Test: `backend/tests/test_worker.py`
- Test: `backend/tests/projects/test_temporary_asset_cleanup.py`

### T5.1 先写失败测试

- [ ] **Step 1: 远程 ASR 创建任务时携带 owner。**

断言 `prepare_remote_douyin_import()` 的 `task.input_data` 包含 `owner_user_id`、`project_id` 和 `remote_douyin`，且 `asset_ids` 仍为空。

- [ ] **Step 2: 完成远程 ASR 会创建临时 source video。**

用完整 Worker 输出调用 `_settle_remote_asr_output()`，断言创建 Asset：

```python
assert asset.owner_user_id == task.owner_user_id
assert asset.project_id == project.id
assert asset.asset_role is AssetRole.SOURCE
assert asset.asset_type is AssetType.VIDEO
assert asset.is_temporary is True
assert asset.s3_key == expected_source_key
assert asset.preview_object_key == expected_preview_key
assert json.loads(project.config_json)["source_video_asset_id"] == asset.id
```

缺少字段、跨项目键、`..`、错误 task ID 或跨用户前缀必须返回 400，且不创建 Asset。

- [ ] **Step 3: ASR 结算不得立即删除临时源；视频生成成功才清理主对象和预览。**

先结算 completed ASR，断言两个 OSS 对象仍存在；再结算 completed `video_generation`，断言两个对象删除、Asset `is_deleted=True`，且项目配置仅在仍指向该 Asset 时删除 `source_video_asset_id`。失败生成保留对象。

- [ ] **Step 4: 运行测试确认 RED。**

```powershell
Set-Location backend
pytest tests/imports/test_prepare_route.py tests/test_worker.py tests/projects/test_temporary_asset_cleanup.py -k "remote_asr_asset or temporary_source or preview_object" -q
```

Expected: 当前 remote ASR 不创建 Asset，cleanup 会对所有 completed task 尝试清理，且只删除主对象。

### T5.2 最小实现

- [ ] **Step 5: 加入严格对象键校验和 Asset 结算。**

在 `_settle_remote_asr_output()` 构造唯一允许键：

```python
prefix = (
    f"outputs/imports/users/{task.owner_user_id}/"
    f"projects/{project_id}/tasks/{task.id}/"
)
expected_video = prefix + "source.mp4"
expected_preview = prefix + "preview.jpg"
if output_data.get("source_video_s3_key") != expected_video:
    raise HTTPException(status_code=400, detail="invalid remote source video key")
if output_data.get("preview_object_key") != expected_preview:
    raise HTTPException(status_code=400, detail="invalid remote preview key")
```

同时验证 size 为正整数、MIME 为 `video/mp4`、filename 不含 `/`、`\\` 或 `..`。在同一事务创建 temporary source video Asset，写回 `source_video_asset_id` 和 script。

- [ ] **Step 6: 远程结算失败时清理本任务已声明对象。**

`complete_task()` 只对已经通过精确键校验的当前任务对象调用 StorageService 删除；非法/跨租户键不执行删除，然后 rollback 并返回原错误。

- [ ] **Step 7: 临时清理只在成功视频生成后执行。**

`cleanup_settled_task_assets()` 入口条件固定为：

```python
if task.status is not TaskStatus.COMPLETED:
    return
if task.required_capability != "video_generation":
    return
```

每个 Asset 先校验主键属于 owner/project 精确前缀，再删除 `s3_key` 和 `preview_object_key`；对象不存在按成功处理。两个删除完成后才软删除 Asset。项目配置只在 `source_video_asset_id == asset.id` 时清除，避免覆盖后来导入的新源。

### T5.3 验证与提交

- [ ] **Step 8: 运行 Backend 结算/清理矩阵。**

```powershell
pytest tests/imports/test_prepare_route.py tests/test_worker.py tests/projects/test_temporary_asset_cleanup.py tests/security/test_tenant_isolation.py -q
```

Expected: PASS；ASR 临时源可预览，生成成功立即清理，失败保留重试资源，跨租户/非法前缀拒绝。

- [ ] **Step 9: 提交 T5。**

```powershell
git add backend/app/imports/media.py backend/app/api/worker.py backend/app/services/temporary_asset_cleanup.py backend/tests/imports/test_prepare_route.py backend/tests/test_worker.py backend/tests/projects/test_temporary_asset_cleanup.py
git commit -m "fix(backend): settle and clean temporary remote source assets safely"
```

---

## 6. T6：声音样本只提取音色，参考文本使用 Whisper 实际转写

**Files:**

- Modify: `backend/app/assets/preparation_service.py:131-234`
- Modify: `backend/app/api/worker.py:173-244,731-748`
- Modify: `gpu_worker/worker/task_handlers.py:388-476`
- Modify: `mobile/lib/features/prototype/pages/prototype_voice_record_page.dart:139-153,366-393`
- Modify: `mobile/lib/features/prototype/prototype_state.dart:1052-1061,1187-1321`
- Test: `backend/tests/test_assets.py`, `backend/tests/test_worker.py`
- Test: `gpu_worker/tests/test_task_handlers.py:1116-1457`
- Test: `mobile/test/prototype/prototype_voice_record_page_test.dart`
- Test: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

### T6.1 先写失败测试

- [ ] **Step 1: 任意清晰录音通过，不比较固定文案。**

将 GPU 旧 mismatch 测试改为：输入提示文案 A、Whisper 实际文本 B，断言 `valid is True`、`voice_reference_text == B`，且不出现“朗读内容与参考文案不一致”。增加 Whisper 返回空文本测试，错误为“未检测到清晰人声，请重新录制”。

- [ ] **Step 2: Backend voice settlement 持久化实际转写。**

Worker 输出 `voice_reference_text: "实际朗读原文"` 时，断言 voice Asset 的字段等于该值；缺少字段时结算失败。

- [ ] **Step 3: Flutter 提交不再携带固定参考文案。**

Widget test 断言页面仍显示固定文案作为“可选朗读提示”，但 fake upload/prepare 请求不包含 `voice_reference_text`；ready 响应的 `voiceReferenceText` 被写入 draft 并用于后续 generation。

- [ ] **Step 4: 运行测试确认 RED。**

```powershell
python -m pytest gpu_worker/tests/test_task_handlers.py -k "voice_prepare" -q
Set-Location mobile
flutter test test/prototype/prototype_voice_record_page_test.dart test/prototype/prototype_remote_coordinator_test.dart
Set-Location ..
```

Expected: 当前 Worker 拒绝 B，Backend 不保存实际文本，Flutter 发送固定文案。

### T6.2 最小实现

- [ ] **Step 5: Backend 不再要求 voice_reference_text。**

在 `prepare_asset()` 删除 voice reference 非空校验和 payload 写入；`AssetPrepareRequest.voice_reference_text` 保留可选以兼容旧客户端，但新客户端不发送。

- [ ] **Step 6: Worker 使用 Whisper 实际转写。**

`_handle_voice_prepare()` 保留现有音频质检；质检通过后调用已加载 Whisper：

```python
try:
    transcription = await asyncio.to_thread(
        asr.transcribe, audio_path=audio_path, language="zh", word_timestamps=False
    )
except ValueError as error:
    if str(error) == "未检测到语音":
        return {"valid": False, "validation_result": {
            **result_dict, "error_message": "未检测到清晰人声，请重新录制"
        }}
    raise
actual_text = str(getattr(transcription, "text", "")).strip()
if not actual_text:
    return {"valid": False, "validation_result": {
        **result_dict, "error_message": "未检测到清晰人声，请重新录制"
    }}
return {
    "valid": True,
    "voice_reference_text": actual_text,
    "validation_result": result_dict,
}
```

删除 `assert_tts_content_matches()` 在 voice_prepare 中的调用；该函数只保留给最终每段 TTS 内容完整性校验。

- [ ] **Step 7: Backend 结算保存 Worker 文本。**

`_settle_asset_preparation_output()` 对 `voice_prepare` + `valid=True` 强制 `voice_reference_text` 为非空字符串并写入 `asset.voice_reference_text`；其他 operation 不读取该字段。

- [ ] **Step 8: Flutter 录音与生成使用返回文本。**

录音页面把固定文案标题改为“可选朗读提示”，调用：

```dart
await ref.read(prototypeStoreProvider.notifier).submitVoiceRecording(file);
```

`submitVoiceRecording(File file)` 调用 `uploadAsset(..., voiceReferenceText: null)`；ready 后 `_adoptReadyVoice(asset)` 必须读取 `asset.voiceReferenceText`，为空则抛出“声音转写不可用，请重新录制”。`startConfiguredGeneration()` 只能发送已选 Asset 的实际 reference，不得 fallback 到固定提示文案。

### T6.3 验证与提交

- [ ] **Step 9: 运行三端声音契约测试。**

```powershell
python -m pytest gpu_worker/tests/test_task_handlers.py -k "voice_prepare" -q
Set-Location backend
python -m pytest tests/test_assets.py tests/test_worker.py -k "voice_prepare or voice_reference" -q
Set-Location ../mobile
flutter test test/prototype/prototype_voice_record_page_test.dart test/prototype/prototype_remote_coordinator_test.dart
Set-Location ..
```

Expected: 任意清晰朗读通过，实际转写贯穿 Asset -> draft -> generation；最终 TTS 内容完整性测试继续通过。

- [ ] **Step 10: 提交 T6。**

```powershell
git add backend/app/assets/preparation_service.py backend/app/api/worker.py gpu_worker/worker/task_handlers.py mobile/lib/features/prototype/pages/prototype_voice_record_page.dart mobile/lib/features/prototype/prototype_state.dart backend/tests/test_assets.py backend/tests/test_worker.py gpu_worker/tests/test_task_handlers.py mobile/test/prototype/prototype_voice_record_page_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart
git commit -m "fix: derive voice reference text from whisper transcription"
```

---

## 7. T7：字幕字号保护、短语级无标点单行和全屏素材回归

**Files:**

- Modify: `gpu_worker/worker/generation.py:167-236`
- Modify: `gpu_worker/worker/media/captions.py:23-65`
- Test: `gpu_worker/tests/media/test_captions.py`
- Test: `gpu_worker/tests/media/test_storyboard.py`
- Test: `gpu_worker/tests/integration/test_generation_contract.py`

### T7.1 先写失败测试

- [ ] **Step 1: Worker 对 28/非法字号使用 72。**

断言 `_caption_events(..., {"font_size": 28})[0].font_size == 72`、非法字符串也为 72、96 保持 96、121 被限制为 120。

- [ ] **Step 2: 字幕短语按所有标点切分且一行。**

断言 `split_caption_phrases("你好，我是xm。很高兴认识你！") == ["你好", "我是xm", "很高兴认识你"]`；每个 `CaptionEvent.text` 不含标点、不含换行、显示宽度不超过 32；最后一个 event 的 `end_ms` 精确等于 speech interval 结束。

- [ ] **Step 3: 全屏素材仍完整插入并保留原声。**

在现有 storyboard contract 测试中增加 `digital-human -> fullscreen video with audio -> digital-human`，断言素材 interval 不生成数字人字幕、视频有音频流、前后 interval 连续且回切不跳过。

- [ ] **Step 4: 运行测试确认 RED。**

```powershell
Set-Location gpu_worker
pytest tests/media/test_captions.py tests/media/test_storyboard.py tests/integration/test_generation_contract.py -q
```

Expected: Worker 仍接受 28，旧字幕测试与素材回切测试失败。

### T7.2 最小实现

- [ ] **Step 5: 统一字号保护。**

在 `_caption_events()` 使用：

```python
raw_size = config.get("font_size", 72)
font_size = (
    72 if type(raw_size) not in {int, float} or raw_size < 56
    else min(120, round(raw_size))
)
```

不修改颜色、模板、位置和 TTS 验证。

- [ ] **Step 6: 保留短语宽度切分并验证时间覆盖。**

字幕先用 `split_caption_phrases()` 去除标点；用 `caption_display_width()` 累计权重分配短语起止时间；末段强制使用 interval end，禁止生成 `\\n`。

- [ ] **Step 7: 只修复已证实的全屏素材回归。**

检查 `_expand_speech_configs()` 只在非源句尾删除 `insert_asset_id`，`build_storyboard()` 对每个 `insert_asset_id` 创建一次素材 interval，`_render_scenes()` 不在 storyboard 非空时再次渲染同一 scene。若失败测试显示 silent skip，只增加抛错，不重写已验收的 storyboard 算法。

### T7.3 验证与提交

- [ ] **Step 8: 运行字幕/Storyboard 定向测试。**

```powershell
Set-Location gpu_worker
pytest tests/media/test_captions.py tests/media/test_storyboard.py tests/integration/test_generation_contract.py tests/tts/test_content_integrity.py -q
Set-Location ..
```

Expected: 字幕正常字号、无标点、单行、与语音区间对齐；全屏视频保留原声并回切；最终 TTS 完整性不回退。

- [ ] **Step 9: 提交 T7。**

```powershell
git add gpu_worker/worker/generation.py gpu_worker/worker/media/captions.py gpu_worker/tests/media/test_captions.py gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/tts/test_content_integrity.py
git commit -m "fix: enforce readable synchronized captions and fullscreen regression"
```

---

## 8. T8：本地统一候选、静态检查和 Android release 构建

**Files:**

- Verify only；若发现回归，先新增失败测试，再做最小 follow-up commit。

- [ ] **Step 1: 检查候选改动边界。**

```powershell
git diff --check 665f46a48c4b0dae506d585b96b1cd57a3aecba5 HEAD
git status --short
git diff --name-only 665f46a48c4b0dae506d585b96b1cd57a3aecba5 HEAD
```

Expected: 只出现本计划列出的 `backend/**`、`gpu_worker/**`、`mobile/**` 和计划文档；无 `.env`、AccessKey、APK 或诊断文件。

- [ ] **Step 2: 运行 Backend 全量门禁。**

```powershell
Set-Location backend
python -m pytest tests -q
python -m mypy app
Set-Location ..
```

Expected: exit 0；记录 passed/skipped 数量。

- [ ] **Step 3: 运行 Worker 全量门禁。**

```powershell
python -m pytest gpu_worker/tests -q
```

Expected: exit 0；现有 TTS 内容完整性、25fps、目标帧数、完整解码和 A/V 门禁继续通过。

- [ ] **Step 4: 运行 Flutter 分析和全量测试。**

```powershell
Set-Location mobile
flutter pub get
flutter analyze --no-fatal-infos --no-fatal-warnings
flutter test --reporter expanded
Set-Location ..
```

Expected: analyze exit 0、测试全通过；不得跳过失败测试。

- [ ] **Step 5: 构建本地 release APK。**

```powershell
Set-Location mobile
flutter build apk --release
Get-FileHash build/app/outputs/flutter-apk/app-release.apk -Algorithm SHA256
Set-Location ..
```

Expected: 构建成功；记录 applicationId、versionName/versionCode、APK SHA-256。签名凭证不进入日志或 Git。

- [ ] **Step 6: 本地候选报告。**

报告每条命令、exit code、通过/跳过数、候选 HEAD、变更文件和未执行的 ECS/RTX/生产操作。只有本地 G1 全通过才申请 T9。

---

## 9. T9：ECS green 隔离部署（单独批准）

- [ ] **Step 1: 等待明确批准。**

批准文本必须写明候选 commit 并允许 ECS green 隔离端口部署；T8 不自动获得该权限。本候选没有新 migration，不执行数据库结构变更。

- [ ] **Step 2: 迁移前只读记录。**

通过现有 SSH/部署脚本只读记录 `alembic current`、`alembic heads`、数据库备份 artifact、ECS green 容器镜像/commit；确认 current 与唯一 head 一致，不运行 `alembic upgrade`。不得删除数据库、不得切换正式 Caddy 入口。

- [ ] **Step 3: 部署 green 并执行 API 硬闸门。**

依次验证 health、登录、`GET /projects` 当前成品排序、`GET /assets` 临时 source video/封面、任意录音 voice settlement、material preview backfill、成功生成清理主对象和预览；跨用户和非法对象键测试必须通过。失败即停止 green，不进入 T10。

---

## 10. T10：RTX 隔离候选与真实短尾 E2E（单独批准）

- [ ] **Step 1: 等待 RTX 候选批准。**

批准必须指定候选 commit、当前正式 Worker commit/PID、仅 TERM 停止、失败恢复命令；不得使用 KILL/pkill/killall，不修改正式 ECS。

- [ ] **Step 2: 启动候选并验证注册链路。**

验证候选 cwd/commit、Python/env、模型加载、health、ECS register、claim、heartbeat。任一失败立即 TERM 停止并恢复旧 Worker。

- [ ] **Step 3: 执行两轮真实输入。**

使用同一抖音短尾输入、同一数字人、同一声音和一个全屏视频，两轮都验证：只下载一次；ASR 当前文本；临时 source video/首帧存在；声音任意朗读 reference；任务 completed；OSS 主对象+preview；最终视频 1080×1920、25fps、目标帧数、完整解码、A/V 差值 ≤120ms；数字人→全屏原声→数字人，素材区无数字人字幕。

- [ ] **Step 4: 失败回滚。**

健康、注册、领取、生成、OSS、媒体任何一项失败，TERM 停止候选并使用原 env/Python/runtime 恢复正式 Worker；不做生产切换。

---

## 11. T11：Android 真机最终验收（单独批准）

- [ ] **Step 1: 安装候选 APK。**

确认已连接且解锁的设备 serial；记录 APK SHA-256/applicationId/version。除非用户另行批准，不清除用户数据。

- [ ] **Step 2: 按用户路径验收。**

1. 导入新的抖音链接，文案来自当前链接且不二次下载；素材库短暂出现带首帧的 source video。
2. 文案按 `。！？` 生成卡片，逗号/分号/长度不拆卡片。
3. 任意清晰朗读录音成功，Asset 返回 Whisper 实际 reference text，生成请求使用该文本。
4. 数字人首帧、声音播放、永久图片/视频封面和预览均可用。
5. 立即生成后无需退出 App，项目列表最新成品在顶部；成品 ID、时长和画面属于当前项目。
6. 字幕正常字号、单行、无标点、按短语与语音同步；全屏视频保留原声并回切。
7. 成品可播放、保存到系统相册/文件管理；下载文件对应当前 output asset。
8. 成功后临时抖音 source video 从资源库和 OSS 消失；生成失败时保留以便重试。

- [ ] **Step 3: 记录用户亲自验收结果。**

只有用户明确回复真机验收通过，才把本批功能写入项目记忆；此前不得声明上线完成。

---

## 12. T12：生产切换（最后单独批准）

- [ ] **Step 1: 提交切换申请。**

中文报告必须包含：统一候选 commit、Backend/Worker/Flutter 全量测试、ECS green 证据、RTX 两轮 E2E、APK SHA-256、真机结果、当前生产回滚 commit/PID。没有明确批准不修改正式 Caddy/API/Worker。

- [ ] **Step 2: 按批准顺序切换并逐步 smoke。**

先 ECS green -> 正式入口，再 RTX Worker；每一步单独 health、register、claim、最小生成、OSS 和手机列表 smoke。失败立即恢复记录的旧版本，不自动 downgrade 数据库。

- [ ] **Step 3: 生成最终验收报告。**

报告分别列出已完成、未完成、阻塞点、真实耗时、媒体质量、OSS 清理、手机播放/相册证据和回滚状态；任何未通过硬闸门都明确标记为未上线。

---

## 13. 计划自审

- **规格覆盖：** T1 新导入/卡片，T2 成品绑定/刷新，T3 永久与临时资源预览，T4 一次下载并行上传，T5 结算与清理，T6 任意录音实际转写，T7 字幕和全屏回归，T8–T12 全部验收闸门。
- **数据库范围：** 不新增表或列；只复用 `project_id`、`is_temporary`、`preview_object_key`、`voice_reference_text`。
- **安全范围：** 所有对象键按 owner/project/task 精确校验；不记录签名 URL、Token、AccessKey 或 Secret；失败只清理已验证属于当前任务的对象。
- **质量范围：** 保留最终 TTS 内容完整性、25fps、目标帧数、完整解码和 A/V 门禁；不改已验收的抖音解析、Qwen、Whisper 参数、CosyVoice 和 LstmSync 算法。
- **占位符检查：** 每个代码变更都有文件、测试、RED、GREEN、提交命令和预期结果。
- **类型一致性：** Worker `voice_reference_text` -> Backend Asset -> Flutter `voiceReferenceText`；远程 `source_video_s3_key/preview_object_key` -> Backend temporary source Asset -> Flutter `thumbnailUrl`；Project `output_asset_id` -> `PrototypeProjectSummary.outputAssetId` -> `PrototypeResultPage.outputAssetId`。
