# Kouboo Storyboard NVENC 加速设计

日期：2026-08-14

状态：方案 A 已确认，等待书面规格批准

基线候选：`5db48a637fbde566b3f75b9cba0870e556b72d6d`

生产回滚点：`01c67a9ef2fdb6400c9b2debb0d31a8d53dc7864`

## 1. 问题与证据

同一 RTX 5090 上，现有 Storyboard 使用 CPU `libx264 -preset veryfast` 对 1080×1920 的数字人、全屏素材和音频执行缩放、拼接与编码。

- 25.04 秒输入在 201 秒后超时。
- 缩短为 7.64 秒后仍在固定 120 秒上限超时。
- 两次都已完成 TTS、Whisper 内容校验和 LstmSync，并在进度 70 的 Storyboard 阶段失败。
- `5db48a6` 只优化 Storyboard 之后的最终封装，未改变该编码器，因此不能解决当前阻塞。

结论：输入长度不是根因；必须替换 Storyboard 的 CPU H.264 编码路径。

## 2. 范围

只修改：

- `gpu_worker/worker/media/scenes.py`
- `gpu_worker/tests/media/test_storyboard.py`

不修改抖音解析、Qwen3-4B、CosyVoice、Whisper、LstmSync、字幕切分、时间轴、全屏素材顺序、后端、Flutter、数据库或正式 ECS。

不新增 Python 依赖、环境变量、配置层或编码器抽象。

## 3. 编码设计

Storyboard 的 FFmpeg 输出编码参数固定改为：

```text
-c:v h264_nvenc
-preset p4
-tune hq
-rc vbr
-cq 23
-b:v 0
-r 25
-pix_fmt yuv420p
-c:a aac
```

现有 filter graph、输入顺序、`trim`、`atrim`、`concat`、`-shortest`、取消检查和时长超时继续保留。

不提供 `libx264` 自动回退。RTX 上 `h264_nvenc` 不可用或初始化失败时，FFmpeg 会在开始编码时立即返回非零状态，Worker 保留 stderr 尾部并将任务明确标记失败。这样不会再次把任务挂到 120 秒，也不会把性能退化伪装成成功。

## 4. 媒体契约

候选输出必须继续满足：

- 1080×1920；
- 25fps；
- H.264、`yuv420p`；
- AAC 音频；
- 完整解码无错误；
- 总时长与 Storyboard 时间轴误差不超过现有阈值；
- 数字人口播 → 带原声全屏视频 → 数字人口播；
- 插入区间无字幕，口播区字幕规则不变。

现有最终 `ffprobe`、完整解码、原子发布和 OSS 上传门禁全部保留。NVENC 输出不满足契约时，候选不得通过验收。

## 5. 测试与验收

### 5.1 TDD

先修改 Storyboard 命令测试并确认它因仍使用 `libx264` 而失败，再进行最小实现。测试断言：

- 使用 `h264_nvenc`；
- 参数为 `p4/hq/vbr/cq=23/b:v=0`；
- 固定 25fps 与 `yuv420p`；
- 命令中不含 `libx264`；
- 现有中断、超时、音视频拼接和时间轴断言继续通过。

随后运行 GPU Worker 目标测试矩阵和 `git diff --check`。

### 5.2 RTX 预检

部署候选前，在 RTX 上使用 FFmpeg `lavfi color` 生成一秒 1080×1920、25fps 的 H.264 临时输出，验证 `h264_nvenc`、驱动和像素格式真实可用，并用 `ffprobe` 检查。预检失败则不停止正式 Worker。

### 5.3 真实 A/B

复用已固化的 26 字中文输入、Avatar 68、Voice 70、全屏视频 105 及相同对象 ETag。由于旧版两次都在 Storyboard 超时，旧版数据作为明确的失败基线；新候选至少连续成功两次，并记录 70→95 与 E2E。

候选必须同时满足：

- Storyboard 不再触发 120 秒超时；
- 两次任务均为 `COMPLETED`；
- 上述媒体契约全部通过；
- 不出现模型参数变化或内容完整性回归。

## 6. 部署与回滚边界

新候选先生成独立 commit 和 release archive，完成本地测试及非作者复核后再请求 RTX 候选部署批准。本书面规格不授权部署或生产切换。

RTX 验收时仍使用 acceptance 隧道和隔离数据库。任一进程、健康、注册、领取、NVENC、生成或媒体门禁失败，只使用 `TERM` 停止候选，并以原 env、原 Python、原 runtime 恢复 `01c67a9`；禁止 `KILL`，禁止修改正式 ECS。
