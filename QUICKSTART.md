# Kouboo 快速开始

## 开发环境搭建

### 方式一：Docker Compose（推荐）

```bash
# 启动所有服务（PostgreSQL + Redis + MinIO + Backend）
docker-compose up -d

# 查看日志
docker-compose logs -f backend

# 访问服务
# - API: http://localhost:8000
# - API 文档: http://localhost:8000/docs
# - MinIO 控制台: http://localhost:9001 (minioadmin/minioadmin123)

# 停止服务
docker-compose down

# 清理数据（重置数据库）
docker-compose down -v
```

### 方式二：本地开发

#### 1. 安装依赖

```bash
# 后端
cd backend
python3.11 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# GPU Worker
cd ../gpu_worker
python3.11 -m venv venv
source venv/bin/activate
pip install -e .
```

#### 2. 配置数据库

```bash
# 安装 PostgreSQL 和 Redis
# macOS
brew install postgresql redis

# Ubuntu
sudo apt install postgresql redis-server

# 启动服务
# macOS
brew services start postgresql
brew services start redis

# Ubuntu
sudo systemctl start postgresql
sudo systemctl start redis

# 创建数据库
createdb kouboo
```

#### 3. 配置环境变量

```bash
# backend/.env
cat > backend/.env << EOF
ENVIRONMENT=development
DEBUG=true
DATABASE_URL=postgresql://localhost:5432/kouboo
REDIS_URL=redis://localhost:6379/0
SECRET_KEY=$(openssl rand -hex 32)
GPU_WORKER_TOKEN=$(openssl rand -hex 32)
S3_ENDPOINT=http://localhost:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin123
S3_BUCKET=kouboo
S3_REGION=us-east-1
EOF
```

#### 4. 运行数据库迁移

```bash
cd backend
alembic upgrade head
```

#### 5. 启动后端

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

#### 6. 启动 GPU Worker（可选）

```bash
cd gpu_worker

# 配置环境变量
cat > .env << EOF
WORKER_ID=worker-dev-001
API_BASE_URL=http://localhost:8000
WORKER_TOKEN=<与后端 GPU_WORKER_TOKEN 相同>

# 能力和资源声明
WORKER_CAPABILITIES=asr,rewrite,tts,avatar,lipsync,render,video_generation
WORKER_MODEL_VERSIONS={"lstmsync":"256.m.onnx"}
AVAILABLE_VRAM_MIB=32768
MAX_CONCURRENCY=1

# 轮询和心跳
POLL_INTERVAL=5
HEARTBEAT_INTERVAL=60
LEASE_DURATION=300

# 模型路径
LSTMSYNC_WEIGHTS=models/256.m.onnx
HUBERT_MODEL=models/hubert
CHECKPOINTS=checkpoints
WORKSPACE=workspace
EOF

# AVAILABLE_VRAM_MIB 说明：
# - 设置为 0 时，Worker 启动时自动探测 CUDA 可用显存
# - 设置为正整数时，使用该值作为硬件标定的显存容量（覆盖运行时探测）

# 运行 Worker
python main.py
```

---

## API 使用示例

### 1. 注册用户

```bash
curl -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "SecurePassword123"
  }'
```

### 2. 登录获取 Token

```bash
TOKEN=$(curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "SecurePassword123"
  }' | jq -r '.access_token')

echo $TOKEN
```

### 3. 创建脚本

```bash
SCRIPT_ID=$(curl -X POST http://localhost:8000/scripts \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "我的第一个视频脚本",
    "content": "大家好，欢迎来到 Kouboo 智能口播数字人平台。",
    "voice_id": "voice_001"
  }' | jq -r '.id')

echo "Script ID: $SCRIPT_ID"
```

### 4. 上传头像资源

```bash
# 第一步：创建资源记录并获取预签名上传 URL
UPLOAD_RESPONSE=$(curl -X POST http://localhost:8000/assets \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "filename": "avatar.jpg",
    "asset_type": "image",
    "mime_type": "image/jpeg",
    "size_bytes": 102400
  }')

ASSET_ID=$(echo $UPLOAD_RESPONSE | jq -r '.asset_id')
UPLOAD_URL=$(echo $UPLOAD_RESPONSE | jq -r '.upload_url')

# 第二步：上传文件到预签名 URL
curl -X PUT "$UPLOAD_URL" \
  -H "Content-Type: image/jpeg" \
  --data-binary @avatar.jpg

echo "Asset ID: $ASSET_ID"
```

### 5. 生成视频

```bash
TASK_ID=$(curl -X POST http://localhost:8000/scripts/$SCRIPT_ID/generate \
  -H "Authorization: Bearer $TOKEN" | jq -r '.id')

echo "Task ID: $TASK_ID"
```

### 6. 查询任务状态

```bash
curl -X GET http://localhost:8000/tasks/$TASK_ID \
  -H "Authorization: Bearer $TOKEN" | jq
```

### 7. 获取所有任务

```bash
curl -X GET http://localhost:8000/tasks \
  -H "Authorization: Bearer $TOKEN" | jq
```

---

## 运行测试

```bash
# 后端测试
cd backend
pytest tests/ -v

# 测试覆盖率
pytest tests/ --cov=app --cov-report=html

# GPU Worker 测试（需要模型文件）
cd gpu_worker
pytest tests/ -v
```

---

## API 文档

启动后端后访问：

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

---

## 目录结构

```
kouboo/
├── backend/                  # 后端 API
│   ├── app/
│   │   ├── api/             # API 路由
│   │   ├── models/          # 数据库模型
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── services/        # 业务逻辑
│   │   └── db/              # 数据库连接
│   ├── migrations/          # Alembic 迁移
│   ├── tests/               # 测试
│   ├── requirements.txt     # Python 依赖
│   └── Dockerfile
├── gpu_worker/              # GPU Worker
│   ├── worker/
│   │   ├── capabilities/   # 能力模块（唇形同步）
│   │   ├── media/          # 媒体处理（ffmpeg）
│   │   └── probes/         # 环境探测
│   ├── tests/
│   ├── main.py             # Worker 主程序
│   └── pyproject.toml
├── moxing/                  # LstmSync 模型代码
├── docker-compose.yml       # Docker Compose 配置
├── DEPLOYMENT.md            # 部署文档
└── README.md
```

---

## 常见问题

### 1. 数据库迁移失败

```bash
# 检查数据库连接
psql $DATABASE_URL -c "SELECT 1"

# 重置迁移
alembic downgrade base
alembic upgrade head
```

### 2. Redis 连接失败

```bash
# 检查 Redis 状态
redis-cli ping

# 重启 Redis
sudo systemctl restart redis
```

### 3. MinIO 无法连接

```bash
# 检查 MinIO 状态
docker-compose ps minio

# 创建 Bucket（首次使用）
# 访问 http://localhost:9001
# 登录 minioadmin/minioadmin123
# 创建名为 "kouboo" 的 Bucket
```

### 4. Worker 无法认领任务

```bash
# 检查 Worker 日志
# 确保 WORKER_TOKEN 与后端 GPU_WORKER_TOKEN 一致
# 确保 API_BASE_URL 正确
```

---

## 下一步

- 阅读完整 [部署文档](DEPLOYMENT.md)
- 查看 [API 文档](http://localhost:8000/docs)
- 参与 [开发贡献](CONTRIBUTING.md)

---

## 获取帮助

- **GitHub Issues**: https://github.com/your-org/kouboo/issues
- **文档**: https://docs.kouboo.com
- **邮件**: support@kouboo.com
