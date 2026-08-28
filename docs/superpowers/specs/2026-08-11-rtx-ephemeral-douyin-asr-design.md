# RTX 临时抖音 ASR 加速设计规格

- 日期：2026-08-11
- 状态：设计已批准，书面规格待批准
- 基线提交：`e0fa4eaf10ea9ca1790cca7f2dce55799dbae667`
- 目标：保持 Qwen3-4B 文案质量，同时把抖音视频的下载、音频提取和 ASR 移到 RTX Worker；识别结束后不保留视频或音频 OSS 对象，并强制清理 RTX 临时文件。

## 1. 背景与实测瓶颈

生产实测表明，慢点不在 Whisper：

| 样本 | 视频大小 | ECS 同步媒体准备 | RTX Whisper ASR | Qwen3-4B 改写 |
|---|---:|---:|---:|---:|
| 任务 20/21 | 21.1 MB | 45.0 秒 | 3.1 秒 | 7.0 秒 |
| 任务 22/23 | 34.6 MB | 77.1 秒 | 7.6 秒 | 18.4 秒 |

现有抖音导入会在 API 返回 `202` 前完成以下串行步骤：ECS 下载整段视频、FFmpeg 提取 PCM WAV、上传视频到 OSS、上传 WAV 到 OSS。RTX 随后再从 OSS 下载 WAV。该链路重复传输媒体文件，而且将慢网络操作放在请求事务中。

Qwen3-4B 已在 Worker 启动时预加载，改写耗时主要来自输出文本长度，不是重复加载模型。本设计不更换、不量化、不降级 Qwen3-4B。

## 2. 已确认的产品选择

抖音链接仅用于提取口播文案：

- 新的快速导入模式不把抖音视频上传 OSS。
- 新的快速导入模式不把提取音频上传 OSS。
- RTX 上的临时视频和临时音频在成功、失败、取消和异常路径中都必须删除。
- 抖音导入完成后，项目只保留来源元数据和识别文案；后续成片需要用户另选人物视频、声音和画面素材。
- 以前已经写入 OSS 的历史导入素材不在本次范围内，不自动删除。

## 3. 方案选择

### 3.1 采用：RTX 临时下载、提取和识别

ECS 只负责解析、校验、建项目和派发任务；RTX 直接下载抖音 CDN 视频，在任务临时目录内提取音频并运行 Whisper。识别结果回写项目后，临时目录立即销毁。

### 3.2 不采用：ECS 后台临时处理

它只能缩短 API 等待时间，仍保留 ECS 的慢下载路径，无法显著缩短完整识别时间。

### 3.3 不采用：FFmpeg 直接读取远程 URL 且完全不落视频文件

该方案对远程 MP4 seek、重定向、取消和 SSRF 连接校验更难控制。按固定大小分块下载到隔离临时文件更稳定，也不会把整个视频放入内存。

## 4. 架构与数据流

```mermaid
sequenceDiagram
    participant App as Flutter App
    participant API as ECS FastAPI
    participant DB as PostgreSQL
    participant RTX as RTX Worker
    participant DY as 抖音 CDN

    App->>API: POST /imports/douyin (transcript_only=true)
    API->>API: 解析分享链接、校验公网 URL、读取元数据
    API->>DB: 创建无媒体资产的项目和 ASR 任务
    API-->>App: 202 + project_id + task_id + null 资产 ID
    RTX->>API: 领取 ASR 任务
    RTX->>API: 按租约请求新鲜 CDN 下载地址
    API->>API: 重新解析并执行 SSRF 校验
    API-->>RTX: 临时 CDN URL
    RTX->>DY: 分块下载到任务临时视频
    RTX->>RTX: FFmpeg 提取临时 16 kHz 单声道音频
    RTX->>RTX: Whisper ASR
    RTX->>API: 完成任务并提交转写结果
    API->>DB: 更新项目文案和任务状态
    RTX->>RTX: finally 删除临时视频、音频和子目录
    App->>API: 轮询任务并读取项目
    API-->>App: 返回真实转写文案
```

## 5. 后端契约

### 5.1 移动端请求兼容

`POST /imports/douyin` 增加可选字段：

```json
{
  "share_text": "抖音分享文本或链接",
  "transcript_only": true
}
```

- `transcript_only=true` 使用本设计的新链路。
- 未提供该字段的旧 APK 继续使用原有链路，避免生产端升级时让旧客户端因空资产 ID 崩溃。
- 新 APK 始终发送 `transcript_only=true`。

快速模式响应保持 `202`，但两个媒体资产字段允许为空：

```json
{
  "project_id": 33,
  "video_asset_id": null,
  "source_audio_asset_id": null,
  "transcription_task_id": 24
}
```

项目配置保存抖音平台、视频 ID、标题、描述、作者和规范化分享 URL，不保存 CDN 临时签名 URL，也不写入 `source_video_asset_id` 或 `source_audio_asset_id`。

### 5.2 任务契约

继续复用 `asr` capability，避免新增调度能力和模型实例。快速任务的输入仅包含：

```json
{
  "project_id": 33,
  "language": "zh",
  "remote_douyin": {
    "canonical_url": "https://www.douyin.com/video/<id>",
    "video_id": "<id>"
  }
}
```

快速任务不关联 Asset，调度时 `asset_ids` 为空。现有本地上传和旧抖音导入仍使用 `asset_id` ASR，不改变其行为。

### 5.3 租约限定的新鲜下载地址

增加 Worker 专用读取接口：

```text
GET /worker/tasks/{task_id}/remote-source
X-Worker-Token: <worker credential>
X-Lease-Token: <current lease>
```

接口必须同时验证任务状态、Worker ID、租约令牌和 `remote_douyin` 输入。接口在调用时重新运行主解析器，返回经过 SSRF 校验的新鲜 CDN URL。这样 CDN URL 不会长期保存在数据库中，租约重领后也不会依赖旧地址。

## 6. RTX Worker 行为

### 6.1 下载安全

Worker 即使收到 ECS 返回的 URL，仍执行第二道校验：

- 只允许 HTTPS。
- 初始地址及每次重定向都拒绝环回、私网、链路本地、云元数据和非全局 IP。
- 最多 5 次重定向。
- 连接超时 10 秒，总下载超时 120 秒。
- 最大视频体积 500 MiB；超过上限立即中止。
- 使用固定大小分块写盘，不能把完整响应读入内存。
- 每个分块检查取消状态；取消后立即停止网络读取。

如果 CDN 第一次返回 403 或 404，Worker 再请求一次 `remote-source` 获取新地址并重试一次。第二次仍失败则任务失败，不无限重试。

### 6.2 临时文件生命周期

远程 ASR 在 `ctx.workspace` 下创建独立 `TemporaryDirectory`，其中只允许出现：

```text
douyin-*/source.mp4
douyin-*/source.wav
```

处理顺序为下载视频、FFmpeg 提取音频、Whisper ASR。任务结果只包含文本、语言、时长、置信度和分段，不包含本地路径。

`TemporaryDirectory.cleanup()` 必须位于 `finally` 语义覆盖范围内。以下路径都必须在任务结算前清除视频、音频和临时子目录：

- ASR 成功。
- 下载、FFmpeg 或 Whisper 抛出异常。
- 用户取消任务。
- Worker 丢失租约。
- CDN 地址刷新后仍失败。

清理失败要记录不含 URL 查询串和凭证的错误日志；任务不能因为日志记录而泄露 CDN 完整签名参数。

### 6.3 OSS 行为

快速模式不调用任何视频或音频上传接口，不创建对应 Asset，也不执行事后 OSS 删除。未上传比上传后删除更快，也避免产生短暂对象和清理竞态。

## 7. Flutter 行为

- `DouyinImportResult.videoAssetId` 和 `sourceAudioAssetId` 改为可空。
- 快速导入结果把两个来源资产 ID 保持为 `null`。
- 文案提取页继续轮询 `transcription_task_id`，完成后读取项目文案。
- 项目配置页不会把抖音视频自动当作人物或画面素材。
- 文案改写仍调用现有 Qwen3-4B 任务接口。
- 改写和 ASR 的任务轮询间隔从 2 秒调整为 1 秒，只减少结果展示等待，不改变模型输出。

## 8. 错误处理与一致性

- ECS 解析失败：不创建项目或任务，返回现有结构化导入错误。
- 项目或任务持久化失败：回滚数据库事务；因为没有 OSS 上传，所以无需对象补偿删除。
- 下载或 ASR 失败：任务进入 `failed`，项目保留空文案以便用户重试或改用本地文件。
- 取消或租约丢失：沿用现有 Worker 协作取消语义，不提交过期结果。
- Worker 完成接口沿用现有 ASR 项目更新逻辑，只有匹配租约的完成请求可以写入文案。
- 快速任务完成后不得在数据库、任务输出或项目配置中保存 RTX 本地路径。

## 9. 测试与硬闸门

### 9.1 后端自动化测试

- `transcript_only=true` 在解析后创建无 Asset 的项目和 ASR 任务。
- 旧请求不带字段时仍返回非空资产 ID。
- 快速响应允许两个资产 ID 为 `null`。
- `remote-source` 拒绝错误 Worker、错误租约、非 processing 任务和非远程 ASR 任务。
- `remote-source` 返回前重新解析并调用 SSRF 校验。

### 9.2 Worker 自动化测试

- 分块下载不会调用整响应读取接口。
- 初始 URL、重定向 URL 和解析 IP 的私网/元数据地址均被拒绝。
- 体积超限、超时、403/404 刷新一次和取消行为可复现。
- 成功、异常、取消和租约丢失四类测试都断言临时视频、音频和子目录不存在。
- 远程 ASR 复用启动时注入的 Whisper 模型，不重复加载。
- Qwen3-4B 模型名、预加载和生成配置保持不变。

### 9.3 Flutter 自动化测试

- 解析 `null` 媒体资产 ID 不抛异常。
- 快速导入发送 `transcript_only=true`。
- 无来源视频时仍能进入整段文案编辑和 Qwen 改写。
- 轮询间隔为 1 秒，失败和超时行为不变。

### 9.4 候选环境端到端验收

同一抖音长链连续运行 3 次，以中位数验收：

- `POST /imports/douyin` 在 2 秒内返回 `202`。
- RTX 能领取任务、下载、提取并完成真实 Whisper ASR。
- App 显示真实文案并可继续使用 Qwen3-4B 改写。
- 新任务不产生视频或音频 OSS 对象。
- 任务终态后 1 秒内，RTX 任务临时目录中不存在下载视频和提取音频。
- 21 MB 基准视频从提交到编辑页的中位耗时不高于 35 秒，并且不高于旧链路中位数的 60%。
- 后端、PostgreSQL、Redis、Caddy 和 RTX Worker 在测试后保持健康。

若 RTX 到抖音 CDN 的实测网络无法满足相对提升目标，停止上线并保留旧链路；不得通过降低 ASR 或 Qwen 模型质量绕过性能闸门。

## 10. 发布顺序与回滚

由于旧 APK 不支持空资产 ID，发布按统一候选执行：

1. 在隔离端口部署支持 `transcript_only` 的后端候选；默认仍为旧模式。
2. 启动支持远程 ASR 和强制清理的 RTX 候选 Worker。
3. 构建发送 `transcript_only=true` 的正式签名 APK。
4. 在隔离候选完成三次端到端性能和清理验收。
5. 单独取得生产部署批准后切换后端和 Worker，再发布 APK。

回滚时旧请求行为仍在，因此可停止 RTX 候选、恢复旧 Worker/后端并安装上一版 APK。回滚不需要数据迁移，也不会删除历史 OSS 素材。

## 11. 非目标

- 不更换、量化或降级 Qwen3-4B。
- 不在本次引入 SSE、WebSocket 或逐 token 流式改写。
- 不清理以前已经上传的抖音 OSS 素材。
- 不改变本地视频、本地音频导入流程。
- 不把抖音视频自动用作数字人、画中画或最终成片素材。
