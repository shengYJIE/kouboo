# Kouboo Storyboard 固定帧率加速设计

日期：2026-08-14

状态：书面规格已批准

基线候选：`5db48a637fbde566b3f75b9cba0870e556b72d6d`

生产回滚点：`01c67a9ef2fdb6400c9b2debb0d31a8d53dc7864`

本规格取代 `2026-08-14-storyboard-nvenc-acceleration-design.md`。旧规格及实现提交 `891648a` 仅保留为审计记录，不得部署。

## 1. 问题与根因

固定验收任务 70 的数字人口播视频为 25fps，全屏视频素材 105 为 30fps。现有 Storyboard 将两种帧率的片段交给 FFmpeg `concat` 后，没有约束输出帧率，导致编码阶段产生异常重复帧，并在 120 秒硬超时处失败。

现场证据：

- 任务 70，预期成片 7.64 秒：`storyboard rendering timed out after 120s`；
- 25fps 合成输入使用 `libx264 ultrafast`：0.774 秒完成；
- 25fps 数字人和真实 30fps 素材保持 `libx264 veryfast`，仅增加 `-r 25`：1.461 秒完成；
- 输出为 1080×1920、H.264、25fps、`yuv420p`、AAC、6.84 秒、171 帧；
- `ffprobe` 检查和完整解码均通过；
- 正式 Worker 在测试期间未停止，健康状态保持 `ready`。

RTX 5090 上的系统 FFmpeg 4.4.2 无法打开 NVENC 编码会话，错误为：

```text
OpenEncodeSessionEx failed: unsupported device (2)
No capable devices found
```

因此根因修复是固定 Storyboard 输出帧率，不是更换编码器或降低编码质量。

## 2. 范围

只修改：

- `gpu_worker/worker/media/scenes.py`
- `gpu_worker/tests/media/test_storyboard.py`

不修改抖音解析、Qwen3-4B、CosyVoice、Whisper、LstmSync、字幕切分、时间轴、全屏素材顺序、后端、Flutter、数据库、OSS 或正式 ECS。

不新增依赖、配置项、环境变量、编码器抽象、CPU/GPU fallback 或运行时安装步骤。

## 3. 编码命令

`render_storyboard()` 保留当前单一 FFmpeg filter graph、输入顺序、映射和音频编码，只把视频输出参数固定为：

```text
-c:v libx264
-preset veryfast
-r 25
-pix_fmt yuv420p
-c:a aac
```

必须移除未部署候选中的所有 NVENC 参数：

```text
h264_nvenc
-tune hq
-rc vbr
-cq 23
-b:v 0
```

`-r 25` 位于输出编码参数中，对 concat 后的最终视频统一限帧。输入素材保持原始帧率，不预转码，也不为每个区间增加独立 `fps` 滤镜。

## 4. 保留契约

修改后必须继续满足：

- 输出为 1080×1920、25fps、H.264、`yuv420p`；
- 音频为 AAC；
- 数字人口播、带原声全屏视频、数字人口播的顺序不变；
- 全屏素材区间无字幕，素材结束后恢复数字人口播；
- `trim`、`atrim`、`concat`、`-shortest` 语义不变；
- 现有取消检查、动态超时、时长校验、`ffprobe`、完整解码、原子发布和 OSS 上传逻辑不变；
- 任务失败时保留现有 stderr 尾部和明确终态，不允许伪成功。

## 5. 测试与验收

### 5.1 TDD

先把 Storyboard 命令测试改为批准后的合同，并确认它因当前命令仍使用 NVENC 而失败。测试必须断言：

- 编码器为 `libx264`；
- preset 为 `veryfast`；
- 输出帧率为 25；
- 像素格式为 `yuv420p`；
- 命令不包含 `h264_nvenc`、`-tune`、`-rc`、`-cq` 或 `-b:v`；
- AAC、`-shortest`、取消检查和动态超时契约继续通过。

随后只修改编码参数使测试通过，并运行 Storyboard、最终渲染、字幕、生成合同、P3 管线和 TTS 内容完整性测试。

### 5.2 RTX 预检

部署候选前，在不停止正式 Worker 的情况下复用固定短输入：

- 25fps 数字人 → 4.84 秒真实 30fps 带 AAC 原声视频 → 25fps 数字人；
- 输出 1080×1920、25fps；
- 使用 `libx264 veryfast -r 25`；
- 120 秒 TERM 超时，不使用 KILL。

预检必须在 120 秒内退出 0，并通过 `ffprobe`、帧数检查和完整解码。

### 5.3 隔离候选

候选部署仍使用 acceptance 隧道、隔离数据库和独立 runtime。固定任务 70 或同对象哈希的新任务必须连续成功两次，并记录：

- 70→75 各阶段耗时；
- 最终任务状态为 `COMPLETED`；
- OSS 成品存在且可完整下载；
- 视频、音频、时长、帧率和完整解码契约通过；
- 全屏素材实际出现在成片中且保留原声。

## 6. 部署与回滚边界

书面规格批准只授权编写实施计划，不授权 RTX 或 ECS 部署。

实现完成后必须先提交独立候选、运行完整本地测试并报告候选提交。取得新的候选部署批准后，才能停止正式 Worker 并启动隔离候选。

任一进程、健康、注册、领取、生成、OSS 或媒体闸门失败时：

- 只使用 TERM 停止候选；
- 使用原 env、Python 和 runtime 恢复 `01c67a9ef2fdb6400c9b2debb0d31a8d53dc7864`；
- 禁止 KILL、`pkill`、`killall`；
- 禁止修改正式 ECS。
