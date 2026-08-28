# 开发与 P0 运行环境

## 固定目标

- 服务端 Python：3.11.x
- GPU：RTX 5090 32 GB
- 视频基线：FFmpeg/ffprobe 可执行文件必须成对可用
- LstmSync 输入：25fps 视频、16kHz 单声道音频
- 模型根目录通过 `MODEL_ROOT` 配置，不硬编码到业务代码

## 当前本机检查（2026-08-01）

- Windows 11
- Python 3.12.10（与目标 3.11 不一致）
- Git 2.53.0
- FFmpeg/ffprobe 未安装
- 无本地 RTX 5090 实测环境

因此本机只能完成不依赖真实 GPU/FFmpeg 的合同测试。P0 的 CUDA、ONNX Provider、媒体金标和 1/3/5/10 分钟性能数据必须在实际 5090 节点执行后填写，不能用本机结果替代。

## 禁止提交

- `.env` 和任何真实凭据；
- ONNX、PyTorch、safetensors 等权重；
- 用户上传及生成的音视频；
- 商业许可原件和签名文件。
