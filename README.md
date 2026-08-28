# Kouboo 智能口播数字人

Kouboo 是一个面向短视频创作者和团队的多用户智能口播数字人 Agent。它把“内容导入 → 文案理解与改写 → 音色与数字人配置 → 口型同步 → 字幕/素材编排 → 成片交付”串成一条可复用的生产流水线，用户可以直接在移动端完成从灵感到成片的操作。

## 项目价值

- **降低制作门槛**：输入抖音链接或上传本地媒体即可开始，不要求用户掌握剪辑、配音和时间轴软件。
- **提高内容复用效率**：Whisper 转写、中文分句和 Qwen 文案改写将公开视频快速转换为可编辑口播脚本。
- **保持品牌一致性**：音色克隆、数字人素材库、标题样式、字幕模板和全屏素材都可以在项目中复用。
- **适合规模化生产**：FastAPI、Redis 队列、租约/心跳协议和 GPU Worker 将 API 请求与重模型任务解耦，支持多用户排队和水平扩展。
- **交付闭环完整**：生成结果、预览图和封面写入私有 OSS，移动端支持历史项目、在线播放和保存到设备。

## 核心功能

### 内容与文案

- 抖音链接导入，支持主解析器与 `yt-dlp` 备用通道。
- 本地视频/音频上传作为兜底输入。
- Whisper 中文语音识别、断句和时间轴计算。
- Qwen3-4B 文案生成、整段改写和情绪标签。
- AI 文案定制入口：输入主题/风格后生成可继续编辑的口播文案。

### 声音与数字人

- 声音样本质检、音色提取和 CosyVoice 按句合成。
- 声音资源试听、录音采集和克隆音色管理。
- 人物视频质检、人物库和数字人第一帧封面预览。
- LstmSync 唇形同步，生成与语音时长一致的口播画面。

### 画面、字幕与封面

- 以句子/停顿为单位编排画面，支持数字人片段与全屏素材交替。
- 全屏图片或视频素材可来自相册，视频素材可保留原声。
- 普通简约、淡入、弹跳、上移、放大等字幕入场/退场动画。
- 多种中文字体、字幕颜色和字号；字幕按短语切分，单条不超过两行并避免越界。
- 封面标题独立编辑，可调整字体、字号、颜色和位置；标题只出现在封面/项目预览图。
- FFmpeg + ASS 完成字幕、标题、全屏素材和最终合成。
- 统一 25fps 输出、目标帧数、完整解码和音视频同步校验。

### 项目与资源

- 项目按最新生成时间倒序展示，并提供封面和预览图。
- 音频、数字人、图片/视频素材分类编号、预览和复用。
- 抖音导入的源视频仅作为临时处理对象，任务完成后按清理策略删除，不长期占用资源库。
- 成品私有存储在阿里云 OSS，移动端通过安全 URL 播放或保存到设备。

## 技术架构

```text
Flutter Android / iOS / HarmonyOS NEXT
                │ HTTPS
                ▼
        Caddy（TLS、CORS、反向代理）
                │
                ▼
        FastAPI 后端（ECS）
          ├── PostgreSQL：用户、项目、资源、任务状态
          ├── Redis：队列、租约、心跳和缓存
          └── 阿里云 OSS：私有媒体与成品
                │ 内网 HTTP
                ▼
        GPU Worker（RTX 服务器）
          ├── Whisper：ASR 与分句
          ├── Qwen3-4B：文案生成/改写
          ├── CosyVoice + HuBERT：音色与 TTS
          ├── LstmSync：唇形同步
          └── FFmpeg/ASS：字幕、素材和成片渲染
```

## 使用模型与媒体组件

| 组件 | 用途 |
| --- | --- |
| Qwen3-4B | 中文文案生成、改写和情绪标签 |
| Whisper large-v3-turbo | 语音识别、中文分句与时间轴 |
| Fun-CosyVoice3-0.5B | 音色克隆与按句语音合成 |
| HuBERT | 音频特征提取 |
| LstmSync `256.m.onnx` | 数字人口型同步 |
| FFmpeg 4.4.2 | 转码、拼接、字幕和最终渲染 |
| ASS | 字幕样式、字体和动画描述 |

模型适配器和加载逻辑保留在源码中，模型参数文件不随仓库分发，详见 [`docs/MODEL-WEIGHTS-NOT-INCLUDED.md`](docs/MODEL-WEIGHTS-NOT-INCLUDED.md)。

## 代码结构

```text
backend/          FastAPI API、SQLAlchemy 模型、Alembic 迁移、任务状态机
gpu_worker/       GPU Worker、模型能力适配器、渲染流水线和 Worker 测试
mobile/            Flutter 三端客户端、API Client、编辑器和原生平台配置
infra/             ECS/GPU Docker Compose、Caddy 和部署模板
scripts/           备份、环境检查和验收辅助脚本
tests/             后端、安全、可靠性和集成测试
docs/              设计规格、实施计划、部署/备份指南和验收报告
model_licenses/   模型许可证与合规记录（不包含权重）
moxing/            模型适配所需的轻量辅助代码
```

## 工程质量与安全

- Pydantic 2、SQLAlchemy 2 和 Alembic，提供类型约束与可追踪迁移。
- JWT 访问令牌/刷新令牌轮换，密码使用 Argon2id 哈希。
- 所有资源和任务查询强制用户隔离；Worker 使用 token、租约和心跳避免重复领取。
- 对外部 URL 做 SSRF 防护，阻止 localhost、私网和云元数据地址。
- OSS 使用私有 Bucket 与预签名 URL；日志自动脱敏密码、Token、凭证等敏感字段。
- PostgreSQL/Redis 备份恢复脚本、健康检查和故障注入验收脚本已纳入工程。
- 生产 `.env`、AccessKey、Cookie、数据库数据、签名证书和用户媒体均不进入 Git。

## 本地开发

后端与 GPU Worker 的环境变量模板分别位于 `backend/.env.example` 和 `gpu_worker/.env.example`。快速开始和完整部署步骤见：

- [`QUICKSTART.md`](QUICKSTART.md)：本地快速启动
- [`DEPLOYMENT.md`](DEPLOYMENT.md)：ECS 后端、RTX Worker、Docker/非 Docker 进程部署和验收
- [`docs/operations/deploy.md`](docs/operations/deploy.md)：生产部署操作手册
- [`docs/operations/backup-restore.md`](docs/operations/backup-restore.md)：备份与恢复

典型启动顺序：

```bash
# 后端依赖与迁移
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000

# GPU Worker（另一个终端）
cd gpu_worker
python -m venv .venv
source .venv/bin/activate
pip install -e .
python main.py
```

模型权重必须从合法、已授权的来源恢复，并在部署前核对版本、路径、SHA-256 和许可证。没有权重时可运行 API、队列和前端结构测试，但不能完成真实模型推理。

## 验收关注点

项目的端到端验收围绕以下契约执行：

1. 用户注册/登录后，资源、项目和任务严格隔离。
2. API 创建任务后，Worker 能完成 claim、lease、heartbeat，并进入明确的 completed/failed 终态。
3. 成品和封面写入 OSS，视频满足 1080×1920、25fps、目标帧数、完整解码和 A/V ≤ 120ms。
4. 移动端可从项目列表打开成品、在线播放，并保存到系统相册。

## 公开发布边界

本仓库发布的是可审计、可部署的工程源码，不包含模型权重和任何生产机密。请勿把真实的 `.env`、AccessKey、Token、Cookie、数据库备份、APK 签名文件或用户媒体提交到 GitHub。

## 许可证与商业使用

Kouboo 的业务代码、第三方模型和媒体组件可能具有不同许可证。部署或商业化前，应分别核对本仓库许可证、模型许可证、数字人素材授权、字体授权以及抖音内容的使用权；仓库中的 `model_licenses/` 和 `docs/MODEL-WEIGHTS-NOT-INCLUDED.md` 提供了核对入口。

## 当前发布状态

- 已公开：后端 API、GPU Worker、Flutter 客户端、基础设施模板、测试和运行文档。
- 未公开：模型权重、生产凭证、用户数据、签名证书和构建产物。
- 本仓库适合作为工程审计、二次开发和授权环境部署的源码基线。
