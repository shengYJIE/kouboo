# LstmSync P0 可复现基线

日期：2026-08-01

状态：本机合同测试完成；RTX 5090、CUDA、FFmpeg、ONNX 推理与媒体质量实测待实机执行。

## 本机探针

执行：`python -m gpu_worker.worker.probes.runtime_probe --json`

| 能力 | 本机结果 | 说明 |
|---|---|---|
| Python | 不满足 | 3.12.10；项目合同要求 3.11 |
| 平台 | 可探测 | Windows 11 AMD64 |
| FFmpeg / ffprobe | 不可用 | PATH 中均未找到 |
| PyTorch | 可导入 | 2.12.0+cpu |
| CUDA / GPU | 不可用 | CPU 构建，无 CUDA GPU；未声称 RTX 5090 通过 |
| ONNX Runtime | 不满足 | 1.26.0，仅 Azure/CPU Provider，无 CUDAExecutionProvider |
| LstmSync ONNX 权重 | 不可用 | `moxing/256.m.onnx` 不在当前 worktree；未从主工作区复制 |

默认诊断模式在缺失能力时返回 0，便于采集；`--strict` 对以上缺项返回 1。JSON 中每项均包含 `available`，缺失项包含 `reason`。权重存在时以 1 MiB 分块计算 SHA-256，不整文件读入内存。

## 已验证的软件合同

- LstmSync 边界要求输入路径存在、视频 25fps、音频 16kHz 单声道、输出父目录可写；算法模块在实际调用时才延迟导入。
- 最长 600,000ms，默认按 60,000ms 上限分段；上限内优先使用最后一个句子边界，片段有序、无空洞、无重叠。
- 10 分钟、25fps 的合同帧数为 15,000；生产 API 返回生成器，不创建完整视频帧列表。
- ffprobe、视频规格化和 concat 只构造参数数组，不使用 shell 字符串；本机未执行真实媒体命令。

## RTX 5090 待执行矩阵

以下每一格均须在目标 RTX 5090、稳定驱动/CUDA/PyTorch/ONNX Runtime CUDA Provider、FFmpeg/ffprobe 和授权权重齐备后分别记录冷启动与热启动。当前全部为 **PENDING / 未执行**。

| 目标时长 | 启动 | 墙钟时间 | 峰值显存 | 峰值 RAM | 峰值临时磁盘 | 输入/输出帧数 | 音频/视频时长 | 质量观察 |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1 分钟 | 冷 / 热 | PENDING | PENDING | PENDING | PENDING | PENDING | PENDING | 黑帧、丢帧、口型 |
| 3 分钟 | 冷 / 热 | PENDING | PENDING | PENDING | PENDING | PENDING | PENDING | 同上 |
| 5 分钟 | 冷 / 热 | PENDING | PENDING | PENDING | PENDING | PENDING | PENDING | 同上 |
| 10 分钟 | 冷 / 热 | PENDING | PENDING | PENDING | PENDING | PENDING | PENDING | 同上 |

实机还须记录 GPU 名称/显存、驱动、CUDA、PyTorch、ONNX Runtime Provider、FFmpeg 编解码器、权重 SHA-256、输入素材哈希、输出媒体探针 JSON。短金标需比较原实现与适配器输出的帧数、分辨率、音轨、音画时长和可见质量。

## P0 阻断条件

任一条件成立即不得声称 P0 实机门禁通过：

- strict 探针非零，或目标 GPU 不是 RTX 5090；
- CUDA、`CUDAExecutionProvider`、FFmpeg/ffprobe、授权 ONNX 权重或其哈希缺失；
- 任一 1/3/5/10 分钟冷/热矩阵未执行，10 分钟出现 OOM；
- 分段后出现空洞、重叠、黑帧、丢帧、帧数不符或明显口型质量回退；
- 输出不是 25fps，或音画时长差未被测量并接受；
- 峰值显存、RAM、临时磁盘或输入/输出帧数缺少证据。
