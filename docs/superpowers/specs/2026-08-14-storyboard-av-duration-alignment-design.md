# Kouboo Storyboard A/V 时长对齐设计

日期：2026-08-14  
状态：用户已批准新候选开发；本阶段仅开发、测试和审查

## 问题与证据

候选 `8f5249a` 已通过进程、健康、模型加载和 Worker 注册，但真实 RTX 四帧短尾用例输出视频 `3.880s / 97 帧`、音频 `4.020s`，A/V 差值 `140ms`，未通过 `≤120ms` 硬闸门。

根因是 LstmSync 可能在某个 speech interval 尾部少最多约四帧。`8f5249a` 只在所有 interval concat 之后执行全局 `tpad`，不能修复 concat 输入内部已经缩短的 speech interval；实测只增加约一帧。

RTX 对照实验已经验证正确滤镜链：每个 speech interval 单独有限补帧，再在 concat 后执行 `fps=25,trim=duration=4.0,setpts=PTS-STARTPTS`，得到视频 `4.000s / 100 帧`、音频 `4.020s`、A/V 差值 `20ms`，且完整解码通过。

## 方案

在 `render_storyboard()` 中做两处最小变更：

1. 每个 speech interval 的数字人视频完成裁剪、缩放和画布归一化后，执行有限 `tpad=stop_mode=clone:stop_duration=<interval duration>`，再用 `trim=duration=<interval duration>` 精确限制该区间；补帧仅复制该 speech interval 的最后一帧，不跨区间、不无限循环。
2. 所有 interval concat 后执行 `fps=25,trim=duration=<Storyboard target duration>,setpts=PTS-STARTPTS`，将输出固定为 25fps 并精确裁到 `expected_duration_ms`；未显式提供时继续取最后一个 interval 的 `end_ms`。

保持以下行为不变：interval 和素材顺序、全屏视频原声、静音素材处理、画面尺寸与 SAR、AAC、`-shortest`、timeout、cancel check，以及最终视频/音频 stream duration 的 120ms 整数微秒校验。

## 验收标准

- 命令级回归断言每个 speech video filter 都包含有限 `tpad` 和同区间 `trim`；全屏素材 filter 不增加 speech 补帧。
- 命令级回归断言 concat 后滤镜严格包含 `fps=25,trim=duration=<目标时长>,setpts=PTS-STARTPTS`，不再使用全局 `tpad`。
- 条件式真实 FFmpeg 短尾回归输出为 25fps、目标时长对应的准确帧数、可完整解码，且 A/V 差值 `≤120ms`。
- Storyboard 聚焦测试、媒体目标矩阵和 GPU Worker 全量测试无失败；本机缺少 FFmpeg/ffprobe 时真实媒体测试只允许明确 skip，不得冒充通过。
- 本阶段仅提交代码、测试和文档：不制作 release archive，不连接或切换 RTX，不修改 ECS，不删除既有 archive 或诊断证据。

## 非目标

不修改 LstmSync 算法、最终 A/V 校验、Whisper/Qwen/CosyVoice、Flutter、数据库、OSS 协议或部署配置；不改变素材顺序、全屏素材画面/原声和字幕层级。
