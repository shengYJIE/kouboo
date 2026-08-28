# Kouboo 资源排序、单行字幕、全屏素材与生成性能 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改变已验收的抖音解析、Qwen3-4B、CosyVoice、Whisper、LstmSync 参数的前提下，交付可稳定编号和预览的分类资源库、按最新成品排序并即时刷新的项目库、单行无标点字幕、不可静默跳过的全屏素材，以及通过硬性能门槛的统一候选版本。

**Architecture:** 后端以 `Asset.library_sequence` 和现有 `asset_role` 提供唯一数据真相，项目排序复用当前成品 Asset 的 `created_at`；Flutter 只消费后端顺序并复用现有 `just_audio`、`video_player`、`file_picker`；GPU Worker 保留现有 Storyboard/字幕流水线，只增加输入契约、单行切分、一次 H.264 重编码消除和结构化耗时。后端与 GPU 可在独立工作树并行，Flutter 必须等后端响应契约稳定后开始。

**Tech Stack:** FastAPI、SQLAlchemy 2 Async、Alembic、PostgreSQL/SQLite tests、PyTorch Worker、FFmpeg/ffprobe、pytest、Flutter/Riverpod/Dio、just_audio、video_player、file_picker

---

## 0. 实施边界、依赖图与工作树

本任务按用户 `AGENTS.md` 判定为大型跨端任务。实施时使用 `terminal-agent-team`，并严格限制为最多两个外部 Agent 并发；每个代码作者使用独立 Git worktree，任何作者都不得在源工作区写代码。

### 依赖 DAG

| ID | Owner | 输入 | 输出 | 依赖 | 独占写入范围 | 验证 |
| --- | --- | --- | --- | --- | --- | --- |
| B1 | Claude Code（后端） | `d33de79`、已批准规格 | 后端 migration/model/schema/API/tests 提交 | 无 | `backend/**` | backend pytest、migration roundtrip、diff check |
| G1 | Codex CLI（GPU） | `d33de79`、已批准规格 | 字幕、Storyboard、render fast path、timing/tests 提交 | 无 | `gpu_worker/**` | GPU pytest、真实 FFmpeg fixture、diff check |
| C1 | Chief architect | B1/G1 提交和报告 | 跨端 API/渲染契约复核报告 | B1、G1 | 只读 | 独立 diff/test 复核 |
| F1 | Kimi Code（Flutter） | B1 的 `library_sequence`/过滤/排序契约、C1 结论 | Flutter model/state/UI/tests 提交 | B1、C1 | `mobile/**` | analyze、Flutter tests、diff check |
| R1 | 非作者 reviewer | B1/G1/F1 候选 | 分级 review findings | B1、G1、F1 | 只读 | 无 P0/P1 未解决项 |
| I1 | Chief architect | 三个已复核提交 | 统一候选提交 | R1、用户批准合并 | 集成工作树 | 全量本地门禁 |
| E1 | Chief architect | 统一候选 | ECS green + migration 验收 | I1、用户单独批准 | ECS 隔离候选 | health/API/migration smoke |
| X1 | Chief architect | ECS green 候选 | RTX 候选与 2×基准 | E1、用户单独批准 | RTX 候选进程 | register/lease/E2E/perf |
| A1 | Chief architect | ECS+RTX 候选 | release APK 真机验收 | X1 | Android release | 分类/预览/生成/播放/相册 |
| P1 | Chief architect | 全部证据 | 生产切换 | A1、用户单独批准 | production | rollback-ready smoke |

### 冲突边界

- B1 与 G1 文件集合完全分离，可同时执行。
- F1 依赖 B1 的 JSON 字段和过滤规则，B1 未复核前不得启动 F1。
- B1、G1、F1 各自只产出候选 commit；不得自行合并、push、部署或迁移。
- 集成前必须用中文报告候选 commit、测试输出和 review 结果，并取得用户明确合并批准。
- 数据库迁移、ECS green、RTX 候选和生产切换分别是独立批准点；任一批准不推导下一项批准。

### Task 1: 建立可复现基线与三个隔离任务卡

**Files:**
- Create outside repo: `D:/AI-Agent-Workspaces/kouboo/task-cards/B1-backend-library-order.md`
- Create outside repo: `D:/AI-Agent-Workspaces/kouboo/task-cards/G1-gpu-caption-storyboard-performance.md`
- Create outside repo after B1 review: `D:/AI-Agent-Workspaces/kouboo/task-cards/F1-mobile-library-refresh.md`

- [ ] **Step 1: 记录基线，不改源工作区**

Run:

```powershell
git rev-parse --show-toplevel
git branch --show-current
git rev-parse HEAD
git status --short
```

Expected: root 为当前计划 worktree，branch 为 `codex/library-caption-fullscreen-performance`，HEAD 至少包含 `d33de79`，`git status --short` 只允许本计划文件的预期状态。

- [ ] **Step 2: 对三个代码任务创建独立 worktree**

通过 `terminal-agent-team/create-worktree.ps1` 分别创建 B1、G1；F1 等 B1 完成后创建。每个 worktree 都验证：

```powershell
git rev-parse --git-dir
git rev-parse --git-common-dir
git status --short
```

Expected: `git-dir` 与 `git-common-dir` 不同，工作树干净；分支分别为 `ai/B1-backend-library-order/claude`、`ai/G1-gpu-caption-performance/codex`、`ai/F1-mobile-library-refresh/kimi`。

- [ ] **Step 3: 写任务卡并声明禁区**

每张任务卡必须列出上表的 owned scope、禁止 main/source checkout、禁止 merge/push/rebase/reset/clean/deploy/migration apply，并要求作者提交一次或多次原子 commit。

- [ ] **Step 4: 跑未修改基线测试并存档**

Run:

```powershell
Set-Location backend
pytest tests/test_assets.py tests/test_projects.py tests/test_migrations.py -q
Set-Location ../gpu_worker
pytest tests/media/test_captions.py tests/media/test_storyboard.py tests/media/test_final_render.py tests/integration/test_generation_contract.py -q
Set-Location ../mobile
flutter analyze
flutter test test/assets/asset_service_test.dart test/projects/project_service_test.dart test/prototype/prototype_remote_coordinator_test.dart test/prototype/prototype_module_pages_test.dart
```

Expected: 记录每条命令 exit code；已有失败必须在写代码前记录为基线风险，不能把既有失败冒充候选回归。

## 1. Backend track（B1，串行）

### Task 2: 添加可空稳定编号列与唯一约束

**Files:**
- Create: `backend/migrations/versions/m0n1o2p3q456_add_asset_library_sequence.py`
- Modify: `backend/app/models/asset.py:32-96`
- Modify: `backend/app/schemas/asset.py:60-100`
- Modify: `backend/tests/test_migrations.py`
- Test: `backend/tests/test_assets.py`

- [ ] **Step 1: 写 migration roundtrip 和旧资源为空的失败测试**

在 `backend/tests/test_migrations.py` 新增独立 SQLite 文件迁移测试：先升级到 `l9m0n1o2p345` 并插入一条旧 Asset，再升级到 `m0n1o2p3q456`，断言 `PRAGMA table_info(assets)` 含 `library_sequence`、旧行值为 `NULL`、索引存在；降级后断言列和索引消失。

在 `backend/tests/test_assets.py` 新增：

```python
@pytest.mark.asyncio
async def test_legacy_asset_response_has_null_library_sequence(
    client, auth_headers, test_user, db_session
):
    asset = Asset(
        owner_user_id=test_user.id,
        asset_type=AssetType.IMAGE,
        asset_role=AssetRole.MATERIAL,
        filename="legacy.jpg",
        s3_key=f"users/{test_user.id}/assets/image/legacy.jpg",
        mime_type="image/jpeg",
        size_bytes=10,
    )
    db_session.add(asset)
    await db_session.commit()
    response = await client.get(f"/assets/{asset.id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["library_sequence"] is None
```

- [ ] **Step 2: 运行测试确认 RED**

Run:

```powershell
Set-Location backend
pytest tests/test_migrations.py tests/test_assets.py::test_legacy_asset_response_has_null_library_sequence -q
```

Expected: FAIL，原因是 migration/字段/响应尚不存在。

- [ ] **Step 3: 写最小 migration、模型和响应字段**

Migration 固定为：

```python
revision = "m0n1o2p3q456"
down_revision = "l9m0n1o2p345"

def upgrade() -> None:
    with op.batch_alter_table("assets") as batch:
        batch.add_column(sa.Column("library_sequence", sa.Integer(), nullable=True))
    op.create_index(
        "uq_assets_owner_role_library_sequence",
        "assets",
        ["owner_user_id", "asset_role", "library_sequence"],
        unique=True,
        postgresql_where=sa.text("library_sequence IS NOT NULL"),
        sqlite_where=sa.text("library_sequence IS NOT NULL"),
    )

def downgrade() -> None:
    op.drop_index("uq_assets_owner_role_library_sequence", table_name="assets")
    with op.batch_alter_table("assets") as batch:
        batch.drop_column("library_sequence")
```

在 `Asset` 增加：

```python
library_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

在 `AssetResponse` 增加 `library_sequence: int | None = None`，并在 `from_asset()` 的 `data` 字典中加入 `"library_sequence": asset.library_sequence`。

- [ ] **Step 4: 运行 migration 与 schema 测试确认 GREEN**

Run:

```powershell
pytest tests/test_migrations.py tests/test_assets.py::test_legacy_asset_response_has_null_library_sequence -q
```

Expected: PASS。

- [ ] **Step 5: 提交原子 commit**

```powershell
git add backend/migrations/versions/m0n1o2p3q456_add_asset_library_sequence.py backend/app/models/asset.py backend/app/schemas/asset.py backend/tests/test_migrations.py backend/tests/test_assets.py
git commit -m "feat(backend): add stable library asset sequence"
```

### Task 3: 分配分类独立编号并过滤/倒序资源库

**Files:**
- Modify: `backend/app/api/assets.py:1-106`
- Modify: `backend/tests/test_assets.py`

- [ ] **Step 1: 写编号、过滤、排序失败测试**

覆盖以下断言：

```python
assert [voice1["library_sequence"], voice2["library_sequence"]] == [1, 2]
assert avatar1["library_sequence"] == 1
assert material1["library_sequence"] == 1
assert source["library_sequence"] is None
assert temporary["library_sequence"] is None
assert output["library_sequence"] is None
assert [item["filename"] for item in listed] == ["new-material.jpg", "new-avatar.mp4", "new-voice.wav"]
assert {item["asset_role"] for item in listed} == {"voice", "avatar", "material"}
```

另加一个 PostgreSQL-only 并发测试：两个独立 `AsyncSession` 同时为同一用户创建 voice，断言两请求均成功且编号为相邻唯一整数；非 PostgreSQL 环境使用 `pytest.skip("requires PostgreSQL row locking")`，并把该测试列入 ECS green migration smoke。

- [ ] **Step 2: 运行新测试确认 RED**

Run:

```powershell
pytest tests/test_assets.py -k "library_sequence or library_filters or newest_first or concurrent" -q
```

Expected: 新增测试 FAIL；PostgreSQL-only 测试在 SQLite 明确 SKIP。

- [ ] **Step 3: 实现单事务编号分配**

在 `backend/app/api/assets.py` 导入 `func`、`AssetRole`，添加：

```python
LIBRARY_ROLES = (AssetRole.VOICE, AssetRole.AVATAR, AssetRole.MATERIAL)

async def _next_library_sequence(
    db: AsyncSession, user_id: int, role: AssetRole
) -> int:
    await db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    current = await db.scalar(
        select(func.max(Asset.library_sequence)).where(
            Asset.owner_user_id == user_id,
            Asset.asset_role == role,
        )
    )
    return (current or 0) + 1
```

创建 `Asset` 前只对长期三类资源求值：

```python
library_sequence = (
    await _next_library_sequence(db, current_user.id, request.asset_role)
    if not request.temporary and request.asset_role in LIBRARY_ROLES
    else None
)
```

并传入 `Asset(library_sequence=library_sequence, ...)`。不得对旧记录回填，不得在删除时重排。

- [ ] **Step 4: 实现资源库过滤与倒序**

`GET /assets` 查询改为：

```python
select(Asset).where(
    Asset.owner_user_id == current_user.id,
    Asset.is_deleted.is_(False),
    Asset.is_temporary.is_(False),
    Asset.asset_role.in_(LIBRARY_ROLES),
).order_by(Asset.created_at.desc(), Asset.id.desc())
```

- [ ] **Step 5: 运行资源 API 全套测试**

Run:

```powershell
pytest tests/test_assets.py -q
```

Expected: PASS；SQLite 的 PostgreSQL-only 并发用例仅该项 SKIP。

- [ ] **Step 6: 提交原子 commit**

```powershell
git add backend/app/api/assets.py backend/tests/test_assets.py
git commit -m "feat(backend): order and classify library assets"
```

### Task 4: 按当前成功成品时间排序项目

**Files:**
- Modify: `backend/app/api/projects.py:97-150`
- Modify: `backend/tests/test_projects.py`

- [ ] **Step 1: 写排序失败测试**

创建四个同用户项目：旧成品、新成品、仅最近编辑但成品更旧、未生成草稿；为前三个项目建立不同 `created_at` 的 output Asset 并设置 `output_asset_id`，随后修改旧成品项目的 `updated_at`。断言：

```python
assert [item["title"] for item in response.json()] == [
    "new output", "recently edited old output", "old output", "draft"
]
```

再给 `old output` 换上创建时间最新的新 output Asset，重新请求并断言它移动到首位。

- [ ] **Step 2: 运行排序测试确认 RED**

Run:

```powershell
pytest tests/test_projects.py -k "orders_by_current_output or regeneration_moves_project" -q
```

Expected: FAIL，当前接口没有确定排序。

- [ ] **Step 3: 用 alias 外连接实现最小排序**

在 `backend/app/api/projects.py` 导入 `aliased`，把首个查询改为：

```python
OutputAsset = aliased(Asset)
stmt = (
    select(Project)
    .outerjoin(OutputAsset, OutputAsset.id == Project.output_asset_id)
    .where(Project.owner_user_id == current_user.id)
    .order_by(
        OutputAsset.created_at.desc().nullslast(),
        Project.created_at.desc(),
        Project.id.desc(),
    )
)
```

保留现有 cover 和 latest task 查询；禁止使用 `Project.updated_at`，禁止新增项目时间字段。

- [ ] **Step 4: 运行项目 API 全套测试**

Run:

```powershell
pytest tests/test_projects.py -q
```

Expected: PASS。

- [ ] **Step 5: 提交原子 commit**

```powershell
git add backend/app/api/projects.py backend/tests/test_projects.py
git commit -m "fix(backend): show newest generated projects first"
```

### Task 5: Backend track 独立验收

**Files:**
- Verify only: `backend/**`

- [ ] **Step 1: 运行后端目标测试和静态检查**

```powershell
Set-Location backend
pytest tests/test_assets.py tests/test_projects.py tests/test_migrations.py -q
mypy app
git diff --check (git merge-base HEAD d33de79) HEAD
git status --short
```

Expected: pytest/mypy/diff check 全部 exit 0，状态干净，变更仅限 Task 2-4 文件。

- [ ] **Step 2: 收集并交叉复核**

运行 `terminal-agent-team/collect.ps1`，由非 B1 作者检查完整 diff、migration downgrade、用户隔离、锁范围与测试真实性。P0/P1 finding 必须由 B1 修复并重新执行 Step 1。

## 2. GPU track（G1，可与 Backend 并行）

### Task 6: 单行无标点字幕与按显示宽度分时

**Files:**
- Modify: `gpu_worker/worker/media/captions.py:11-34,462-530`
- Modify: `gpu_worker/worker/generation.py:149-210`
- Modify: `gpu_worker/tests/media/test_captions.py:21-105`
- Modify: `gpu_worker/tests/media/test_storyboard.py:332-355`
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`

- [ ] **Step 1: 写标点、宽度、单行和比例时间失败测试**

新增精确用例：

```python
def test_caption_phrases_split_on_punctuation_without_rendering_it():
    assert split_caption_phrases("你好，我是xm。很高兴认识你！") == [
        "你好", "我是xm", "很高兴认识你"
    ]

def test_caption_phrases_use_unicode_display_width_and_never_wrap():
    phrases = split_caption_phrases("中文中文中文中文abcdef", max_display_width=8)
    assert all("\n" not in phrase for phrase in phrases)
    assert all(caption_display_width(phrase) <= 8 for phrase in phrases)

def test_caption_times_are_weighted_and_cover_sentence_exactly():
    events = _caption_events(["你，abcdefgh。"], [900])
    assert [(e.start_ms, e.end_ms, e.text) for e in events] == [
        (0, 100, "你"), (100, 900, "abcdefgh")
    ]
```

更新旧“两行”测试为“所有 event 无换行且宽度不超过上限”。保留 Storyboard 插入区间没有字幕的现有断言。

- [ ] **Step 2: 运行新测试确认 RED**

```powershell
Set-Location gpu_worker
pytest tests/media/test_captions.py tests/media/test_storyboard.py -k "phrase or caption_times or offsets_caption" -q
```

Expected: FAIL，当前实现保留标点、允许换行且平均分时。

- [ ] **Step 3: 用标准库实现宽度和切分**

在 `captions.py` 使用 `re` 和 `unicodedata`，不增加依赖：

```python
CAPTION_BREAKS = re.compile(r"[，。！？；、：,.!?;:\r\n]+")

def caption_display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1 for char in text)

def _split_by_display_width(text: str, max_display_width: int) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_width = 0
    for char in text.strip():
        width = 2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1
        if current and current_width + width > max_display_width:
            chunk = "".join(current).strip()
            if chunk:
                chunks.append(chunk)
            current, current_width = [], 0
        if current or not char.isspace():
            current.append(char)
            current_width += width
    tail = "".join(current).strip()
    if tail:
        chunks.append(tail)
    return chunks

def split_caption_phrases(text: str, max_display_width: int = 32) -> list[str]:
    compact = " ".join(text.split())
    return [
        chunk
        for fragment in CAPTION_BREAKS.split(compact)
        for chunk in _split_by_display_width(fragment, max(1, max_display_width))
    ]
```

- [ ] **Step 4: 按显示宽度累计分配同一 TTS 段时间**

在 `_caption_events()` 中替换 `phrase_count` 平均分配：

```python
from worker.media.captions import caption_display_width, split_caption_phrases

phrases = split_caption_phrases(text)
weights = [caption_display_width(phrase) for phrase in phrases]
total_weight = max(1, sum(weights))
elapsed_weight = 0
for index, (phrase, weight) in enumerate(zip(phrases, weights)):
    phrase_start = start_ms + duration_ms * elapsed_weight // total_weight
    elapsed_weight += weight
    phrase_end = (
        start_ms + duration_ms
        if index == len(phrases) - 1
        else start_ms + duration_ms * elapsed_weight // total_weight
    )
    # 构造原有 CaptionEvent；text 只使用 phrase
```

空文本不生成事件；最后一个事件必须精确落在段结束时间。

- [ ] **Step 5: 运行字幕和生成契约测试**

```powershell
pytest tests/media/test_captions.py tests/media/test_storyboard.py tests/integration/test_generation_contract.py -q
```

Expected: PASS；任何 CaptionEvent.text 均无配置标点、无 `\n`、宽度不超过 32。

- [ ] **Step 6: 提交原子 commit**

```powershell
git add gpu_worker/worker/media/captions.py gpu_worker/worker/generation.py gpu_worker/tests/media/test_captions.py gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/integration/test_generation_contract.py
git commit -m "fix(worker): render punctuation-free single-line captions"
```

### Task 7: 对全屏素材建立不可静默跳过的 Storyboard 契约

**Files:**
- Modify: `gpu_worker/worker/media/storyboard.py:48-123`
- Modify: `gpu_worker/worker/media/scenes.py:23-30,198-265`
- Modify: `gpu_worker/worker/generation.py:435-481`
- Modify: `gpu_worker/worker/media/final_render.py:196-220`
- Modify: `gpu_worker/tests/media/test_storyboard.py`
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`

- [ ] **Step 1: 写缺流、漏插入、非连续时间轴和 expected duration 失败测试**

新增测试覆盖：

```python
with pytest.raises(ValueError, match="audio stream"):
    validate_storyboard_contract(segments, intervals, assets_with_video_without_audio)

with pytest.raises(ValueError, match="exactly one full_insert"):
    validate_storyboard_contract(segments_with_insert, speech_only_intervals, assets)

with pytest.raises(ValueError, match="continuous"):
    validate_storyboard_contract(segments, intervals_with_gap, assets)
```

在 `test_final_render_uses_storyboard_embedded_audio` 的 fake `storyboard_render` 中捕获 `scene_request.expected_duration_ms` 并断言等于 `intervals[-1].end_ms`，不是纯口播时长。

- [ ] **Step 2: 运行测试确认 RED**

```powershell
pytest tests/media/test_storyboard.py tests/integration/test_generation_contract.py -k "storyboard_contract or expected_duration or audio_stream" -q
```

Expected: FAIL，当前没有完整契约且 final_render 传入纯口播时长。

- [ ] **Step 3: 扩展现有 AssetInfo，不创建第二套探针模型**

把 `AssetInfo` 增加：

```python
has_video: bool = True
has_audio: bool = True
```

默认值只用于兼容现有手工测试 fixture；生产 `get_asset_info()` 必须显式填写探测结果。把该函数的 ffprobe 输出改为 JSON `stream=codec_type,duration,width,height:format=duration`，从 streams 计算 `has_video`/`has_audio`；`duration_ms` 仍优先有效视频流时长、否则 format duration。视频全屏素材若无 video 或 audio stream，`run_generation()` 明确抛出：

```python
if not asset_info.has_video:
    raise ValueError(f"storyboard video asset {asset_id} has no video stream")
if not asset_info.has_audio:
    raise ValueError(f"storyboard video asset {asset_id} has no audio stream")
```

- [ ] **Step 4: 在 build 后执行纯函数契约校验**

在 `storyboard.py` 从标准库导入 `itertools.pairwise`，添加 `validate_storyboard_contract(speech_segments, intervals, assets)`，逐项验证：

```python
assert intervals[0].start_ms == 0
assert all(left.end_ms == right.start_ms for left, right in pairwise(intervals))
assert all(item.end_ms > item.start_ms for item in intervals)
```

对每个配置的 `insert_asset_id` 统计恰好一个 `full_insert`；视频 interval duration 必须等于 `StoryboardAsset.duration_ms`；最终 `end_ms` 必须等于所有 speech duration 与 insert duration 之和。用显式 `ValueError` 替换生产 `assert`。

`run_generation()` 在 `build_storyboard()` 后立即调用该函数。

- [ ] **Step 5: 修正 Storyboard render timeout 基准**

在 `final_render.py` 构造 `StoryboardRenderRequest` 时固定：

```python
expected_duration_ms=request.storyboard[-1].end_ms
```

- [ ] **Step 6: 跑 Storyboard 与真实 FFmpeg 集成测试**

```powershell
pytest tests/media/test_storyboard.py tests/integration/test_generation_contract.py -q
```

Expected: PASS，并保留“数字人 → 全屏视频（原声）→ 数字人”、插入区无字幕、不丢句不重句的断言。

- [ ] **Step 7: 提交原子 commit**

```powershell
git add gpu_worker/worker/media/storyboard.py gpu_worker/worker/media/scenes.py gpu_worker/worker/generation.py gpu_worker/worker/media/final_render.py gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/integration/test_generation_contract.py
git commit -m "fix(worker): enforce fullscreen storyboard integrity"
```

### Task 8: 消除最终重复 H.264 编码并保留质量门禁

**Files:**
- Modify: `gpu_worker/worker/media/captions.py:462-530`
- Modify: `gpu_worker/worker/media/final_render.py:244-394`
- Modify: `gpu_worker/tests/media/test_captions.py`
- Modify: `gpu_worker/tests/media/test_final_render.py`
- Modify: `gpu_worker/tests/media/test_storyboard.py`

- [ ] **Step 1: 写字幕编码参数、fast path 和 fallback 失败测试**

捕获命令并断言：

```python
assert ["-c:v", "libx264"] == command[command.index("-c:v"):command.index("-c:v") + 2]
assert command[command.index("-preset") + 1] == "veryfast"
assert command[command.index("-crf") + 1] == "23"
assert command[command.index("-pix_fmt") + 1] == "yuv420p"
assert command[command.index("-c:a") + 1] == "copy"
```

最终封装测试至少覆盖三条路径：

1. 合规 Storyboard intermediate：`-c:v copy -c:a copy`，只有一个 input。
2. 合规无 Storyboard intermediate：`-c:v copy -c:a aac`，第二个 input 是 `temp_audio.wav`。
3. 不合规 intermediate：包含原有 scale/pad/fps/tpad 和 `-c:v libx264` fallback。

- [ ] **Step 2: 运行目标测试确认 RED**

```powershell
pytest tests/media/test_captions.py tests/media/test_final_render.py tests/media/test_storyboard.py -k "veryfast or stream_copy or fallback or embedded_audio" -q
```

Expected: FAIL，当前字幕未固定编码参数且最终永远重新编码。

- [ ] **Step 3: 固定字幕阶段编码契约**

`render_captions()` 的 ffmpeg 参数在 ASS filter 后使用：

```python
"-c:v", "libx264",
"-preset", "veryfast",
"-crf", "23",
"-pix_fmt", "yuv420p",
"-c:a", "copy",
```

不更改画布、帧率、字体、字号或 ASS 内容规则。

- [ ] **Step 4: 提取一次 probe 并选择封装路径**

在 `final_render.py` 添加最小私有 helper `_probe_media_contract(path)`，复用当前 ffprobe JSON 字段并返回 `codec_name/width/height/r_frame_rate/pix_fmt/stream types/duration`。只有全部满足下列条件才返回 true：H.264、目标宽高、25/1、yuv420p、有视频和音频、duration 与 `total_duration_ms` 在现有误差阈值内。

合规路径构造：

```python
mux_cmd = ["ffmpeg", "-y", "-i", video_for_mux]
if request.storyboard:
    mux_cmd += ["-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-c:a", "copy"]
else:
    mux_cmd += ["-i", str(temp_audio_path), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac"]
mux_cmd += ["-t", str(total_duration_ms / 1000), "-shortest", "-movflags", "+faststart", str(partial_output)]
```

不合规时原样使用现有 scale/pad/fps/tpad/libx264/aac fallback。最终 ffprobe、完整解码、duration 检查、原子 replace 全部保留。

- [ ] **Step 5: 运行 render 单元与真实 FFmpeg 测试**

```powershell
pytest tests/media/test_captions.py tests/media/test_final_render.py tests/media/test_storyboard.py -q
```

Expected: PASS；真实输出仍为 1080×1920、25fps、H.264/yuv420p、AAC，且视频可完整解码。

- [ ] **Step 6: 提交原子 commit**

```powershell
git add gpu_worker/worker/media/captions.py gpu_worker/worker/media/final_render.py gpu_worker/tests/media/test_captions.py gpu_worker/tests/media/test_final_render.py gpu_worker/tests/media/test_storyboard.py
git commit -m "perf(worker): avoid redundant final video encoding"
```

### Task 9: 输出不含敏感内容的阶段耗时

**Files:**
- Modify: `gpu_worker/worker/generation.py:266-596`
- Modify: `gpu_worker/worker/media/final_render.py:142-454`
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`
- Modify: `gpu_worker/tests/media/test_final_render.py`

- [ ] **Step 1: 写结构化 timing 日志失败测试**

用 `caplog` 和 monkeypatched `time.monotonic()` 断言日志只包含：

```text
generation_timing task_id=7 stage=asset_download duration_ms=...
generation_timing task_id=7 stage=tts duration_ms=...
generation_timing task_id=7 stage=whisper_validation duration_ms=...
generation_timing task_id=7 stage=lstmsync duration_ms=...
generation_timing task_id=7 stage=storyboard duration_ms=...
generation_timing task_id=7 stage=captions duration_ms=...
generation_timing task_id=7 stage=finalize_validate duration_ms=...
generation_timing task_id=7 stage=oss_upload duration_ms=...
```

并断言日志不含测试 token、预签名 query、reference text 或完整 script。

- [ ] **Step 2: 运行 timing 测试确认 RED**

```powershell
pytest tests/integration/test_generation_contract.py tests/media/test_final_render.py -k timing -q
```

Expected: FAIL，当前没有结构化阶段耗时。

- [ ] **Step 3: 添加一个最小计时 helper 并在边界调用**

使用标准库 `time.monotonic()`：

```python
def _log_timing(task_id: int, stage: str, started: float) -> None:
    logger.info(
        "generation_timing task_id=%s stage=%s duration_ms=%s",
        task_id,
        stage,
        round((time.monotonic() - started) * 1000),
    )
```

只传 task_id、固定 stage 名和整数耗时；不得传 URL、input_data、文案、凭证或文件 query。

- [ ] **Step 4: 运行 timing 与生成契约测试**

```powershell
pytest tests/integration/test_generation_contract.py tests/media/test_final_render.py -q
```

Expected: PASS。

- [ ] **Step 5: 提交原子 commit**

```powershell
git add gpu_worker/worker/generation.py gpu_worker/worker/media/final_render.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/media/test_final_render.py
git commit -m "perf(worker): log generation stage timings"
```

### Task 10: GPU track 独立验收

**Files:**
- Verify only: `gpu_worker/**`

- [ ] **Step 1: 运行 GPU 全量目标矩阵**

```powershell
Set-Location gpu_worker
pytest tests/media/test_captions.py tests/media/test_storyboard.py tests/media/test_final_render.py tests/integration/test_generation_contract.py tests/integration/test_p3_pipeline.py tests/tts/test_content_integrity.py -q
git diff --check (git merge-base HEAD d33de79) HEAD
git status --short
```

Expected: 全部 exit 0，状态干净，变更仅限 Task 6-9 文件。

- [ ] **Step 2: 非作者交叉复核**

重点复核：无降级模型质量；无误用 avatar 原音轨；Storyboard video 无音轨时明确失败；fast path 仍执行最终 probe、完整解码和原子发布；P0/P1 finding 清零。

## 3. Flutter track（F1，必须等 Backend 契约复核）

### Task 11: 消费资源编号/媒体类型并在生成成功后刷新列表

**Files:**
- Modify: `mobile/lib/features/assets/models/asset.dart:19-169`
- Modify: `mobile/lib/features/prototype/prototype_state.dart:132-164,635-671,850-873,1030-1131,1554-1580`
- Modify: `mobile/test/assets/asset_service_test.dart`
- Modify: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

- [ ] **Step 1: 写 JSON、顺序和成功刷新失败测试**

`asset_service_test.dart` 断言：

```dart
expect(asset.librarySequence, 7);
expect(asset.mimeType, 'video/mp4');
```

`prototype_remote_coordinator_test.dart` 构造生成 completed 后第二次 `/projects` 返回新项目在首位，断言：

```dart
await store.startRemoteGeneration(request);
expect(store.state.generation.status, GenerationStatus.completed);
expect(store.state.generation.videoUrl, currentTaskVideoUrl);
expect(store.state.projects.first.id, newlyGeneratedProjectId);
verify(apiClient.get<List<dynamic>>('/projects')).called(2);
verify(apiClient.get<List<dynamic>>('/assets')).called(2);
```

再让刷新请求失败，断言 generation 仍 completed、videoUrl 不变、旧 projects/assets 不被清空、`libraryStatus == SyncStatus.error`。

- [ ] **Step 2: 运行测试确认 RED**

```powershell
Set-Location mobile
flutter test test/assets/asset_service_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: FAIL，模型无字段且生成后没有 reload。

- [ ] **Step 3: 增加最小字段映射**

`Asset` 增加：

```dart
final int? librarySequence;
final String mimeType; // constructor default: application/octet-stream
```

构造/JSON 使用：

```dart
librarySequence: (json['library_sequence'] as num?)?.toInt(),
mimeType: (json['mime_type'] ?? 'application/octet-stream').toString(),
```

构造函数令 `librarySequence` 可空、`mimeType` 默认 `application/octet-stream`，以保持现有 fixture 兼容；`toJson()`、`copyWith()` 必须原样保留这两个字段。`PrototypeAsset` 同步增加同样的可选/默认字段，`_prototypeAsset()` 原样映射；不得用 App 本地索引伪造旧资源编号。

- [ ] **Step 4: 生成完成后独立刷新，刷新失败不覆盖成品**

在 `startRemoteGeneration()` 先按当前逻辑写入 `PrototypeGeneration`，仅当 `task.status.name == 'completed'` 时再：

```dart
await loadRemoteLibraries();
```

`loadRemoteLibraries()` catch 中保留 `state.projects` 和 `state.assets`，只设置 `libraryStatus/error`；不得改写 generation。项目页进入时现有 `loadRemoteLibraries` 入口继续使用。

- [ ] **Step 5: 运行模型与刷新测试确认 GREEN**

```powershell
flutter test test/assets/asset_service_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: PASS。

- [ ] **Step 6: 提交原子 commit**

```powershell
git add mobile/lib/features/assets/models/asset.dart mobile/lib/features/prototype/prototype_state.dart mobile/test/assets/asset_service_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart
git commit -m "fix(mobile): refresh newest project after generation"
```

### Task 12: 分类资源 UI、长期素材上传和可控预览

**Files:**
- Create: `mobile/lib/features/prototype/pages/prototype_resource_preview.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_library_pages.dart:142-173`
- Modify: `mobile/lib/features/prototype/prototype_state.dart:1179-1286,1646-1736`
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`
- Modify: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

- [ ] **Step 1: 写三分类、编号、排除项、上传和预览失败测试**

Widget 测试构造后端已经过滤后的 voice/avatar/material 数据，断言：

```dart
expect(find.text('音频'), findsOneWidget);
expect(find.text('数字人'), findsOneWidget);
expect(find.text('素材'), findsOneWidget);
expect(find.text('全部'), findsNothing);
expect(find.text('音频 2'), findsOneWidget);
expect(find.text('legacy-voice.wav'), findsOneWidget);
```

`source/output/temporary` 的排除只在 Backend API 测试和正式 E2E 验证，Flutter 不复制服务端过滤规则。切换分类后断言音频单列、数字人和素材双列；点击播放只保留一个 audio player；数字人卡片使用 `thumbnailUrl`；图片打开大图、视频打开播放器。过期 URL 第一次失败时调用 download URL 第二次，再失败显示“资源不可用”且调用总数为 2。

长期素材上传测试断言 `AssetService.uploadAsset` 参数为 role material、`temporary == false`、无 projectId，完成后新资源位于素材分类首位。

- [ ] **Step 2: 运行 Widget/Coordinator 测试确认 RED**

```powershell
flutter test test/prototype/prototype_module_pages_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: FAIL，当前资源页无分类/预览/长期素材入口。

- [ ] **Step 3: 实现长期素材上传，不触碰临时成片素材**

在 `RemoteCoordinator` 添加：

```dart
Future<remote_asset.Asset> uploadLibraryMaterial(File file) async {
  final assets = _assets;
  if (assets == null) throw StateError('资源服务不可用');
  final id = await assets.uploadAsset(
    file: file,
    type: remote_asset.AssetType.material,
    role: remote_asset.AssetRole.material,
    temporary: false,
    onProgress: (_) {},
  );
  return assets.getAsset(id);
}
```

Store 添加 `uploadMaterial(File)`，成功后把 `_prototypeAsset(asset)` 放在列表首位。保留 `attachTemporaryMaterial()` 和 `uploadTemporaryMaterial()` 原状。

- [ ] **Step 4: 实现最小三标签资源页**

把 `PrototypeResourcesPage` 改为 `ConsumerStatefulWidget`，状态只有当前分类、当前音频 ID/AudioPlayer。数据先按 role/temporary 过滤，再保持后端现有顺序。标题规则：

```dart
String _assetLabel(PrototypeAsset asset, String category) =>
    asset.librarySequence == null
        ? asset.name
        : '$category ${asset.librarySequence}';
```

音频使用 ListView 卡片；数字人/素材使用 2 列 GridView。素材页的 FilePicker 只允许常用图片/视频扩展名，并调用 `uploadMaterial`；不要增加依赖或把临时成片素材写入长期库。

- [ ] **Step 5: 实现一次重试的预览组件**

`prototype_resource_preview.dart` 只复用现有依赖：图片 `Image.network`、视频 `VideoPlayerController.networkUrl`。构造参数接收 `Future<String> Function() resolveUrl`；初次加载失败后自动重新 resolve 一次，第二次失败显示“资源不可用”。关闭 Dialog 时 dispose controller；音频切换前 stop 上一条。

- [ ] **Step 6: 运行 UI/状态测试确认 GREEN**

```powershell
flutter test test/prototype/prototype_module_pages_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: PASS。

- [ ] **Step 7: 运行 Flutter 全门禁并提交**

```powershell
flutter analyze
flutter test
git diff --check (git merge-base HEAD d33de79) HEAD
git status --short
```

Expected: analyze 无 issue、全部 tests PASS、状态干净、变更仅限 Task 11-12 文件。

```powershell
git add mobile/lib/features/assets/models/asset.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/pages/prototype_library_pages.dart mobile/lib/features/prototype/pages/prototype_resource_preview.dart mobile/test/assets/asset_service_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart mobile/test/prototype/prototype_module_pages_test.dart
git commit -m "feat(mobile): add classified previewable asset library"
```

## 4. 候选集成与本地硬闸门

### Task 13: 收集三条 track、独立 review，并请求合并批准

**Files:**
- Verify only; no merge before approval

- [ ] **Step 1: 收集每个 Agent 的实际状态**

对 B1/G1/F1 分别运行 `collect.ps1`，核对 exit code、timeout、`git status --short`、`git diff --check`、相对 `d33de79` 的 commits 和 changed files。Agent 的文字报告不能替代命令证据。

- [ ] **Step 2: 非作者做 material review**

Backend 作者不能审 Backend；GPU 作者不能审 GPU；Flutter 作者不能审 Flutter。报告每项 finding 的 severity、文件和行号。所有 P0/P1 修复后必须重跑对应 track 的全部测试。

- [ ] **Step 3: 中文报告并等待用户明确合并批准**

报告固定包含：

```text
候选 commits：B1=<hashes>，G1=<hashes>，F1=<hashes>
验证：每条命令、exit code、通过/跳过数量
review：无未解决 P0/P1
建议合并顺序：B1 -> G1 -> F1
尚未执行：merge、migration、ECS、RTX、Android release
```

没有用户明确“批准合并这些候选 commit”不得进入 Task 14。

### Task 14: 在集成工作树形成统一候选

**Files:**
- Merge approved commits only

- [ ] **Step 1: 创建独立集成 worktree**

从 `d33de79` 创建 `codex/library-caption-fullscreen-performance-integration`，确认工作树干净且不等于任何 Agent worktree。

- [ ] **Step 2: 按批准顺序合入候选 commits**

使用非交互 `git cherry-pick <approved-hash>`；遇到冲突停止并报告，不自行扩大范围，不 rebase/reset。

- [ ] **Step 3: 运行统一本地测试矩阵**

```powershell
Set-Location backend
pytest -q
mypy app
Set-Location ../gpu_worker
pytest -q
Set-Location ../mobile
flutter analyze
flutter test
Set-Location ..
git diff --check (git merge-base HEAD d33de79) HEAD
git status --short
```

Expected: 全部 exit 0；只允许已批准 commits；无 secrets、构建产物或临时诊断文件进入 Git。

- [ ] **Step 4: 固化统一候选 commit/hash**

若 cherry-pick 后无需额外改动，记录当前 HEAD；若集成修复不可避免，先写失败测试、最小修复、重跑全矩阵，并创建单独 `fix(integration): ...` commit。报告统一候选 hash，不 push。

## 5. 数据库、ECS、RTX、性能和 Android 上线硬闸门

### Task 15: 数据库迁移与 ECS green（需要单独批准）

**Files:**
- No source edits expected

- [ ] **Step 1: 等待数据库迁移与 ECS green 明确批准**

批准文本必须明确包含统一候选 hash、允许应用 `m0n1o2p3q456`、允许在 ECS green 隔离端口部署。没有批准不执行 SSH、migration apply 或容器变更。

- [ ] **Step 2: 迁移前只读备份与 head 检查**

记录数据库 backup artifact、`alembic current`、`alembic heads`；Expected: 唯一 head 为 `m0n1o2p3q456`，备份可读且不覆盖旧备份。

- [ ] **Step 3: ECS green 应用迁移并部署统一候选**

只在 green 隔离实例执行 `alembic upgrade head` 和候选启动；不切正式 Caddy/API 入口。

- [ ] **Step 4: ECS green API 硬闸门**

验证：health；旧 Asset `library_sequence=null`；新 voice/avatar/material 独立从 1 递增；source/output/temp 不在 `GET /assets`；资源 newest-first；项目按 current output newest-first；用户隔离；并发创建无重复编号。任一失败停止，不进入 RTX。

### Task 16: RTX 候选与性能 A/B（需要单独批准）

**Files:**
- No source edits expected

- [ ] **Step 1: 等待 RTX 候选切换明确批准**

批准必须列出统一候选 hash、当前生产 Worker hash/PID、失败即恢复的旧命令。不得把 ECS 批准推导为 RTX 批准。

- [ ] **Step 2: 验证候选进程、健康、注册和领取**

候选启动后依次验证进程 cwd/hash、模型加载、ECS worker registration、lease/heartbeat。任一失败立即停止候选并恢复旧 Worker。

- [ ] **Step 3: 同输入跑基线和候选各至少两次**

固定同一 RTX、同一项目/文案/数字人/声音/全屏视频。记录结构化阶段耗时；不能拿不同输入比较。

- [ ] **Step 4: 性能与质量判定**

硬门槛：最终 render 阶段至少下降 20%，E2E 至少下降 10%；输出 1080×1920、25fps、H.264/yuv420p、AAC；完整解码；时长误差合格；全屏视频原声；数字人→素材→数字人；插入区无字幕；字幕单行无标点；TTS 内容与口型现有门禁全部通过。任何一项失败恢复旧 Worker，候选不得生产切换。

### Task 17: release APK 与 Android 真机 E2E

**Files:**
- Generated outside Git: `mobile/build/app/outputs/flutter-apk/*.apk`

- [ ] **Step 1: 构建正式签名 release APK**

使用已安全备份的正式 keystore/environment，不把凭证打印到日志或写入 Git：

```powershell
Set-Location mobile
flutter build apk --release
```

Expected: exit 0，记录 APK SHA-256、applicationId、versionName/versionCode、统一候选 hash。

- [ ] **Step 2: 安装到已连接 Android 真机**

先用 `adb devices` 确认唯一已授权设备；安装前不清除用户数据，除非用户另行批准。安装后确认包版本为本次 release。

- [ ] **Step 3: 自动化与人工真机硬闸门**

逐项验证：三分类；每类新编号从上线后 1 递增且最新在顶；旧资源不伪造编号；抖音 source 不显示；音频试播；数字人第一帧与视频播放；图片/视频素材预览；长期素材上传；生成成功后无需重启新项目在顶部；当前任务成品可播放；字幕单行无标点按标点切换；全屏视频完整插入并保留原声后切回数字人；保存到相册可见；记录真实 E2E 时间。

- [ ] **Step 4: 只有用户亲自确认后更新项目记忆**

用户未亲自回复验收通过前，不把本批功能写入“已锁定合格功能”。已锁定的抖音解析、AI 改写、数字人导入、既有生成能力配置不得因本任务调整。

### Task 18: 生产切换与回滚（需要最后单独批准）

**Files:**
- No source edits expected

- [ ] **Step 1: 报告所有候选证据并等待生产切换批准**

报告统一 hash、ECS migration/green、RTX A/B、Android SHA-256、真机结果、旧版本回滚点。没有明确批准不切 Caddy/API/Worker production。

- [ ] **Step 2: 执行批准范围内的生产切换**

先 ECS，再 RTX；每一步单独 health/registration/lease/smoke。失败立即按已记录命令恢复 `01c67a9ef2fdb6400c9b2debb0d31a8d53dc7864`，不自动 downgrade 数据库或删除新列/用户数据。

- [ ] **Step 3: 生产 smoke 与最终报告**

用正式 API 创建一个最小真实生成任务，验证任务终态、OSS 成品、项目首位、手机播放/相册和日志无敏感信息；报告已完成、未完成、性能数字、回滚状态和用户记忆更新状态。

## 6. 计划自审结果

- 规格覆盖：资源三分类/稳定编号/旧资源 null/排除 source-output-temp/长期素材入口/预览一次重试、项目 current-output 排序与生成后刷新、单行无标点 Unicode 宽度/比例分时、全屏素材契约/原声/时长/回切、stream-copy/fallback/质量门禁/结构化耗时、ECS/RTX/Android/生产独立批准点均有对应任务。
- 范围约束：没有改变抖音解析、Qwen3-4B、CosyVoice、Whisper、LstmSync 配置；没有新增 Flutter 或 Python 依赖；没有新增项目排序字段；没有把临时相册素材持久化到资源库。
- 类型一致性：后端 JSON `library_sequence` → Dart `librarySequence` → `PrototypeAsset.librarySequence`；媒体识别统一为后端 `mime_type` → Dart `mimeType`；全屏插入继续使用 `insert_asset_id`；项目排序继续使用 `output_asset_id`。
- 占位符检查：计划中的每个代码动作、测试命令、预期结果和审批边界均已明确，没有留待实施者自行猜测的步骤。
