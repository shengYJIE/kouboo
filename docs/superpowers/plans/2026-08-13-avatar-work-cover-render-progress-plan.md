# 数字人首帧、作品封面与真实生成进度实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. 用户已要求只使用当前本地 Codex，不调度外部 Agent。

**Goal:** 修复数字人首帧缺失、生成任务长期停在 90% 和项目页缺少双列作品首帧展示，并以可回滚候选完成自动化与真机验收。

**Architecture:** 复用现有 `Asset.preview_object_key` 和 OSS 预签名能力，不新增表或依赖。GPU Worker 先以受控 FFmpeg 子进程渲染、上报实际阶段并强制生成 output preview；ECS 再严格结算 preview key、批量组装项目 `cover_url`；Flutter 最后只加载缩略图并显示结构化双列项目卡片。代码、ECS 候选、RTX 候选和生产数据操作分开过闸门。

**Tech Stack:** Python 3.11/3.12、asyncio、FFmpeg/ffprobe、FastAPI、SQLAlchemy 2 async、Pydantic 2、PostgreSQL/SQLite tests、私有 OSS/S3、Flutter/Dart/Riverpod/Dio、pytest、flutter_test。

---

## 变更地图、依赖图与边界

依赖顺序：

```text
Task 1 FFmpeg 受控执行
  -> Task 2 Worker 实际进度
  -> Task 3 output 首帧与回传
  -> Task 4 历史 ready avatar 补帧契约
  -> Task 5 ECS 结算契约
  -> Task 6 项目 cover_url API
  -> Task 7 Flutter 模型/首帧刷新
  -> Task 8 双列作品页
  -> Task 9 全量硬闸门与 APK
  -> Task 10/11 候选部署和真机验收（另行批准）
```

职责边界：

- `gpu_worker/worker/media/ffmpeg.py`：可取消、有界 FFmpeg 执行器与首帧命令。
- `gpu_worker/worker/media/scenes.py`：Storyboard 命令、`veryfast` preset 和受控执行。
- `gpu_worker/worker/media/final_render.py`：传递取消、超时和阶段回调；保留原子输出和完整解码验证。
- `gpu_worker/worker/task_handlers.py`、`runner.py`、`generation.py`：单调实际进度、output preview。
- `backend/app/assets/preparation_service.py`：仅对缺 preview 的 ready avatar 允许显式补帧入队。
- `backend/app/api/worker.py`：严格结算 preview key。
- `backend/app/api/projects.py`、`schemas/project.py`：批量组装 `cover_url`。
- `mobile/lib/features/projects/models/project.dart`、`prototype_state.dart`：结构化项目和真实进度。
- `prototype_avatar_page.dart`：缩略图失败最多刷新一次。
- `prototype_library_pages.dart`：双列 9:16 作品卡片。

绝不修改：抖音导入、Qwen 改写、TTS 内容覆盖阈值 `>=0.85`、数字人上传格式、凭证、正式域名入口、验收记忆。绝不暂存现有 mocks、Windows generated files 或 `mobile/ios/Flutter/` 差异。

### Task 1: 让 Storyboard FFmpeg 有界、可取消并使用快速 preset

**Files:**
- Modify: `gpu_worker/worker/media/ffmpeg.py`
- Modify: `gpu_worker/worker/media/scenes.py`
- Create: `gpu_worker/tests/media/test_ffmpeg.py`
- Test: `gpu_worker/tests/media/test_storyboard.py`

- [ ] **Step 1: 写 RED，固定超时公式与终止契约。**

```python
def test_render_timeout_is_duration_times_eight_clamped():
    assert render_timeout_seconds(10_000) == 120
    assert render_timeout_seconds(73_000) == 584
    assert render_timeout_seconds(600_000) == 1200

def test_run_interruptible_terminates_cancelled_process(fake_process):
    fake_process.poll.side_effect = [None, None]
    with pytest.raises(RuntimeError, match="cancelled"):
        run_interruptible(
            ["ffmpeg", "-version"],
            timeout_seconds=120,
            cancel_check=lambda: True,
            popen=lambda *args, **kwargs: fake_process,
        )
    fake_process.terminate.assert_called_once()
```

超时用例还必须断言：先 `terminate()`，未退出再 `kill()`；异常包含 stage、预期时长和 timeout 秒数。

- [ ] **Step 2: 运行 RED。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/media/test_ffmpeg.py -q
```

Expected: FAIL，缺少 `render_timeout_seconds`/`run_interruptible`。

- [ ] **Step 3: 写最小受控执行器。**

```python
def render_timeout_seconds(expected_duration_ms: int) -> int:
    return min(1200, max(120, math.ceil(expected_duration_ms / 1000 * 8)))

def run_interruptible(
    command: list[str],
    *,
    timeout_seconds: int,
    cancel_check: Callable[[], bool] | None = None,
    stage: str = "ffmpeg",
    expected_duration_ms: int | None = None,
    popen: Callable[..., Any] = subprocess.Popen,
) -> subprocess.CompletedProcess[str]:
    started = time.monotonic()
    process = popen(
        command,
        shell=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    while process.poll() is None:
        reason = None
        if cancel_check is not None and cancel_check():
            reason = "cancelled"
        elif time.monotonic() - started >= timeout_seconds:
            reason = f"timed out after {timeout_seconds}s"
        if reason is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            duration = (
                f", expected_duration_ms={expected_duration_ms}"
                if expected_duration_ms is not None else ""
            )
            raise RuntimeError(f"{stage} {reason}{duration}")
        time.sleep(0.1)
    stdout, stderr = process.communicate()
    if process.returncode != 0:
        detail = (stderr or stdout or "no command output").strip()[-2000:]
        raise RuntimeError(f"{stage} exited {process.returncode}: {detail}")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
```

实现只用 `subprocess.Popen`、`time.monotonic` 和短轮询；始终 `shell=False`，错误输出截断末尾 2000 字符。

- [ ] **Step 4: 修改 Storyboard 请求和命令。**

`StoryboardRenderRequest` 增加 `cancel_check`、`expected_duration_ms`；命令固定包含：

```python
"-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"
```

用 `run_interruptible()` 替换该处 `subprocess.run()`，错误仍映射为现有 `SceneRenderResult`。

- [ ] **Step 5: 运行 GREEN 并提交。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/media/test_ffmpeg.py gpu_worker/tests/media/test_storyboard.py -q
git add -- gpu_worker/worker/media/ffmpeg.py gpu_worker/worker/media/scenes.py gpu_worker/tests/media/test_ffmpeg.py gpu_worker/tests/media/test_storyboard.py
git commit -m "fix: bound storyboard ffmpeg execution"
```

Expected: PASS；提交仅含四个列出文件。

### Task 2: 用单调实际阶段替代虚假的 90% heartbeat

**Files:**
- Modify: `gpu_worker/worker/task_handlers.py`
- Modify: `gpu_worker/worker/runner.py`
- Modify: `gpu_worker/worker/generation.py`
- Modify: `gpu_worker/worker/media/final_render.py`
- Test: `gpu_worker/tests/test_runner.py`
- Test: `gpu_worker/tests/integration/test_generation_contract.py`
- Test: `gpu_worker/tests/media/test_final_render.py`

- [ ] **Step 1: 写 Runner RED。**

```python
worker._set_progress(70)
worker._set_progress(60)
assert worker.current_progress == 70
worker._set_progress(100)
assert worker.current_progress == 99
```

连续 heartbeat 必须重复发送 70，不能按时间加 10。

- [ ] **Step 2: 运行 RED。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/test_runner.py -q -k progress
```

Expected: FAIL，当前 heartbeat 用局部变量伪造进度。

- [ ] **Step 3: 实现单调状态并传给 HandlerContext。**

每次 claim 后设 `current_progress=0`，新增：

```python
def _set_progress(self, value: int) -> None:
    self.current_progress = max(self.current_progress, min(int(value), 99))
```

heartbeat 只发送该值。`HandlerContext` 增加默认 no-op 的 `progress_update: Callable[[int], None]`，Runner 传 `self._set_progress`。

- [ ] **Step 4: 写 generation RED。**

收集 stage updates，断言：

```python
assert updates == sorted(set(updates))
assert {49, 50, 69, 70, 85, 95, 99}.issubset(updates)
assert max(updates) == 99
```

- [ ] **Step 5: 实现阶段边界。**

TTS 为 1–49；LstmSync 前 50、后 69；画面 70；字幕/终稿 85；验证 95；上传 97/99。`render_video()` 接受可选 `progress_update`。Storyboard 调用传 `cancel_check` 和实际 `total_duration_ms`。100 仍只由 ECS 完成回传写入。

- [ ] **Step 6: 运行 GREEN 并提交。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/test_runner.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/media/test_final_render.py -q
git add -- gpu_worker/worker/task_handlers.py gpu_worker/worker/runner.py gpu_worker/worker/generation.py gpu_worker/worker/media/final_render.py gpu_worker/tests/test_runner.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/media/test_final_render.py
git commit -m "fix: report real generation stages"
```

Expected: PASS，现有 TTS 内容验证用例保持不变。

### Task 3: 每个新成品强制生成并上传第一帧预览

**Files:**
- Modify: `gpu_worker/worker/media/ffmpeg.py`
- Modify: `gpu_worker/worker/generation.py`
- Test: `gpu_worker/tests/media/test_ffmpeg.py`
- Test: `gpu_worker/tests/integration/test_generation_contract.py`

- [ ] **Step 1: 写 RED，固定首帧命令和 key。**

```python
assert result["preview_object_key"] == f"outputs/task_{ctx.task_id}/preview.jpg"
assert uploaded == (
    "preview.jpg",
    f"outputs/task_{ctx.task_id}/preview.jpg",
    "image/jpeg",
)
```

命令必须从 0 秒提取一帧并 scale/pad 到 540×960 JPEG。

- [ ] **Step 2: 运行 RED。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/media/test_ffmpeg.py gpu_worker/tests/integration/test_generation_contract.py -q -k preview
```

Expected: FAIL，当前仅显式 `cover_config` 才产出 cover。

- [ ] **Step 3: 实现并验证。**

在 `ffmpeg.py` 增加纯命令函数 `extract_preview_command(source, output)`。`run_generation()` 完整解码验证后生成 `preview.jpg`，确认文件非空，上传固定 key；它与可选 `cover_url` 分开。

- [ ] **Step 4: 运行 GREEN 并提交。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/media/test_ffmpeg.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/media/test_final_render.py -q
git add -- gpu_worker/worker/media/ffmpeg.py gpu_worker/worker/generation.py gpu_worker/tests/media/test_ffmpeg.py gpu_worker/tests/integration/test_generation_contract.py
git commit -m "feat: create output video previews"
```

### Task 4: 让缺预览的历史 ready avatar 可显式补帧

**Files:**
- Modify: `backend/app/assets/preparation_service.py`
- Test: `backend/tests/test_assets.py`
- Test: `backend/tests/security/test_tenant_isolation.py`

- [ ] **Step 1: 写 RED，区分正常 ready 幂等与缺 preview 补帧。**

建立两个 ready avatar：一个有 `preview_object_key`，一个为 null。调用当前用户的 `POST /assets/{id}/prepare` 后断言：

```python
assert ready_with_preview_response.status_code == 200
assert ready_with_preview_task_count_after == task_count_before

assert missing_preview_response.status_code == 202
assert missing_preview_response.json()["status"] == "processing"
assert queued_task.required_capability == "avatar"
assert json.loads(queued_task.input_data)["operation"] == "avatar_prepare"
```

Bob 对 Alice 资源仍返回 404；ready voice 即使 preview 为 null 也不得重新质检。

- [ ] **Step 2: 运行 RED。**

```powershell
Set-Location backend
python -m pytest tests/test_assets.py tests/security/test_tenant_isolation.py -q -k "ready and preview"
```

Expected: FAIL，当前所有 READY 资源都直接返回，不会给 50/60 补帧。

- [ ] **Step 3: 在 preparation service 实现唯一例外。**

将 READY 短路条件收紧为：

```python
needs_avatar_preview = (
    asset.asset_role == AssetRole.AVATAR
    and not asset.preview_object_key
)
if asset.status == AssetPreparationStatus.READY and not needs_avatar_preview:
    return None
```

缺 preview 的 ready avatar 沿用现有行锁、TaskDispatcher、queued phase、Worker 质检与首帧提取链路；不增加 force 参数，不允许声音/素材重跑，不在 GET 或页面打开时隐式入队。

- [ ] **Step 4: 运行 GREEN 并提交。**

```powershell
python -m pytest tests/test_assets.py tests/security/test_tenant_isolation.py -q
Set-Location ..
git add -- backend/app/assets/preparation_service.py backend/tests/test_assets.py backend/tests/security/test_tenant_isolation.py
git commit -m "fix: reprepare avatars missing previews"
```

### Task 5: ECS 严格结算成品 preview_object_key

**Files:**
- Modify: `backend/app/api/worker.py`
- Test: `backend/tests/test_worker.py`

- [ ] **Step 1: 写 Backend RED。**

为 video_generation 完成回传覆盖：

```python
valid = f"outputs/task_{task.id}/preview.jpg"
wrong = f"outputs/task_{task.id + 1}/preview.jpg"
```

有效回传 204 且 output Asset 保存 valid；缺失/wrong 返回 400，项目不指向新 asset，任务不能提交为 completed。

- [ ] **Step 2: 运行 RED。**

```powershell
Set-Location backend
python -m pytest tests/test_worker.py -q -k "generation_output and preview"
```

- [ ] **Step 3: 在 `_settle_generation_output` 精确验证。**

只接受 `preview_object_key == f"outputs/task_{task.id}/preview.jpg"`，并在创建 Asset 时写入。错误沿用现有 400 风格，不回显对象键或凭证。

- [ ] **Step 4: 运行 GREEN 并提交。**

```powershell
python -m pytest tests/test_worker.py tests/test_scheduler.py -q
Set-Location ..
git add -- backend/app/api/worker.py backend/tests/test_worker.py
git commit -m "fix: validate output preview settlement"
```

### Task 6: 项目 API 批量返回安全 cover_url

**Files:**
- Modify: `backend/app/schemas/project.py`
- Modify: `backend/app/api/projects.py`
- Test: `backend/tests/test_projects.py`
- Test: `backend/tests/security/test_tenant_isolation.py`

- [ ] **Step 1: 写 RED，覆盖列表、详情、隔离和查询数。**

绑定有 preview 的 output Asset，mock `generate_presigned_download_url`，断言列表/详情返回 URL；Alice 响应不得包含 Bob 的 preview。创建 1 个和 5 个项目，SQL 数量不得线性增长；目标固定为项目、最新任务、批量 assets 三类查询。

- [ ] **Step 2: 运行 RED。**

```powershell
Set-Location backend
python -m pytest tests/test_projects.py tests/security/test_tenant_isolation.py -q -k "cover or project_list_query_count"
```

- [ ] **Step 3: 实现 schema 与共用组装。**

`ProjectResponse` 增加 `cover_url: str | None = None`。只在 asset 属于当前用户、role=OUTPUT、未删除、有 preview 且项目未过期时签名。列表一次批量读取所有 output_asset_id；详情沿用相同判断。不下载 MP4。

- [ ] **Step 4: 运行 GREEN 并提交。**

```powershell
python -m pytest tests/test_projects.py tests/security/test_tenant_isolation.py tests/test_output_cleanup.py -q
Set-Location ..
git add -- backend/app/schemas/project.py backend/app/api/projects.py backend/tests/test_projects.py backend/tests/security/test_tenant_isolation.py
git commit -m "feat: expose project cover previews"
```

### Task 7: Flutter 结构化项目数据与数字人首帧单次刷新

**Files:**
- Modify: `mobile/lib/features/projects/models/project.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_avatar_page.dart`
- Test: `mobile/test/projects/project_service_test.dart`
- Test: `mobile/test/prototype/prototype_avatar_page_test.dart`
- Test: `mobile/test/prototype/prototype_state_test.dart`

- [ ] **Step 1: 写模型 RED。**

```dart
expect(project.coverUrl, 'https://oss.example/preview.jpg');
expect(project.taskProgress, 73);
expect(project.status, ProjectStatus.processing);
```

`PrototypeProjectSummary` 使用 `ProjectStatus status`、`String? coverUrl`、`int? progress`、`DateTime updatedAt`。

- [ ] **Step 2: 写图片失败单次刷新 RED。**

首次 `Image.network` error 触发一次 `loadRemoteLibraries()`；第二次 error 不再请求 `/assets`。刷新后用新 thumbnailUrl；仍为空则占位。

- [ ] **Step 3: 运行 RED。**

```powershell
Set-Location mobile
flutter test --no-pub test/projects/project_service_test.dart test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_state_test.dart -r expanded
```

- [ ] **Step 4: 最小实现。**

`Project.fromJson` 读取 `task_progress`。`loadRemoteLibraries()` 直接映射结构化字段。`_AvatarCard` 保存 `_refreshAttempted`，首次 error 通过 post-frame callback 调用现有资源库加载；不得下载视频、不得自动重新质检。

阶段映射固定为：

```dart
< 50 => '语音合成与校验',
< 70 => '口型同步',
< 85 => '画面合成',
< 95 => '字幕与终稿编码',
< 100 => '成品校验与上传',
_ => '成品完成',
```

- [ ] **Step 5: 格式化、GREEN、提交。**

```powershell
dart format lib/features/projects/models/project.dart lib/features/prototype/prototype_state.dart lib/features/prototype/pages/prototype_avatar_page.dart test/projects/project_service_test.dart test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_state_test.dart
flutter test --no-pub test/projects/project_service_test.dart test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_state_test.dart -r expanded
Set-Location ..
git add -- mobile/lib/features/projects/models/project.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/pages/prototype_avatar_page.dart mobile/test/projects/project_service_test.dart mobile/test/prototype/prototype_avatar_page_test.dart mobile/test/prototype/prototype_state_test.dart
git commit -m "fix: refresh avatar previews once"
```

### Task 8: 双列 9:16 作品卡片

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_library_pages.dart`
- Modify: `mobile/lib/features/prototype/prototype_fixtures.dart`
- Test: `mobile/test/prototype/prototype_module_pages_test.dart`

- [ ] **Step 1: 写 Widget RED。**

泵入完成、生成中、草稿、失败四类摘要并断言 GridView、`project-cover-42`、状态、73%、播放图标。完成卡进入 `PrototypeResultPage`；其余仍通过 `openRemoteProject()` 进入 `PrototypeProductionPage`。标题最多两行，日期 `yyyy-MM-dd`。

- [ ] **Step 2: 运行 RED。**

```powershell
Set-Location mobile
flutter test --no-pub test/prototype/prototype_module_pages_test.dart -r expanded
```

- [ ] **Step 3: 实现最小网格。**

使用现有 Material `GridView.builder`、双列、12 间距、9:16 首帧区加底部信息。`Image.network(..., fit: BoxFit.cover)` 失败显示固定深色占位。完成态中央播放、左上状态、生成中百分比。不增加删除菜单、缓存依赖或 MP4 取帧。

- [ ] **Step 4: 格式化、GREEN、提交。**

```powershell
dart format lib/features/prototype/pages/prototype_library_pages.dart lib/features/prototype/prototype_fixtures.dart test/prototype/prototype_module_pages_test.dart
flutter test --no-pub test/prototype/prototype_module_pages_test.dart test/prototype/prototype_shell_test.dart -r expanded
Set-Location ..
git add -- mobile/lib/features/prototype/pages/prototype_library_pages.dart mobile/lib/features/prototype/prototype_fixtures.dart mobile/test/prototype/prototype_module_pages_test.dart
git commit -m "feat: show projects as video cover grid"
```

### Task 9: 自动化硬闸门与正式 APK 候选

**Files:** Verify only；只修复 Tasks 1–8 直接造成的失败。

- [ ] **Step 1: 检查范围。**

```powershell
git status --short
git diff --check 8ed61c1..HEAD
git diff --name-only 8ed61c1..HEAD
```

Expected: 只有 Tasks 1–8 明确列出的实现/测试文件和本计划；既有 mocks/generated/ios 差异仍未暂存。

- [ ] **Step 2: GPU 聚焦和全量非真实模型门。**

```powershell
$env:PYTHONPATH='gpu_worker'
python -m pytest gpu_worker/tests/media/test_ffmpeg.py gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/media/test_final_render.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/test_runner.py -q -ra -p no:cacheprovider
$env:PYTHONPATH=".;gpu_worker;backend"
python -m pytest gpu_worker/tests -q -ra -m "not real_model" -p no:cacheprovider
```

Expected: 退出 0；skip 仅限既有模型/CUDA 外部条件，记录数量。

- [ ] **Step 3: Backend 聚焦及全量门。**

```powershell
Set-Location backend
python -m pytest tests/test_worker.py tests/test_projects.py tests/test_scheduler.py tests/test_output_cleanup.py tests/security/test_tenant_isolation.py -q -ra -p no:cacheprovider
python -m pytest tests -q -ra -p no:cacheprovider
Set-Location ..
```

- [ ] **Step 4: 锁定功能回归。**

```powershell
python -m pytest backend/tests/imports gpu_worker/tests/douyin gpu_worker/tests/copywriting gpu_worker/tests/tts/test_content_integrity.py gpu_worker/tests/acceptance/test_memory_baseline.py -q -ra -p no:cacheprovider
```

Expected: 抖音、Qwen、TTS coverage 和记忆基线 PASS；不得放宽阈值。

- [ ] **Step 5: Flutter 聚焦、全量、静态分析。**

```powershell
Set-Location mobile
flutter test --no-pub test/projects/project_service_test.dart test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_state_test.dart test/prototype/prototype_module_pages_test.dart -r expanded
flutter test --no-pub -r expanded
flutter analyze --no-pub --no-fatal-infos --no-fatal-warnings
```

Expected: 测试退出 0；analyze 无 error/warning，既有 info 单独记录。

- [ ] **Step 6: 构建正式签名 APK。**

```powershell
flutter build apk --release --dart-define=API_BASE_URL=https://huameiwenhua.cn/api/v1
Get-FileHash -Algorithm SHA256 build/app/outputs/flutter-apk/app-release.apk
Set-Location ..
```

记录绝对路径、字节数和 SHA-256；不得读取/输出 `key.properties`、keystore 密码或 AccessKey。

- [ ] **Step 7: 报告候选。**

报告 `8ed61c1..HEAD` commits、测试证据、APK SHA-256 和未提交用户文件，申请 ECS 候选部署批准。不得 merge/push。

### Task 10: ECS 隔离候选与任务 72 终态（必须另行批准）

- [ ] **Step 1: 获得“批准 ECS 候选部署”。** 只读记录当前 release、进程、健康、正式入口；候选部署隔离端口，不切正式入口。
- [ ] **Step 2: 验证 health、认证、项目列表、Worker 注册/heartbeat/claim；旧项目 `cover_url=null` 必须兼容，新契约缺 preview 必须拒绝结算。**
- [ ] **Step 3: 另获明确批准后协作取消任务 72。** 确认旧 RTX FFmpeg 停止、ECS task 为 cancelled/failed、Worker slot 释放；不得改成 completed 或删除日志。
- [ ] **Step 4: 候选任一门失败，停止隔离候选并保持旧 release/正式入口，不继续 RTX。**

### Task 11: RTX 候选、补帧、重跑与真机验收（必须另行批准）

- [ ] **Step 1: 获得“批准 RTX 候选部署”，记录旧 Worker release/PID；确认无其他 processing 任务后切换。**
- [ ] **Step 2: 验证唯一 PID、health ready、ECS 注册、能力和领取；任一失败立即恢复旧 Worker 并复核 ready。**
- [ ] **Step 3: 显式补帧资产 50、60。** 通过当前用户授权的 `/assets/{id}/prepare` 逐个提交；只接受精确的用户/asset preview key。不得隐式质检或直接改数据库。
- [ ] **Step 4: 用任务 72 相同项目配置创建新任务。** 记录各阶段时间；不得长期停在 90%，必须在 20 分钟内完成或明确失败，不能留在 processing。
- [ ] **Step 5: 验证 `outputs/task_{id}/final_video.mp4`、`preview.jpg`、output Asset 和项目 `cover_url`。**
- [ ] **Step 6: 安装 Task 9 APK 到解锁实机。** 验证数字人 50/60 第一帧、双列 9:16、新作品封面、播放、保存后 `Movies/Kouboo/` 新增 MediaStore 记录。
- [ ] **Step 7: 等待用户亲测。** 用户确认三项合格后才能另写验收报告和更新 `docs/acceptance/memory.yaml`；此前不声称上线或 100%。

## 最终提交与合并边界

- 每个 Task 只提交列出的文件；每次提交后运行 `git status --short` 和 `git show --stat --oneline HEAD`。
- 不自动 merge 到 main/master，不 push/rebase/reset/clean。
- 完成代码与自动化后，先用中文报告候选 commits、验证证据和用户未提交文件，再申请部署批准。
- ECS/RTX 部署、任务 72 终态化、历史资产补帧均属于独立批准操作。
