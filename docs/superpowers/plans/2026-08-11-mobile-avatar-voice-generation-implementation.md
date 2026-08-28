# Kouboo 手机端数字人与声音生成闭环实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不破坏现有抖音导入、Whisper、Qwen、CosyVoice、LstmSync 和 FFmpeg 链路的前提下，完成数字人首帧选择、声音试听、手机录音克隆、资源异步质检，并在隔离候选环境和 Android 真机上生成真实口播视频。

**Architecture:** Asset 继续作为唯一资源实体；ECS 为 Asset 增加准备状态、首帧对象和质检结果，并通过现有 Task 租约向 RTX 派发资源准备操作。为避免 Worker 能力注册和任务类型迁移，本计划复用已注册的 `avatar` 与 `tts` capability，在任务 payload 中使用 `operation: avatar_prepare` 或 `operation: voice_prepare` 区分资源准备与原有生成。Flutter 只负责上传、轮询、展示签名 URL、试听和录音，最终生成仍使用现有 `video_generation`。

**Tech Stack:** FastAPI、SQLAlchemy 2、Alembic、PostgreSQL、Redis、PyTorch/FFmpeg、Flutter/Riverpod、Android 原生录音权限、现有 OSS 私有签名 URL。

---

## 依赖图与文件边界

```text
Task 1 数据模型和迁移
  ├── Task 2 ECS 资源准备 API
  │     └── Task 3 Worker 完成结算与生成前置校验
  │           └── Task 4 RTX avatar/voice prepare handlers
  └── Task 5 Flutter Asset API 与媒体能力
        ├── Task 6 数字人选择和预览页
        └── Task 7 声音试听与录音页
              └── Task 8 原型状态、项目保存和生成接线

Task 1-8 -> Task 9 自动化测试和 APK
Task 9 -> Task 10 隔离候选部署与 Android 真机 E2E
```

代码作者责任边界：

- 后端边界：`backend/app/models`、`backend/app/schemas`、`backend/app/api/assets.py`、`backend/app/api/worker.py`、`backend/app/projects/generation_service.py`、`backend/app/services`、`backend/migrations`、`backend/tests`。
- GPU 边界：`gpu_worker/worker/task_handlers.py`、`gpu_worker/worker/capabilities/avatar`、`gpu_worker/worker/capabilities/tts`、`gpu_worker/tests`。
- Flutter 边界：`mobile/pubspec.yaml`、`mobile/lib/features/assets`、`mobile/lib/features/prototype`、`mobile/test`。
- 部署边界：`infra/compose/docker-compose.ecs.yml`、`infra/gpu/docker-compose.gpu.yml`、`docs/operations/deploy.md`；只允许在候选环境使用。

现有以下未提交文件不属于本计划，任何任务不得覆盖或回滚：

- `docs/superpowers/plans/2026-08-11-rtx-ephemeral-douyin-asr-implementation.md`
- `mobile/lib/features/prototype/pages/prototype_extract_page.dart`
- `mobile/test/prototype/prototype_module_pages_test.dart`
- `mobile/windows/flutter/generated_plugin_registrant.cc`
- `mobile/windows/flutter/generated_plugins.cmake`

## Task 1: Asset 准备状态、质检字段和迁移

**Files:**
- Modify: `backend/app/models/asset.py`
- Modify: `backend/app/schemas/asset.py`
- Create: `backend/migrations/versions/k8l9m0n1o234_add_asset_preparation_fields.py`
- Test: `backend/tests/test_migrations.py`
- Test: `backend/tests/test_assets.py`

- [ ] **Step 1: 写迁移失败测试**

在 `backend/tests/test_migrations.py` 增加测试，使用当前测试数据库执行升级后断言 `assets` 存在 `status`、`preview_object_key`、`validation_result`、`voice_reference_text` 四列；降级后四列不存在，再次升级恢复。测试还断言旧 Asset 的 `status` 为 `ready`。

- [ ] **Step 2: 运行迁移测试确认失败**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\backend
pytest tests/test_migrations.py -k asset_preparation -q
```

预期：FAIL，因为迁移文件和模型字段尚不存在。

- [ ] **Step 3: 实现模型和 Alembic 迁移**

在 `Asset` 模型加入：

```python
class AssetPreparationStatus(str, enum.Enum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"

status: Mapped[AssetPreparationStatus] = mapped_column(
    Enum(AssetPreparationStatus, native_enum=False, length=20),
    nullable=False,
    index=True,
    default=AssetPreparationStatus.READY,
    server_default=AssetPreparationStatus.READY.value,
)
preview_object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
validation_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
voice_reference_text: Mapped[str | None] = mapped_column(Text, nullable=True)
```

迁移 `k8l9m0n1o234` 的 `down_revision` 固定为 `j7k8l9m0n123`，新增列时为 `status` 设置 `server_default="ready"`，保证旧数据立即可用；`downgrade()` 按相反顺序删除索引和列。`AssetResponse` 使用 `status`、`validation_result` 和 `voice_reference_text`，不要直接序列化 `preview_object_key`。

- [ ] **Step 4: 运行迁移和资源 schema 测试确认通过**

```powershell
pytest tests/test_migrations.py -k asset_preparation -q
pytest tests/test_assets.py -q
```

预期：新增测试和原有资源测试全部 PASS。

- [ ] **Step 5: 提交独立后端数据变更**

```powershell
git add backend/app/models/asset.py backend/app/schemas/asset.py backend/migrations/versions/k8l9m0n1o234_add_asset_preparation_fields.py backend/tests/test_migrations.py backend/tests/test_assets.py
git commit -m "feat: track asset preparation state"
```

## Task 2: ECS 资源准备 API、签名首帧和幂等状态

**Files:**
- Modify: `backend/app/api/assets.py`
- Modify: `backend/app/schemas/asset.py`
- Create: `backend/app/assets/preparation_service.py`
- Test: `backend/tests/test_assets.py`
- Test: `backend/tests/security/test_tenant_isolation.py`

- [ ] **Step 1: 写 `/assets/{id}/prepare` 失败测试**

在 `backend/tests/test_assets.py` 增加五个 API 场景：新建 avatar/voice Asset 初始为 `processing` 且 `validation_result.phase=uploading`；当前用户的 avatar 资源创建 `avatar` + `operation=avatar_prepare` 任务并返回 202；voice 资源保存 `voice_reference_text` 并创建 `tts` + `operation=voice_prepare` 任务；`processing` 且 phase 为 `queued` 时重复调用返回保存的 task ID；`ready` 重复调用不创建新任务。对错误类型断言 400。

在 `backend/tests/security/test_tenant_isolation.py` 增加跨用户准备资源断言：返回 404，任务数量不增加。

- [ ] **Step 2: 运行 API 测试确认失败**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\backend
pytest tests/test_assets.py -k prepare -q
pytest tests/security/test_tenant_isolation.py -k prepare -q
```

预期：FAIL，因为当前没有通用准备路由和状态字段结算。

- [ ] **Step 3: 实现准备服务和路由**

在 `preparation_service.py` 定义只接收已加载的当前用户 Asset 的函数：

```python
async def prepare_asset(
    db: AsyncSession,
    *,
    asset: Asset,
    owner_user_id: int,
    voice_reference_text: str | None,
) -> Task | None:
    if asset.owner_user_id != owner_user_id or asset.is_deleted:
        raise LookupError("asset not found")
    if asset.asset_role == AssetRole.AVATAR and asset.asset_type != AssetType.VIDEO:
        raise ValueError("avatar asset must be a video")
    if asset.asset_role == AssetRole.VOICE and asset.asset_type != AssetType.AUDIO:
        raise ValueError("voice asset must be audio")
    if asset.asset_role not in {AssetRole.AVATAR, AssetRole.VOICE}:
        raise ValueError("asset is not preparable")
    if asset.status == AssetPreparationStatus.READY:
        return None
    phase = (asset.validation_result or {}).get("phase")
    if asset.status == AssetPreparationStatus.PROCESSING and phase == "queued":
        return None
    asset.status = AssetPreparationStatus.PROCESSING
    asset.validation_result = None
    if asset.asset_role == AssetRole.VOICE:
        reference = (voice_reference_text or asset.voice_reference_text or "").strip()
        if not reference:
            raise ValueError("voice_reference_text is required")
        asset.voice_reference_text = reference
    capability = "avatar" if asset.asset_role == AssetRole.AVATAR else "tts"
    operation = "avatar_prepare" if asset.asset_role == AssetRole.AVATAR else "voice_prepare"
    return await TaskDispatcher(db, owner_user_id).dispatch(
        capability=capability,
        payload={"operation": operation, "asset_id": asset.id,
                 "owner_user_id": owner_user_id,
                 **({"voice_reference_text": asset.voice_reference_text}
                    if asset.asset_role == AssetRole.VOICE else {})},
        asset_ids=(asset.id,),
    )
```

Use the existing `TaskDispatcher`; do not add a second queue. `create_asset_upload_url()` must create avatar/voice resources with `status=processing` and `validation_result={"phase":"uploading"}`; other roles keep the legacy `ready` default. After dispatch, save `validation_result={"phase":"queued","task_id":task.id}`. A repeated request with phase `queued` returns that task ID without dispatching. Add `POST /assets/{asset_id}/prepare` to `backend/app/api/assets.py`, commit the Asset state and task atomically, and return `asset_id`, `status`, and `task_id`. `AssetResponse` must generate `thumbnail_url` only when `preview_object_key` exists by signing that object key through the existing storage service.

- [ ] **Step 4: Add stable API errors and run tests**

Map validation errors to `{"code":"INVALID_ASSET_ROLE","message":"资源类型不支持准备","retryable":false}` and keep internal exception text out of responses. Run:

```powershell
pytest tests/test_assets.py -q
pytest tests/security/test_tenant_isolation.py -k prepare -q
```

预期：准备、幂等和跨用户测试 PASS；原有资产上传、下载、删除测试不回归。

- [ ] **Step 5: 提交 ECS 资源准备 API**

```powershell
git add backend/app/api/assets.py backend/app/schemas/asset.py backend/app/assets/preparation_service.py backend/tests/test_assets.py backend/tests/security/test_tenant_isolation.py
git commit -m "feat: add owner-scoped asset preparation API"
```

## Task 3: Worker 完成结算与生成前置校验

**Files:**
- Modify: `backend/app/api/worker.py`
- Modify: `backend/app/projects/generation_service.py`
- Modify: `backend/app/services/task_payloads.py`
- Test: `backend/tests/test_worker.py`
- Test: `backend/tests/test_projects.py`

- [ ] **Step 1: 写 Worker 结算和 ready 校验测试**

在 `backend/tests/test_worker.py` 增加：

- `avatar_prepare` 成功结果只接受当前任务引用的 Asset，写入 `preview_object_key`、`validation_result` 并设为 `ready`。
- `voice_prepare` 成功结果写入 `validation_result` 并设为 `ready`，保留 ECS 已保存的 `voice_reference_text`。
- `valid=false` 的结果设为 `failed` 并保存 `error_message`，不进入 `ready`。
- 任务引用不存在、对象 key 不以 `users/{owner_user_id}/assets/previews/` 开头，或 key 含 `..` 路径片段时返回 400。
- Worker fail 接口对资源准备任务将 Asset 结算为 `failed`。

在 `backend/tests/test_projects.py` 增加：avatar 或 voice 非 `ready` 时生成接口返回 409、任务数量不增加；两个资源 `ready` 时现有生成测试行为不变。

- [ ] **Step 2: 运行测试确认失败**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\backend
pytest tests/test_worker.py -k prepare -q
pytest tests/test_projects.py -k ready -q
```

预期：FAIL，因为 Worker complete/fail 目前只结算成片和远端 ASR。

- [ ] **Step 3: 实现受限结算函数**

在 `backend/app/api/worker.py` 增加 `_settle_asset_preparation_output()`，只接受 payload 中的 `operation`、`asset_id` 与任务 owner；根据 operation 映射 AssetRole，拒绝不匹配的资源。结果字段固定为：

```python
{
    "valid": bool,
    "validation_result": dict,
    "preview_object_key": str | None,
}
```

当 `valid` 为真时设置 `status=ready`；否则设置 `status=failed` 并把 `validation_result["error_message"]` 作为用户提示。对象 key 必须经过现有 owner 前缀和路径遍历检查。把结算函数接入 complete 和 fail 的同一事务路径，确保任务完成与 Asset 状态不会分离。

在 `task_payloads.py` 保持 `asset_id` 自动收集规则，确保 Worker 下载接口只能拿到任务 payload 中的 Asset。

- [ ] **Step 4: 在 GenerationService 阻止未准备资源**

在现有 owner/type 查询之后增加：

```python
if any(asset.status != AssetPreparationStatus.READY
       for asset in (assets[request.voice_asset_id], assets[request.avatar_asset_id])):
    raise AssetNotReadyError("avatar and voice assets must be ready")
```

API 层把该异常转为 409，错误码为 `ASSET_NOT_READY`；不改变已有外国资源 404 逻辑和 `voice_reference_text` 非空校验。

- [ ] **Step 5: 运行后端全量测试并提交**

```powershell
pytest backend/tests/test_worker.py backend/tests/test_projects.py -q
```

预期：新增准备结算和 `ASSET_NOT_READY` 测试 PASS，相关原有测试全部 PASS。

```powershell
git add backend/app/api/worker.py backend/app/projects/generation_service.py backend/app/services/task_payloads.py backend/tests/test_worker.py backend/tests/test_projects.py
git commit -m "feat: settle prepared assets and gate generation"
```

## Task 4: RTX avatar 与 voice 准备处理器

**Files:**
- Modify: `gpu_worker/worker/task_handlers.py`
- Modify: `gpu_worker/worker/capabilities/avatar/prepare.py`
- Modify: `gpu_worker/worker/capabilities/avatar/quality.py`
- Modify: `gpu_worker/worker/capabilities/tts/voice_validator.py`
- Test: `gpu_worker/tests/test_task_handlers.py`
- Test: `gpu_worker/tests/avatar/test_video_quality.py`
- Test: `gpu_worker/tests/tts/test_voice_quality.py`

- [ ] **Step 1: 写两个 prepare handler 的失败测试**

在 `gpu_worker/tests/test_task_handlers.py` 增加：

- payload `{"operation":"avatar_prepare","asset_id":7}` 使用假的下载器和预处理器，返回 `valid`、`validation_result` 和 `preview_object_key`。
- payload `{"operation":"voice_prepare","asset_id":8,"voice_reference_text":"朗读原文"}` 调用 `VoiceValidator`，返回有效时长、采样率、噪声和 `valid`。
- `ctx.cancel_check()` 在下载前、处理前和上传前返回真时，抛出已有取消异常。
- `finally` 后 `ctx.workspace` 中的 `input_video.mp4`、`input_voice.*`、首帧和缓存文件均不存在。

- [ ] **Step 2: 运行 GPU handler 测试确认失败**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\gpu_worker
pytest tests/test_task_handlers.py -k prepare -q
```

预期：FAIL，因为现有 `handle_avatar` 和 `handle_tts` 没有 operation 分支。

- [ ] **Step 3: 实现最小 operation 分支**

在现有 `handle_avatar` 开头按 `input_data.get("operation")` 分流：`avatar_prepare` 只下载原视频、调用现有人物质量检查、用 FFmpeg 提取第一帧并上传到 `users/{owner_user_id}/assets/previews/{asset_id}.jpg`，返回 `preview_object_key`；没有 operation 时保留现有 avatar 预处理行为。`owner_user_id` 和 `asset_id` 必须是正整数，否则在下载前拒绝任务。

在现有 `handle_tts` 开头分流 `voice_prepare`：下载 Asset，调用 `VoiceValidator.validate()`，将 `VoiceValidationResult` 转为 JSON-safe 字典，不调用 CosyVoice 生成正式语音；没有 operation 时保留现有 TTS 合成行为。

每条分支使用 `try/finally` 删除其下载文件、首帧文件和缓存目录。上传失败或验证失败返回结构化结果，让 ECS 负责最终状态结算，不把用户可见质量失败伪装成 Worker 崩溃。

- [ ] **Step 4: 运行 GPU 自动化测试**

```powershell
pytest tests/test_task_handlers.py tests/avatar/test_video_quality.py tests/tts/test_voice_quality.py -q
```

预期：新增 operation、取消和清理测试 PASS，现有 handler、avatar 和 voice 测试不回归。

- [ ] **Step 5: 提交 RTX 处理器**

```powershell
git add gpu_worker/worker/task_handlers.py gpu_worker/worker/capabilities/avatar/prepare.py gpu_worker/worker/capabilities/avatar/quality.py gpu_worker/worker/capabilities/tts/voice_validator.py gpu_worker/tests/test_task_handlers.py gpu_worker/tests/avatar/test_video_quality.py gpu_worker/tests/tts/test_voice_quality.py
git commit -m "feat: prepare avatar previews and validate voices"
```

## Task 5: Flutter Asset API、状态模型和媒体依赖

**Files:**
- Modify: `mobile/pubspec.yaml`
- Modify: `mobile/android/app/src/main/AndroidManifest.xml`
- Modify: `mobile/ios/Runner/Info.plist`
- Modify: `mobile/lib/features/assets/models/asset.dart`
- Modify: `mobile/lib/features/assets/asset_service.dart`
- Modify: `mobile/test/assets/asset_service_test.dart`

- [ ] **Step 1: 添加已安装生态中的最小媒体依赖**

在 `mobile` 目录执行：

```powershell
flutter pub add record just_audio video_player
```

`record` 负责录音，`just_audio` 负责声音试听，`video_player` 只负责用户点击后的单个数字人预览。Android 增加 `android.permission.RECORD_AUDIO`，iOS 增加明确的 `NSMicrophoneUsageDescription`。不要提交与 Android 候选无关的预先存在 Windows generated plugin 改动。

- [ ] **Step 2: 写 Asset JSON 和服务测试**

在 `mobile/test/assets/asset_service_test.dart` 增加断言：`status=processing/ready/failed` 映射正确，`thumbnail_url`、`validation_result` 和 `voice_reference_text` 保留；`prepareAsset()` 对 avatar 不传 reference text，对 voice 传实际朗读文字；`pollAssetStatus()` 在 ready/failed 时停止且超时返回 `PROCESSING_TIMEOUT`。

- [ ] **Step 3: 实现模型和服务方法**

在 `Asset` 增加：

```dart
final Map<String, dynamic>? validationResult;
final String? voiceReferenceText;
```

保持已有 `thumbnailUrl`，并将 `errorMessage` 从 `validation_result.error_message` 兼容读取。新增：

```dart
Future<Asset> prepareAsset(
  String assetId, {
  String? voiceReferenceText,
}) async {
  final response = await _apiClient.post<Map<String, dynamic>>(
    '/assets/$assetId/prepare',
    data: {
      if (voiceReferenceText?.trim().isNotEmpty ?? false)
        'voice_reference_text': voiceReferenceText!.trim(),
    },
  );
  return getAsset(assetId);
}
```

在 `uploadAsset()` 成功后不再直接视为 ready；调用方必须显式调用 `prepareAsset()`，随后用已有 `pollAssetStatus()` 等待结算。

- [ ] **Step 4: 运行 Flutter 资源测试和静态检查**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\mobile
flutter pub get
flutter test test/assets/asset_service_test.dart
flutter analyze
```

预期：新增资源服务测试 PASS，analyze 无错误。

- [ ] **Step 5: 提交 Flutter 资源基础层**

```powershell
git add mobile/pubspec.yaml mobile/pubspec.lock mobile/android/app/src/main/AndroidManifest.xml mobile/ios/Runner/Info.plist mobile/lib/features/assets/models/asset.dart mobile/lib/features/assets/asset_service.dart mobile/test/assets/asset_service_test.dart
git commit -m "feat: expose asset preparation state to Flutter"
```

## Task 6: 数字人选择、首帧封面和预览

**Files:**
- Create: `mobile/lib/features/prototype/pages/prototype_avatar_page.dart`
- Modify: `mobile/lib/features/prototype/prototype_shell.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- Modify: `mobile/lib/features/prototype/widgets/prototype_components.dart`
- Test: `mobile/test/prototype/prototype_avatar_page_test.dart`
- Test: `mobile/test/prototype/prototype_state_test.dart`

- [ ] **Step 1: 写页面行为测试**

新增 Widget 测试覆盖：ready avatar 显示 `thumbnailUrl`；processing 卡片显示处理中且不可选；failed 卡片显示失败原因和重新检测；点击卡片选择；点击播放按钮不改变选择；点击“确认使用”返回生产页并保留 avatar ID；点击“创建数字人”触发现有上传入口。

- [ ] **Step 2: 运行测试确认失败**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\mobile
flutter test test/prototype/prototype_avatar_page_test.dart
```

预期：FAIL，因为当前没有独立数字人页和真实首帧渲染。

- [ ] **Step 3: 实现最小页面和状态接线**

在 `prototype_avatar_page.dart` 使用 `GridView` 双列卡片；卡片封面优先使用 `Asset.thumbnailUrl`，没有 URL 时显示占位图标。点击卡片只调用 `selectAvatar(asset.id)`；播放按钮调用当前 Asset 下载接口，并在独立预览弹层中使用单个 `VideoPlayerController.networkUrl()`，不在卡片点击中混入选择逻辑。弹层关闭和页面退出时释放 controller。

在 `prototype_shell.dart` 注册独立路由；在 `prototype_production_page.dart` 将人物摘要改成可点击入口，不再内嵌紧凑的多人配置。ready 资源才进入选择列表；确认按钮在未选择时禁用。

在 `prototype_state.dart` 让 `_prototypeAsset()` 传递 thumbnail、status、validation 错误，并让远程库刷新后保留当前 draft 的选中 ID。

- [ ] **Step 4: 运行页面和回归测试**

```powershell
flutter test test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_state_test.dart test/prototype/prototype_module_pages_test.dart
```

预期：数字人页面测试和原有模块页测试 PASS。

- [ ] **Step 5: 提交数字人页面**

```powershell
git add mobile/lib/features/prototype/pages/prototype_avatar_page.dart mobile/lib/features/prototype/prototype_shell.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/pages/prototype_production_page.dart mobile/lib/features/prototype/widgets/prototype_components.dart mobile/test/prototype/prototype_avatar_page_test.dart mobile/test/prototype/prototype_state_test.dart
git commit -m "feat: add avatar cover selection and preview"
```

## Task 7: 声音试听、录音和 CosyVoice 参考文字

**Files:**
- Create: `mobile/lib/features/prototype/pages/prototype_voice_record_page.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_voice_page.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/prototype_shell.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- Test: `mobile/test/prototype/prototype_voice_page_test.dart`
- Test: `mobile/test/prototype/prototype_voice_record_page_test.dart`

- [ ] **Step 1: 写声音页面和录音测试**

新增测试覆盖：声音卡片的试听按钮只播放当前卡片；切换卡片停止上一个播放器；processing/failed 资源不可确认使用；录音稿可编辑；开始录音请求麦克风权限；少于 10 秒提交按钮禁用；达到 30 秒自动停止；重录删除本地临时文件；提交后上传音频、发送实际朗读文字并轮询到 ready；失败显示 `validation_result.error_message`。

- [ ] **Step 2: 运行测试确认失败**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\mobile
flutter test test/prototype/prototype_voice_page_test.dart test/prototype/prototype_voice_record_page_test.dart
```

预期：FAIL，因为当前声音页只有原型波形和假播放状态。

- [ ] **Step 3: 实现单播放器声音卡片**

在 `prototype_voice_page.dart` 创建一个 `AudioPlayer` 实例，维护 `playingAssetId`；试听按钮先停止当前 player，再为目标 Asset 获取短期下载 URL 并播放。页面 `dispose()` 停止并释放 player。选择声音仍由卡片主体点击触发，试听按钮不改变选择。

- [ ] **Step 4: 实现录音页**

在 `prototype_voice_record_page.dart` 使用 `AudioRecorder`：

```dart
const minRecording = Duration(seconds: 10);
const maxRecording = Duration(seconds: 30);
```

录音稿使用页面内 `TextEditingController` 保存；开始前检查 `hasPermission()`；使用应用文档临时目录生成 `voice-reference.m4a`；计时达到 30 秒调用 `stop()`。停止后只有 `elapsed >= 10s` 才启用提交。提交调用 `AssetService.uploadAsset(type: AssetType.voice, role: AssetRole.voice)`，再调用 `prepareAsset(assetId, voiceReferenceText: controller.text)`，最后调用 `pollAssetStatus()`。ready 后通过 Navigator 返回 Asset；failed 显示明确错误并保留录音文件供重录。

- [ ] **Step 5: 接入生产页和状态**

“定制我的声音”进入录音页；ready 资源加入状态库并自动选中；将 `draft.voiceReferenceText` 更新为返回 Asset 的 `voiceReferenceText`。生产页只显示声音摘要和进入选择页的入口，移除原型假试听和不必要的紧凑配置。

- [ ] **Step 6: 运行测试并提交声音页面**

```powershell
flutter test test/prototype/prototype_voice_page_test.dart test/prototype/prototype_voice_record_page_test.dart test/prototype/prototype_generation_test.dart
flutter analyze
```

预期：声音试听、录音状态、CosyVoice reference text 和现有生成测试 PASS。

```powershell
git add mobile/lib/features/prototype/pages/prototype_voice_page.dart mobile/lib/features/prototype/pages/prototype_voice_record_page.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/prototype_shell.dart mobile/lib/features/prototype/pages/prototype_production_page.dart mobile/test/prototype/prototype_voice_page_test.dart mobile/test/prototype/prototype_voice_record_page_test.dart mobile/test/prototype/prototype_generation_test.dart
git commit -m "feat: add voice preview and recording flow"
```

## Task 8: 统一远程状态、生成校验和结果播放

**Files:**
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/lib/features/projects/models/project.dart`
- Test: `mobile/test/prototype/prototype_remote_coordinator_test.dart`
- Test: `mobile/test/prototype/prototype_generation_test.dart`

- [ ] **Step 1: 写远程闭环测试**

在 `prototype_remote_coordinator_test.dart` 增加：上传 avatar/voice 后必须调用 prepare；远程库刷新返回首帧和 voice reference text；未 ready 资源不能调用 generate；ready 资源调用 generate 时 request 中包含 `avatar_asset_id`、`voice_asset_id`、`voice_reference_text` 和 `source_audio_asset_id`；生成结果仍使用 durable output asset ID。

- [ ] **Step 2: 修正 RemoteCoordinator 资源流程**

`RemoteCoordinator.uploadAsset()` 在上传后执行 `prepareAsset()` 和 `pollAssetStatus()`，将失败映射为 `AssetServiceException`，不把上传完成误报为可生成。`loadLibraries()` 刷新期间保留用户当前 draft 选择；`saveDraft()` 只保存 ready 资源 ID和参考文字。

- [ ] **Step 3: 修正生成页的真实状态**

继续复用现有任务轮询，移除任何本地计时器作为远程成功依据。生成失败显示后端业务错误码；重试只创建新 generation task，不重复上传或准备 ready 资源。成品页下载和分享继续使用 durable output asset ID，并增加真实视频播放入口。

- [ ] **Step 4: 运行远程状态测试**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\mobile
flutter test test/prototype/prototype_remote_coordinator_test.dart test/prototype/prototype_generation_test.dart
flutter analyze
```

预期：远程流程只依赖 ECS/RTX 任务状态，原有 109 项测试中的相关用例全部 PASS。

- [ ] **Step 5: 提交远程生成接线**

```powershell
git add mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/pages/prototype_generation_pages.dart mobile/lib/features/projects/project_service.dart mobile/lib/features/projects/models/project.dart mobile/test/prototype/prototype_remote_coordinator_test.dart mobile/test/prototype/prototype_generation_test.dart
git commit -m "feat: connect prepared assets to remote generation"
```

## Task 9: 全量自动化测试、静态检查和 APK

**Files:**
- Modify only failing files from Tasks 1-8.
- Test: existing `backend/tests`, `gpu_worker/tests`, `mobile/test`.

- [ ] **Step 1: 运行后端全量测试**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\backend
pytest -q
```

预期：新增资源准备、租约结算、生成前置校验与原有安全测试全部 PASS；失败时只修复本计划造成的回归。

- [ ] **Step 2: 运行 GPU Worker 全量测试**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\gpu_worker
pytest -q
```

预期：handler、avatar、voice、Whisper、Qwen、CosyVoice、LstmSync 和媒体测试全部 PASS。

- [ ] **Step 3: 运行 Flutter 全量静态检查和测试**

```powershell
cd D:\kouboo\.worktrees\mobile-backend-integration\mobile
flutter analyze
flutter test
```

预期：`flutter analyze` 无 error，全部测试通过；记录测试数量和耗时。

- [ ] **Step 4: 构建 release APK**

```powershell
flutter build apk --release
Get-FileHash build/app/outputs/flutter-apk/app-release.apk -Algorithm SHA256
```

预期：生成 `mobile/build/app/outputs/flutter-apk/app-release.apk`，保存 SHA256，不覆盖已交付 APK。

- [ ] **Step 5: 进行变更审计**

```powershell
git status --short
git diff --check 17421131f9ae98191e3baeb7bb0723830f9bc0c8..HEAD
git log --oneline -12
```

确认所有变更都属于本计划，现有用户未提交文件仍未被纳入提交；将候选提交列表和测试证据写入验收记录。

## Task 10: 隔离候选部署和 Android 真机 E2E

**Files:**
- Modify only candidate environment variables and compose override files under `infra/compose` and `infra/gpu`.
- Update: `docs/operations/deploy.md` with candidate-only commands and rollback steps.
- Create: `docs/reports/2026-08-11-mobile-avatar-voice-e2e.md`.

- [ ] **Step 1: 准备候选配置**

使用候选 API 端口、候选 PostgreSQL 数据库、候选 Redis namespace 和候选 Worker queue；候选 OSS 只使用测试账号产生的独立对象前缀。运行 Alembic 升级，不使用生产入口或生产数据库删除操作。

- [ ] **Step 2: 启动 ECS/RTX 候选服务**

按现有 `docs/operations/deploy.md` 和 Compose 文件启动候选 API、Redis、PostgreSQL、Caddy 隔离入口及 RTX 候选 Worker。检查：

```powershell
Invoke-WebRequest http://127.0.0.1:18081/health/ready
```

预期：健康检查 200，候选 Worker 注册 `avatar`、`tts`、`video_generation`，正式 Worker 不被停止或抢占。

- [ ] **Step 3: 在真机完成资源准备验收**

安装 Task 9 APK 到已连接 Android 设备，逐项记录：登录、抖音导入、Whisper 文案、Qwen 改写、人物视频上传、第一帧显示和预览、10–30 秒录音、声音质检和试听。

- [ ] **Step 4: 在真机完成真实成片验收**

使用 ready avatar 和 ready cloned voice 提交生成，等待真实 RTX 任务完成，下载并播放 MP4。使用 `ffprobe` 检查 H.264/AAC、时长和音频流；人工确认文案完整、声音来自录音克隆、口型同步可接受；检查 RTX 临时目录无本次任务源文件和中间文件。

- [ ] **Step 5: 记录证据并停止候选**

在 `docs/reports/2026-08-11-mobile-avatar-voice-e2e.md` 记录 APK SHA256、候选提交、任务 ID、资源 ID、生成输出 Asset ID、ffprobe 结果、耗时、截图/视频路径和失败重试结果。验收未通过时停止候选 Worker 并保留日志；通过时也不切换 `huameiwenhua.cn`，等待单独的正式入口批准。

## 硬闸门完成定义

- [ ] Alembic 升级、回滚、重新升级通过，旧资源默认为 ready。
- [ ] ECS 资源准备 API、用户隔离、幂等和生成前置校验通过。
- [ ] RTX 人物首帧和声音质检成功/失败路径通过，临时文件清理通过。
- [ ] Flutter `flutter analyze`、全量测试和 release APK 构建通过。
- [ ] 候选 ECS/RTX 隔离部署健康，未触碰正式入口。
- [ ] Android 真机完成真实声音克隆、口型同步、最终 MP4 下载播放。
- [ ] 书面验收报告完成，并在任何正式部署动作前取得单独批准。
