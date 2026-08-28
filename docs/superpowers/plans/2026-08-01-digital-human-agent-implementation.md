# 智能口播数字人 Agent 实施计划

> 执行本计划时必须使用 `superpowers:executing-plans`；每项功能实现使用 `superpowers:test-driven-development`，出现失败先使用 `superpowers:systematic-debugging`，阶段完成前使用 `superpowers:verification-before-completion`。

**目标：** 交付模块化多用户口播数字人系统，以及可安装的 Android APK、iOS IPA 和 HarmonyOS NEXT HAP；阿里云 ECS 负责 API/状态/存储协调，RTX 5090 负责模型推理和渲染。

**架构：** 单体模块化 FastAPI 后端 + PostgreSQL + Redis + 私有 OSS；独立无状态 GPU Worker 主动领任务；Flutter 共享 Android/iOS/HarmonyOS NEXT 产品逻辑。以句子为最小编辑和缓存单元，所有音频、口型、字幕和素材共享句子时间轴。

**技术栈：** Python 3.11、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL、Redis、Pydantic 2、pytest、Docker Compose、PyTorch/ONNX Runtime、FFmpeg、Qwen3-4B、Whisper Turbo、Fun-CosyVoice3-0.5B、LstmSync、Flutter/Dart、OpenHarmony Flutter/ArkTS。

**正式规格：** `docs/superpowers/specs/2026-08-01-digital-human-agent-design.md`

## 执行约束

- `D:\kouboo` 当前不是 Git 仓库。任务 0 必须先得到用户对“初始化 Git 仓库”的明确批准。
- 不自动部署生产服务器、不修改生产数据库、不执行系统级配置；这些动作逐次申请批准。
- 不自动合并到 `main/master`、不推送、不创建正式发布；候选提交和验证证据先用中文报告。
- 大型实施阶段按 `terminal-agent-team` 组织；所有写代码的外部 Agent 使用项目外独立 worktree，最多两个并发，明确文件所有权。
- 不把商用许可原件、Cookie、OSS 密钥、数据库密码或模型服务凭据提交到 Git。
- P0 基线没有通过前，不开始移动端完整功能开发。

## 建议仓库结构

```text
kouboo/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── auth/
│   │   ├── assets/
│   │   ├── imports/
│   │   ├── projects/
│   │   ├── jobs/
│   │   ├── renders/
│   │   └── db/
│   ├── migrations/
│   └── tests/
├── gpu_worker/
│   ├── worker/
│   │   ├── capabilities/
│   │   ├── models/
│   │   └── media/
│   └── tests/
├── mobile/
│   ├── lib/
│   ├── test/
│   ├── integration_test/
│   ├── android/
│   ├── ios/
│   └── ohos/
├── infra/
│   ├── compose/
│   ├── ecs/
│   └── gpu/
├── contracts/
│   └── openapi/
├── model_licenses/
│   └── README.md
└── docs/
```

只在真实需求出现时拆分上述模块；不要先建立抽象基类、插件框架或独立微服务。

---

## 阶段 P0：工程与模型可复现基线

### 任务 0：初始化工程仓库和安全基线

**前置批准：** 用户明确同意在 `D:\kouboo` 初始化 Git。

**拟建文件：**

- `.gitignore`
- `.editorconfig`
- `.env.example`
- `README.md`
- `model_licenses/README.md`
- `docs/development/environment.md`

**步骤：**

1. 记录当前目录和用户文件，确认 `.superpowers`、`.playwright-cli`、`output` 和模型大文件不进入版本库。
2. 先写检查脚本测试：禁止常见密钥模式、模型大文件和临时媒体进入 Git staged files。
3. 初始化 Git，建立非 `main/master` 的功能分支。
4. 创建最小目录结构、环境样例和开发说明。
5. 运行安全检查和 `git status`，确认只有预期文件。

**验证：**

```powershell
git status --short
git check-ignore -v moxing\256m.onnx
```

### 任务 1：建立 LstmSync 金标与兼容性探针

**拟建文件：**

- `gpu_worker/pyproject.toml`
- `gpu_worker/worker/probes/runtime_probe.py`
- `gpu_worker/worker/capabilities/lipsync/lstmsync_adapter.py`
- `gpu_worker/tests/probes/test_runtime_probe.py`
- `gpu_worker/tests/lipsync/test_lstmsync_contract.py`
- `gpu_worker/tests/fixtures/README.md`
- `docs/benchmarks/lstmsync-baseline.md`

**测试先行：**

1. 写失败测试：探针必须报告 Python、CUDA、GPU、PyTorch、ONNX Provider、FFmpeg、显存和权重哈希。
2. 写失败测试：LstmSync 适配器只接受显式路径、25fps 视频和 16kHz 音频，并产生结构化结果。
3. 实现最小探针和现有 `lstmsync_func_onnx.py` 的薄封装，不改模型算法。
4. 用已提供人物/音频素材建立一份短金标；记录帧数、时长、分辨率、音轨和哈希。
5. 在 RTX 5090 实机运行 1/3/5/10 分钟基准；记录冷/热启动、峰值显存/RAM/临时磁盘。

**验证：**

```powershell
python -m pytest gpu_worker/tests/probes gpu_worker/tests/lipsync -q
python -m gpu_worker.worker.probes.runtime_probe
```

### 任务 2：实现分段口型处理以支持 10 分钟上限

**拟建文件：**

- `gpu_worker/worker/capabilities/lipsync/chunker.py`
- `gpu_worker/worker/capabilities/lipsync/pipeline.py`
- `gpu_worker/worker/media/ffmpeg.py`
- `gpu_worker/tests/lipsync/test_chunker.py`
- `gpu_worker/tests/lipsync/test_pipeline.py`

**测试先行：**

1. 测试句子/固定上限切段覆盖全部音频且无重叠、无空洞。
2. 测试输入 10 分钟时不会构造完整帧列表驻留内存。
3. 测试各段统一 25fps、无音轨，拼接后帧数和总时长正确。
4. 实现生成器式读取、分段 LstmSync、片段校验和无重编码/受控重编码拼接。
5. 与任务 1 金标比较短视频输出，确保封装没有质量回退。

**验证：**

```powershell
python -m pytest gpu_worker/tests/lipsync -q
```

**P0 闸门：** LstmSync 在 5090 上可复现运行；10 分钟分段基准无 OOM；金标没有黑帧、丢帧和音画时长差。未通过则停止后续产品开发并先解决模型基线。

---

## 阶段 P1：ECS 核心与无状态 GPU Worker

### 任务 3：FastAPI、数据库和配置骨架

**拟建文件：**

- `backend/pyproject.toml`
- `backend/app/main.py`
- `backend/app/config.py`
- `backend/app/db/base.py`
- `backend/app/db/session.py`
- `backend/app/api/health.py`
- `backend/tests/test_health.py`
- `infra/compose/docker-compose.dev.yml`

**测试先行：**

1. 健康检查测试必须区分进程存活、数据库就绪和 Redis 就绪。
2. 配置测试必须拒绝缺少生产密钥的生产模式。
3. 实现最小应用工厂、结构化日志和 request_id 中间件。
4. 本地 Compose 只启动 PostgreSQL、Redis 和兼容 S3 的开发存储；应用从主机运行以缩短反馈。

**验证：**

```powershell
python -m pytest backend/tests/test_health.py -q
```

### 任务 4：账号密码认证与用户隔离基础

**拟建文件：**

- `backend/app/auth/models.py`
- `backend/app/auth/schemas.py`
- `backend/app/auth/service.py`
- `backend/app/auth/routes.py`
- `backend/app/auth/dependencies.py`
- `backend/migrations/versions/*_create_users_and_tokens.py`
- `backend/tests/auth/test_registration.py`
- `backend/tests/auth/test_login_refresh_logout.py`
- `backend/tests/auth/test_rate_limit.py`

**测试先行：**

1. 注册测试覆盖邮箱/账号唯一性、密码策略和规范化。
2. 测试数据库只存 Argon2id 哈希，不存密码和明文刷新令牌。
3. 测试访问令牌过期、刷新轮换、退出撤销和重复使用检测。
4. 测试登录和注册限流。
5. 实现满足测试的最小认证服务。

**验证：**

```powershell
python -m pytest backend/tests/auth -q
```

### 任务 5：私有 OSS 上传与独立资源库

**拟建文件：**

- `backend/app/assets/models.py`
- `backend/app/assets/schemas.py`
- `backend/app/assets/storage.py`
- `backend/app/assets/service.py`
- `backend/app/assets/routes.py`
- `backend/migrations/versions/*_create_assets.py`
- `backend/tests/assets/test_upload_sessions.py`
- `backend/tests/assets/test_tenant_isolation.py`
- `backend/tests/assets/test_media_validation.py`

**测试先行：**

1. 两个用户分别创建声音、人物和素材，测试列表/读取/更新/删除不可交叉。
2. 测试签名 URL 只绑定一个对象、方法和短时有效期。
3. 测试分片上传完成前资源不可用。
4. 测试 MIME、大小、时长、像素、校验和及真实解码失败。
5. 实现资源状态机：`UPLOADING -> VALIDATING -> READY | REJECTED`。

**验证：**

```powershell
python -m pytest backend/tests/assets -q
```

### 任务 6：任务状态机、租约和 GPU Worker 协议

**拟建文件：**

- `backend/app/jobs/models.py`
- `backend/app/jobs/schemas.py`
- `backend/app/jobs/service.py`
- `backend/app/jobs/worker_routes.py`
- `backend/app/jobs/user_routes.py`
- `backend/migrations/versions/*_create_jobs_and_artifacts.py`
- `backend/tests/jobs/test_state_machine.py`
- `backend/tests/jobs/test_lease_recovery.py`
- `backend/tests/jobs/test_idempotency.py`
- `gpu_worker/worker/client.py`
- `gpu_worker/worker/runner.py`
- `gpu_worker/tests/test_worker_runner.py`

**测试先行：**

1. 明确允许的状态转换，非法转换必须失败。
2. 模拟 Worker 心跳停止，测试租约到期重新排队。
3. 测试同一幂等键只产生一个逻辑任务/Artifact。
4. 测试用户只能查看和取消自己的任务。
5. 测试 Worker 仅获得当前任务的短时对象 URL。
6. 实现轮询领取、心跳、进度、成功、失败和协作式取消。

**验证：**

```powershell
python -m pytest backend/tests/jobs gpu_worker/tests/test_worker_runner.py -q
```

### 任务 7：GPU 能力注册和资源调度

**拟建文件：**

- `gpu_worker/worker/capabilities/registry.py`
- `gpu_worker/worker/resources.py`
- `gpu_worker/worker/health.py`
- `gpu_worker/tests/test_capability_registry.py`
- `gpu_worker/tests/test_resource_scheduler.py`

**测试先行：**

1. 测试能力未加载时不领取对应任务。
2. 测试重任务串行，中任务受显存预算限制，短任务只在配置允许时并发。
3. 测试 OOM 被转换为可诊断错误并触发受控模型卸载/重试，而非整个 Worker 无限重启。
4. 实现显式能力表，不建立通用插件框架。

---

## 阶段 P2：独立 AI 与媒体模块

### 任务 8：抖音主解析器和 yt-dlp 备用通道

**拟建文件：**

- `backend/app/imports/douyin/models.py`
- `backend/app/imports/douyin/url_policy.py`
- `backend/app/imports/douyin/primary.py`
- `backend/app/imports/douyin/ytdlp_fallback.py`
- `backend/app/imports/douyin/service.py`
- `backend/app/imports/routes.py`
- `backend/tests/imports/test_url_policy.py`
- `backend/tests/imports/test_channel_fallback.py`
- `backend/tests/imports/fixtures/`
- `docs/operations/douyin-parser.md`

**测试先行：**

1. 分享文本、短链、长链、重定向和无效输入表格测试。
2. SSRF 测试覆盖 localhost、RFC1918、IPv6 本地、云元数据、DNS 重绑定和重定向到内网。
3. 固定 HTML/响应 fixture 测试主解析器，不让单元测试依赖在线抖音。
4. 模拟主通道失败，确认自动切 yt-dlp；两路失败返回上传回退和具体错误码。
5. 建立受控在线 canary 测试和成功率统计，但不让 CI 因平台偶发失败而不稳定。

**验证：**

```powershell
python -m pytest backend/tests/imports -q
```

### 任务 9：Whisper 转写和分句

**拟建文件：**

- `gpu_worker/worker/capabilities/asr/whisper_adapter.py`
- `gpu_worker/worker/capabilities/asr/segmenter.py`
- `gpu_worker/tests/asr/test_whisper_contract.py`
- `gpu_worker/tests/asr/test_segmenter.py`
- `backend/app/projects/transcription_service.py`

**测试先行：**

1. 输出 schema 测试：文本、字词时间、语言、置信信息和媒体时长。
2. 分句测试：标点、长句上限、无标点、静音和时间单调性。
3. 无语音/解码失败返回可编辑的明确错误，而非空成功。
4. 建立清晰普通话金标 CER 报告和复杂场景分类报告。

### 任务 10：Qwen3-4B 文案改写与情绪标签

**拟建文件：**

- `gpu_worker/worker/capabilities/copy/qwen_adapter.py`
- `gpu_worker/worker/capabilities/copy/schemas.py`
- `gpu_worker/tests/copy/test_rewrite_contract.py`
- `gpu_worker/tests/copy/test_emotion_contract.py`
- `backend/app/projects/copy_service.py`

**测试先行：**

1. 测试 non-thinking 模式和结构化 JSON 输出。
2. 测试整篇/单句改写保持句子 ID 和版本历史。
3. 测试情绪只能来自受控枚举，用户 override 始终优先。
4. 测试非法/超长输出被拒绝并可重试，不直接写入项目。

### 任务 11：声音样本质检和 CosyVoice 按句生成

**拟建文件：**

- `gpu_worker/worker/capabilities/voice/quality.py`
- `gpu_worker/worker/capabilities/voice/cosyvoice_adapter.py`
- `gpu_worker/tests/voice/test_quality.py`
- `gpu_worker/tests/voice/test_synthesis_contract.py`
- `backend/app/assets/voice_service.py`
- `backend/app/projects/speech_service.py`

**测试先行：**

1. 10–30 秒边界、静音、削波、噪声、多人声和错误格式质检。
2. 相同句子/声音/情绪/模型版本产生相同缓存键。
3. 只修改一条句子时只创建该句新语音任务。
4. 输出必须为规范采样率/声道，时长有效且无 NaN/削波异常。
5. 建立相似度和情绪盲测报告，不用单一主观样本签收。

### 任务 12：人物视频质检和人物库

**拟建文件：**

- `gpu_worker/worker/capabilities/avatar/quality.py`
- `gpu_worker/worker/capabilities/avatar/prepare.py`
- `gpu_worker/tests/avatar/test_quality.py`
- `gpu_worker/tests/avatar/test_prepare.py`
- `backend/app/assets/avatar_service.py`

**测试先行：**

1. 单人、多人、无人脸、嘴部遮挡、人脸过小、模糊和解码失败样本。
2. 测试移除源音轨、统一帧率、往返循环的边界无重复突跳规则。
3. 质检失败返回可操作建议。
4. 预处理结果按人物资源版本缓存。

---

## 阶段 P3：项目时间轴和终稿渲染

### 任务 13：项目、句子、版本和依赖失效

**拟建文件：**

- `backend/app/projects/models.py`
- `backend/app/projects/schemas.py`
- `backend/app/projects/service.py`
- `backend/app/projects/invalidation.py`
- `backend/app/projects/routes.py`
- `backend/migrations/versions/*_create_projects_sentences_scenes.py`
- `backend/tests/projects/test_sentence_editing.py`
- `backend/tests/projects/test_invalidation.py`
- `backend/tests/projects/test_tenant_isolation.py`

**测试先行：**

1. 创建、编辑、拆分、合并和重排句子的版本测试。
2. 改文案/情绪失效该句语音和口型；只改字幕/素材仅失效视觉终稿；换人物失效口型层。
3. 句子总时长不超过 10 分钟。
4. 两用户无法引用对方声音、人物或素材 ID。

### 任务 14：句子时间轴计算与音频拼接

**拟建文件：**

- `gpu_worker/worker/media/timeline.py`
- `gpu_worker/worker/media/audio_concat.py`
- `gpu_worker/tests/media/test_timeline.py`
- `gpu_worker/tests/media/test_audio_concat.py`

**测试先行：**

1. 使用真实语音片段时长累计 start/end，保证单调、无空洞。
2. 测试采样率统一、淡入淡出边界和最终音轨时长。
3. 1000 次随机句长属性测试验证时间轴不漂移。
4. 句子边界输出为渲染器唯一时间来源。

### 任务 15：字幕模板和自定义字幕渲染

**拟建文件：**

- `backend/app/renders/caption_schemas.py`
- `backend/app/renders/caption_presets.py`
- `gpu_worker/worker/media/captions.py`
- `gpu_worker/tests/media/test_captions.py`
- `backend/tests/renders/test_caption_styles.py`

**测试先行：**

1. 样式 schema 范围、字体白名单和归一化坐标测试。
2. 整句切换事件必须与 Sentence start/end 完全一致。
3. 对字体、描边、背景、位置和入场动画建立截图金标。
4. 缺失字体必须使用确定的回退字体并记录警告。

### 任务 16：画中画、全屏素材和场景渲染

**拟建文件：**

- `backend/app/projects/scene_schemas.py`
- `gpu_worker/worker/media/scenes.py`
- `gpu_worker/tests/media/test_scenes.py`
- `backend/tests/projects/test_storyboard.py`

**测试先行：**

1. 每句最多一个 Scene；模式仅允许 none/pip/fullscreen。
2. PIP 坐标/缩放必须在画布范围，可重复转换到 1080×1920。
3. 素材短于句长时循环/定格，长于句长时裁剪；输出时长恰好匹配句子。
4. 全屏素材覆盖人物但字幕层级保持设计规则。

### 任务 17：封面和最终 FFmpeg 渲染

**拟建文件：**

- `backend/app/renders/cover_schemas.py`
- `gpu_worker/worker/media/cover.py`
- `gpu_worker/worker/media/final_render.py`
- `gpu_worker/tests/media/test_cover.py`
- `gpu_worker/tests/media/test_final_render.py`
- `backend/app/renders/routes.py`

**测试先行：**

1. 抽帧和上传图两种封面来源测试。
2. 终稿输出严格为 1080×1920、25fps、H.264 + AAC，最长 10 分钟。
3. ffprobe 验证帧率、像素、音视频时长、编码和可播放性。
4. FFmpeg 使用参数数组；测试恶意标题/文件名不能注入命令。
5. 1/3/5/10 分钟端到端金标，检查黑帧、静音、丢帧、句子边界和峰值资源。

### 任务 18：七天成品清理和长期资源保护

**拟建文件：**

- `backend/app/renders/retention.py`
- `backend/app/renders/cleanup_task.py`
- `backend/tests/renders/test_retention.py`
- `backend/tests/renders/test_cleanup.py`

**测试先行：**

1. 成品成功后 `expires_at = completed_at + 7 days`。
2. 到期后先拒绝新下载签名，再幂等删除 OSS 对象并标记 EXPIRED。
3. 模拟删除失败可重试，任务记录不丢。
4. 声音、人物、素材和项目配置在任何成品清理路径中均不可被删除。

**P3 闸门：** 后端 API 与 GPU Worker 在无移动端的情况下可以用合同测试完成完整生成；10 分钟终稿通过 ffprobe 和金标检查；失败恢复、幂等、隔离和清理全部通过。

---

## 阶段 P4：三端移动 App

### 任务 19：Flutter 工程、API Client 和认证

**拟建文件：**

- `mobile/pubspec.yaml`
- `mobile/lib/main.dart`
- `mobile/lib/app.dart`
- `mobile/lib/core/api/api_client.dart`
- `mobile/lib/core/auth/session_store.dart`
- `mobile/lib/features/auth/`
- `mobile/test/auth/`

**测试先行：**

1. API 错误、令牌刷新、退出和离线状态单元测试。
2. 注册、登录和会话恢复 Widget 测试。
3. 敏感令牌只进入平台安全存储，不写日志和普通偏好设置。
4. 首先完成 Android/iOS Flutter 骨架，再接 OpenHarmony Flutter，避免同时调试三套平台工程。

**验证：**

```powershell
flutter analyze
flutter test
```

### 任务 20：资源库和分片上传

**拟建文件：**

- `mobile/lib/features/assets/`
- `mobile/lib/core/upload/multipart_uploader.dart`
- `mobile/test/assets/`
- `mobile/test/upload/`

**测试先行：**

1. 声音录音/上传、人物视频和素材选择的状态测试。
2. 分片失败重试、暂停恢复、App 重启恢复和完成校验测试。
3. 资源质检错误展示必须给出下一步操作。

### 任务 21：项目文案、改写和句子编辑器

**拟建文件：**

- `mobile/lib/features/projects/`
- `mobile/lib/features/copy_editor/`
- `mobile/lib/features/sentence_editor/`
- `mobile/test/projects/`

**测试先行：**

1. 抖音链接、上传视频和空白文案三种入口。
2. 原文/改写版本、撤销、拆分、合并和按句情绪覆盖。
3. 单句修改只显示受影响任务，防止用户误以为整片都重做。

### 任务 22：字幕、画面槽和画中画编辑器

**拟建文件：**

- `mobile/lib/features/subtitles/`
- `mobile/lib/features/storyboard/`
- `mobile/lib/features/preview/normalized_canvas.dart`
- `mobile/test/subtitles/`
- `mobile/test/storyboard/`

**测试先行：**

1. 多模板和自定义字幕控件的序列化/反序列化测试。
2. 每句 none/pip/fullscreen 切换和素材绑定测试。
3. 拖动/缩放坐标归一化、边界夹紧和不同屏幕尺寸一致性测试。
4. 参考界面验收：按“画面 1、画面 2……”显示句子、预计时长和插入素材入口。

### 任务 23：封面、任务进度、下载和分享

**拟建文件：**

- `mobile/lib/features/cover/`
- `mobile/lib/features/jobs/`
- `mobile/lib/features/downloads/`
- `mobile/test/cover/`
- `mobile/integration_test/render_download_flow_test.dart`

**测试先行：**

1. 抽帧/上传图、标题样式和位置编辑测试。
2. App 前后台切换、断网重连、任务取消和失败重试测试。
3. 下载断点续传、过期成品提示和系统分享测试。

### 任务 24：HarmonyOS NEXT 平台插件

**拟建文件：**

- `mobile/ohos/`
- `mobile/packages/kouboo_platform_interface/`
- `mobile/packages/kouboo_harmony/`
- `mobile/test/platform/`
- `docs/build/harmonyos-next.md`

**测试先行：**

1. 为文件选择、录音、相册、权限、下载、分享和安全存储定义最小平台接口合同。
2. 用 Dart fake 实现合同测试，再写 ArkTS 实现。
3. DevEco Studio 真机测试每项插件能力。
4. 不为 HarmonyOS 建立第二套业务 UI；只实现平台差异。

### 任务 25：三端签名构建和真机冒烟

**拟建文件：**

- `docs/build/android.md`
- `docs/build/ios.md`
- `docs/build/harmonyos-next.md`
- `mobile/integration_test/smoke_test.dart`
- `scripts/verify_artifacts.ps1`

**步骤：**

1. Android：生成签名 APK，在 Android 与一台 APK 兼容旧鸿蒙真机执行主流程。
2. iOS：在批准的 macOS/Xcode 环境生成签名 IPA，并在授权 iPhone 安装。
3. HarmonyOS NEXT：在 DevEco Studio 生成签名 HAP 并真机安装。
4. 验证脚本记录包名、版本、哈希、签名、大小和构建来源。
5. 真机冒烟覆盖登录、导入/上传、编辑、后台恢复、渲染进度、下载和分享。

**P4 闸门：** 三种包均可安装，目标真机主流程通过；没有在源码或构建日志泄露签名凭据。

---

## 阶段 P5：部署、加固和内测签收

### 任务 26：开发/预发布部署描述

**拟建文件：**

- `infra/compose/docker-compose.ecs.yml`
- `infra/compose/docker-compose.gpu.yml`
- `infra/ecs/Caddyfile`
- `infra/ecs/env.example`
- `infra/gpu/env.example`
- `docs/operations/deploy.md`
- `docs/operations/backup-restore.md`

**测试先行：**

1. Compose 配置校验和容器健康检查。
2. 备份/恢复演练测试：在隔离环境恢复数据库并核对记录数量和校验和。
3. GPU Worker 凭证撤销、轮换和最小权限测试。
4. 生产部署前单独向用户申请批准，并明确目标主机和变更清单。

### 任务 27：安全与故障注入验收

**拟建文件：**

- `backend/tests/security/`
- `tests/fault_injection/`
- `docs/reports/security-acceptance.md`
- `docs/reports/reliability-acceptance.md`

**测试内容：**

1. 两用户资源 ID 猜测、关联、下载和删除越权。
2. SSRF、重定向、DNS 变化、恶意 MIME 和媒体解析器异常。
3. Worker 运行中关闭、网络中断、OSS 暂时失败、重复提交和取消。
4. 到期清理失败重试及长期资源保护。
5. 日志脱敏和 request_id 追踪。

### 任务 28：性能、导入成功率和最终验收报告

**拟建文件：**

- `tests/performance/`
- `tests/douyin_canary/`
- `docs/reports/performance-5090.md`
- `docs/reports/douyin-import-rate.md`
- `docs/reports/mvp-acceptance.md`

**步骤：**

1. 固定公开可访问链接样本库和分类，记录主/备用通道、失败原因和总成功率。
2. 运行 1/3/5/10 分钟冷/热基准，记录各阶段时间和峰值资源。
3. 运行 ASR CER、句子边界、口型盲测和声音相似度/情绪盲测。
4. 汇总三端真机、隔离、安全、清理和恢复证据。
5. 任何阻断条件存在时不得声明 MVP 完成。

**最终验证命令（按实际环境补齐参数）：**

```powershell
python -m pytest backend/tests gpu_worker/tests -q
flutter analyze
flutter test
docker compose -f infra/compose/docker-compose.ecs.yml config
docker compose -f infra/compose/docker-compose.gpu.yml config
git status --short
git diff --check
```

## 提交与审查策略

- 每个任务形成一个小而完整的候选提交，提交信息描述用户可见或基础设施结果。
- 代码作者不能是唯一审查者；每个阶段使用只读审查 Agent 检查 diff、测试和边界。
- 阶段末报告：候选提交哈希、变更文件、测试命令与结果、未解决风险、下一阶段依赖。
- 只有获得用户明确批准后，才允许合并候选提交；不自动推送或发布。

## 依赖图与并行边界

```text
任务 0
  └─> 任务 1 ─> 任务 2                         [P0 串行]
       └─> 任务 3 ─> 4 ─> 5 ─> 6 ─> 7          [ECS/Worker 核心]
                    ├─> 8                       [抖音导入]
                    └─> 9 ─> 10 ─> 11 ─> 12    [模型能力可分工，但共享 GPU 基线]
                         └─> 13 ─> 14
                                  ├─> 15
                                  ├─> 16
                                  └─> 17 ─> 18  [渲染收敛]
       P3 API 契约稳定 ─> 19 ─> 20 ─> 21 ─> 22 ─> 23
                                      └─────────> 24 ─> 25
       P3 + P4 ─> 26 ─> 27 ─> 28
```

允许并行的工作必须没有共享文件：例如任务 8 的 `backend/app/imports` 与任务 9–12 的不同 GPU capability 目录可以在独立 worktree 中并行；数据库模型、任务协议、OpenAPI 契约、Flutter 路由和公共媒体工具属于冲突边界，由主架构 Agent 串行控制。
