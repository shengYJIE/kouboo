# Kouboo GPU Worker

GPU Worker 负责执行视频生成任务，集成 LstmSync 模型进行音频驱动的唇形同步。

## 系统要求

- **GPU**: NVIDIA RTX 3090/4090/5090（8GB+ VRAM）
- **CUDA**: 12.1+
- **Python**: 3.11
- **ffmpeg**: 最新版本
- **磁盘**: 100GB+ SSD

## 安装依赖

```bash
# 创建虚拟环境
python3.11 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 安装 PyTorch (CUDA 版本)
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121

# 安装项目依赖
pip install -e .

# 安装 ffmpeg
# Ubuntu
sudo apt install ffmpeg

# macOS
brew install ffmpeg
```

## 模型准备

### 1. LstmSync 模型

需要从授权渠道获取以下文件：

```
models/
├── 256.m.onnx          # LstmSync 权重文件
└── hubert/             # HuBERT 模型目录
    ├── config.json     # 配置文件（hidden_size 必须为 1024）
    ├── preprocessor_config.json
    └── *.safetensors   # 模型权重
```

### 2. 辅助模型

```
checkpoints/
├── repair.npy          # 修复模型
└── auxiliary/
    └── models/
        └── buffalo_l/
            ├── det_10g.onnx      # 人脸检测
            └── 2d106det.onnx     # 关键点检测
```

### 3. 下载辅助模型

```bash
# 创建目录
mkdir -p checkpoints/auxiliary/models/buffalo_l

# 下载 InsightFace 模型（buffalo_l）
# 从 https://github.com/deepinsight/insightface/releases
# 下载 buffalo_l.zip 并解压到 checkpoints/auxiliary/models/
```

## 配置

```bash
# 复制环境变量模板
cp .env.example .env

# 编辑配置
vim .env
```

### 配置说明

```bash
# Worker 标识（多个 Worker 需要不同的 ID）
WORKER_ID=worker-gpu-001

# 后端 API 地址
API_BASE_URL=https://api.kouboo.com

# Worker 认证令牌（必须与后端 GPU_WORKER_TOKEN 一致）
WORKER_TOKEN=<后端的 GPU_WORKER_TOKEN>

# 轮询间隔（秒）
POLL_INTERVAL=5

# 心跳间隔（秒，防止任务被判定为超时）
HEARTBEAT_INTERVAL=60

# 租约时长（秒，任务执行时长限制）
LEASE_DURATION=300

# 模型路径（绝对路径）
LSTMSYNC_WEIGHTS=/opt/kouboo/gpu_worker/models/256.m.onnx
HUBERT_MODEL=/opt/kouboo/gpu_worker/models/hubert
CHECKPOINTS=/opt/kouboo/gpu_worker/checkpoints
WORKSPACE=/opt/kouboo/gpu_worker/workspace

# OSS 配置（与后端配置相同）
S3_ENDPOINT=https://oss-cn-beijing.aliyuncs.com
S3_ACCESS_KEY=<OSS AccessKey>
S3_SECRET_KEY=<OSS SecretKey>
S3_BUCKET=kouboo
```

## 运行

### 测试运行

```bash
# 激活虚拟环境
source venv/bin/activate

# 运行 Worker
python main.py
```

### 生产部署（Systemd）

```bash
# 创建服务文件
sudo cat > /etc/systemd/system/kouboo-worker.service << EOF
[Unit]
Description=Kouboo GPU Worker
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/kouboo/gpu_worker
Environment="PATH=/opt/kouboo/gpu_worker/venv/bin"
ExecStart=/opt/kouboo/gpu_worker/venv/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# 启动服务
sudo systemctl daemon-reload
sudo systemctl start kouboo-worker
sudo systemctl enable kouboo-worker

# 查看日志
sudo journalctl -u kouboo-worker -f
```

## 工作流程

1. **启动**：Worker 启动时预加载 LstmSync 模型
2. **认领任务**：定期轮询后端 API 认领 pending 任务
3. **执行任务**：
   - 下载音频和头像资源
   - 标准化为 25fps 视频 + 16kHz 单声道音频
   - 执行 LstmSync 唇形同步
   - 上传结果视频到 OSS
4. **心跳**：任务执行期间定期发送心跳续租
5. **完成**：上传完成后通知后端，返回视频 URL
6. **失败**：异常时通知后端，记录错误信息

## 任务输入格式

Worker 从后端接收的任务 `input_data` 格式：

```json
{
  "script_id": 123,
  "script_content": "大家好，欢迎来到 Kouboo",
  "voice_id": "voice_001",
  "avatar_asset_id": 456,
  "audio_url": "https://oss.example.com/audio.wav"  // 可选
}
```

## 任务输出格式

Worker 完成任务后返回的 `output_data` 格式：

```json
{
  "video_url": "https://oss.example.com/outputs/task_123/output.mp4",
  "duration_seconds": 30.5,
  "segments": 3,
  "checks": {
    "performed": true,
    "frames_ok": true,
    "duration_ok": true
  }
}
```

## 监控与调试

### 查看 Worker 状态

```bash
# 查看服务状态
sudo systemctl status kouboo-worker

# 查看实时日志
sudo journalctl -u kouboo-worker -f

# 查看最近 100 行日志
sudo journalctl -u kouboo-worker -n 100
```

### 常见日志

```
# 正常运行
Worker worker-gpu-001 starting...
Loading LstmSync model...
LstmSync model loaded successfully

# 认领任务
Claimed task 123
Executing video generation task: {...}

# 心跳
Heartbeat sent for task 123

# 完成
Video uploaded: https://...
Task 123 completed
```

### 故障排查

**问题 1: 401 Unauthorized**
```
解决：检查 WORKER_TOKEN 是否与后端 GPU_WORKER_TOKEN 一致
```

**问题 2: Failed to load LstmSync model**
```
解决：
1. 检查模型文件路径是否正确
2. 确认 256.m.onnx 文件存在
3. 检查 HuBERT config.json 中 hidden_size 是否为 1024
4. 确认 checkpoints/ 目录包含所有必需文件
```

**问题 3: CUDA out of memory**
```
解决：
1. 减小 max_segment_ms（默认 60000ms）
2. 检查是否有其他进程占用 GPU
3. 使用更大显存的 GPU
```

**问题 4: Audio URL not provided**
```
解决：
当前版本需要后端提供 audio_url
TTS 服务将在任务 8 中实现
```

## 性能优化

### GPU 利用率

- **单任务处理**：当前 Worker 串行处理任务
- **批量处理**：可配置多个 Worker 实例并行处理

### 内存管理

- **工作目录清理**：任务完成后自动清理临时文件
- **模型常驻内存**：LstmSync 模型启动时加载，避免重复加载

### 网络优化

- **OSS 上传**：直接上传到 OSS，不经过后端 API
- **预签名 URL**：下载资源时使用预签名 URL，减少后端压力

## 扩容

### 水平扩展

```bash
# 在新的 GPU 服务器上部署
# 修改 WORKER_ID 为唯一值
WORKER_ID=worker-gpu-002

# 启动 Worker
python main.py
```

多个 Worker 会自动负载均衡认领任务。

### 垂直扩展

使用更强大的 GPU（如 RTX 5090）可以处理更长的视频或更高分辨率。

## 测试

```bash
# 运行单元测试
pytest tests/ -v

# 运行性能测试
pytest tests/probes/test_lstmsync_benchmark.py -v

# 运行集成测试
pytest tests/lipsync/test_pipeline.py -v
```

## 许可证

LstmSync 模型受原作者许可证约束，仅供授权用户使用。

## 支持

- **文档**: https://docs.kouboo.com
- **Issues**: https://github.com/your-org/kouboo/issues
- **邮件**: support@kouboo.com
