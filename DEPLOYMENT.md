# Kouboo 部署指南

## 系统架构

```
┌─────────────┐         ┌─────────────┐         ┌─────────────┐
│  用户浏览器  │ ──────> │ 后端 API     │ <────── │ GPU Worker  │
│             │         │ (阿里云)     │         │ (算力服务器) │
└─────────────┘         └─────────────┘         └─────────────┘
                              │                        │
                              ├─> PostgreSQL           ├─> LstmSync 模型
                              ├─> Redis                ├─> HuBERT 模型
                              └─> 阿里云 OSS            └─> ffmpeg
```

## 一、阿里云服务器（后端 API）

### 1.1 系统要求
- **操作系统**：Ubuntu 22.04 LTS / CentOS 8+
- **CPU**：2 核心以上
- **内存**：4GB 以上
- **磁盘**：20GB 以上
- **Python**：3.11+

### 1.2 安装依赖

```bash
# 更新系统
sudo apt update && sudo apt upgrade -y

# 安装 Python 3.11
sudo apt install python3.11 python3.11-venv python3.11-dev -y

# 安装 PostgreSQL
sudo apt install postgresql postgresql-contrib -y

# 安装 Redis
sudo apt install redis-server -y

# 启动服务
sudo systemctl start postgresql
sudo systemctl start redis
sudo systemctl enable postgresql
sudo systemctl enable redis
```

### 1.3 配置数据库

```bash
# 切换到 postgres 用户
sudo -u postgres psql

# 创建数据库和用户
CREATE DATABASE kouboo;
CREATE USER kouboo_user WITH PASSWORD 'your_secure_password';
GRANT ALL PRIVILEGES ON DATABASE kouboo TO kouboo_user;
\q
```

### 1.4 配置阿里云 OSS

1. 登录阿里云控制台
2. 创建 OSS Bucket（推荐：私有读写）
3. 创建 AccessKey（RAM 用户，最小权限原则）
4. 记录：
   - Endpoint（如：oss-cn-beijing.aliyuncs.com）
   - AccessKey ID
   - AccessKey Secret
   - Bucket 名称

### 1.5 部署后端

```bash
# 克隆代码
cd /opt
git clone <repository_url> kouboo
cd kouboo/backend

# 创建虚拟环境
python3.11 -m venv venv
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt  # 需要创建此文件

# 创建配置文件
cat > .env << EOF
# 环境
ENVIRONMENT=production
DEBUG=false

# 数据库
DATABASE_URL=postgresql://kouboo_user:your_secure_password@localhost:5432/kouboo

# Redis
REDIS_URL=redis://localhost:6379/0

# 安全（生成独立的随机密钥）
SECRET_KEY=$(openssl rand -hex 32)
GPU_WORKER_TOKEN=$(openssl rand -hex 32)

# S3/OSS
S3_ENDPOINT=https://oss-cn-beijing.aliyuncs.com
S3_ACCESS_KEY=<your_access_key>
S3_SECRET_KEY=<your_secret_key>
S3_BUCKET=<your_bucket_name>
S3_REGION=cn-beijing
EOF

# 运行数据库迁移
alembic upgrade head

# 测试启动
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 1.6 配置 Systemd 服务

```bash
# 创建服务文件
sudo cat > /etc/systemd/system/kouboo-api.service << EOF
[Unit]
Description=Kouboo API Service
After=network.target postgresql.service redis.service

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/kouboo/backend
Environment="PATH=/opt/kouboo/backend/venv/bin"
ExecStart=/opt/kouboo/backend/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# 启动服务
sudo systemctl daemon-reload
sudo systemctl start kouboo-api
sudo systemctl enable kouboo-api

# 查看状态
sudo systemctl status kouboo-api
```

### 1.7 配置 Nginx 反向代理

```bash
# 安装 Nginx
sudo apt install nginx -y

# 配置站点
sudo cat > /etc/nginx/sites-available/kouboo << EOF
server {
    listen 80;
    server_name your_domain.com;

    client_max_body_size 100M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
EOF

# 启用站点
sudo ln -s /etc/nginx/sites-available/kouboo /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

### 1.8 配置 SSL（Let's Encrypt）

```bash
# 安装 Certbot
sudo apt install certbot python3-certbot-nginx -y

# 获取证书
sudo certbot --nginx -d your_domain.com

# 自动续期已配置
```

---

## 二、算力服务器（GPU Worker）

### 2.1 系统要求
- **操作系统**：Ubuntu 22.04 LTS
- **GPU**：NVIDIA RTX 3090 / 4090 / 5090（8GB+ VRAM）
- **CPU**：8 核心以上
- **内存**：32GB 以上
- **磁盘**：100GB 以上（SSD）
- **Python**：3.11
- **CUDA**：12.1+
- **cuDNN**：8.9+

### 2.2 安装 NVIDIA 驱动和 CUDA

```bash
# 安装驱动
sudo apt install nvidia-driver-535 -y

# 验证驱动
nvidia-smi

# 安装 CUDA Toolkit（访问 NVIDIA 官网下载）
wget https://developer.download.nvidia.com/compute/cuda/12.1.0/local_installers/cuda_12.1.0_530.30.02_linux.run
sudo sh cuda_12.1.0_530.30.02_linux.run

# 添加环境变量
echo 'export PATH=/usr/local/cuda-12.1/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda-12.1/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc

# 验证 CUDA
nvcc --version
```

### 2.3 安装 Python 和依赖

```bash
# 安装 Python 3.11
sudo apt install python3.11 python3.11-venv python3.11-dev -y

# 安装 ffmpeg
sudo apt install ffmpeg -y

# 验证 ffmpeg
ffmpeg -version
```

### 2.4 部署 GPU Worker

```bash
# 克隆代码
cd /opt
git clone <repository_url> kouboo
cd kouboo/gpu_worker

# 创建虚拟环境
python3.11 -m venv venv
source venv/bin/activate

# 安装依赖（需要 PyTorch CUDA 版本）
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
pip install -e .

# 创建工作目录
mkdir -p workspace models checkpoints

# 下载模型（需要从授权渠道获取）
# - models/256.m.onnx（LstmSync 权重）
# - models/hubert/（HuBERT 模型，1024 hidden_size）
# - checkpoints/（辅助模型：repair.npy, buffalo_l）
```

### 2.5 配置 Worker

```bash
# 创建配置文件
cat > .env << EOF
# Worker 配置
WORKER_ID=worker-gpu-001
API_BASE_URL=https://your_domain.com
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
LSTMSYNC_WEIGHTS=/opt/kouboo/gpu_worker/models/256.m.onnx
HUBERT_MODEL=/opt/kouboo/gpu_worker/models/hubert
CHECKPOINTS=/opt/kouboo/gpu_worker/checkpoints
WORKSPACE=/opt/kouboo/gpu_worker/workspace
EOF

# AVAILABLE_VRAM_MIB 说明：
# - 设置为 0 时，Worker 启动时自动探测 CUDA 可用显存
# - 设置为正整数时，使用该值作为硬件标定的显存容量（覆盖运行时探测）

# 测试运行
python main.py
```

### 2.6 配置 Systemd 服务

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

# 查看状态
sudo systemctl status kouboo-worker
sudo journalctl -u kouboo-worker -f
```

---

## 三、验证部署

### 3.1 健康检查

```bash
# 检查后端 API
curl https://your_domain.com/health

# 预期输出
{
  "status": "healthy",
  "database": "connected",
  "redis": "connected"
}
```

### 3.2 创建测试用户

```bash
curl -X POST https://your_domain.com/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "TestPassword123"
  }'
```

### 3.3 创建测试任务

```bash
# 登录获取 Token
TOKEN=$(curl -X POST https://your_domain.com/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "TestPassword123"
  }' | jq -r '.access_token')

# 创建脚本
SCRIPT_ID=$(curl -X POST https://your_domain.com/scripts \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "测试脚本",
    "content": "这是一段测试内容",
    "voice_id": "voice_001"
  }' | jq -r '.id')

# 生成视频任务
curl -X POST https://your_domain.com/scripts/$SCRIPT_ID/generate \
  -H "Authorization: Bearer $TOKEN"

# 查看任务状态
curl -X GET https://your_domain.com/tasks \
  -H "Authorization: Bearer $TOKEN"
```

### 3.4 监控 Worker 日志

```bash
# 实时查看 Worker 日志
sudo journalctl -u kouboo-worker -f

# 预期看到
# - "Worker worker-gpu-001 starting..."
# - "Claimed task X"
# - "Task X completed"
```

---

## 四、生产环境优化

### 4.1 数据库优化

```sql
-- 连接到 PostgreSQL
sudo -u postgres psql kouboo

-- 创建索引
CREATE INDEX CONCURRENTLY idx_tasks_status_lease ON tasks(status, lease_expires_at);
CREATE INDEX CONCURRENTLY idx_tasks_owner_status ON tasks(owner_user_id, status);

-- 配置连接池
-- 编辑 /etc/postgresql/14/main/postgresql.conf
max_connections = 100
shared_buffers = 256MB
effective_cache_size = 1GB
```

### 4.2 Redis 持久化

```bash
# 编辑 /etc/redis/redis.conf
appendonly yes
appendfsync everysec
```

### 4.3 日志管理

```bash
# 配置日志轮转
sudo cat > /etc/logrotate.d/kouboo << EOF
/var/log/kouboo/*.log {
    daily
    rotate 7
    compress
    delaycompress
    notifempty
    create 0644 ubuntu ubuntu
    sharedscripts
}
EOF
```

### 4.4 监控告警

推荐使用：
- **Prometheus + Grafana**：指标监控
- **Sentry**：错误追踪
- **阿里云云监控**：服务器监控

---

## 五、安全检查清单

- [ ] 数据库密码强度（16+ 字符）
- [ ] SECRET_KEY 随机生成（64 字符）
- [ ] OSS Bucket 私有权限
- [ ] Nginx 启用 HTTPS
- [ ] 防火墙仅开放 80/443 端口
- [ ] Worker Token 与后端 GPU_WORKER_TOKEN 一致
- [ ] 定期更新系统和依赖
- [ ] 配置备份策略
- [ ] 启用 API 速率限制
- [ ] 日志敏感信息脱敏

---

## 六、故障排查

### 6.1 后端 API 无法启动

```bash
# 检查日志
sudo journalctl -u kouboo-api -n 100

# 常见问题
# - 数据库连接失败：检查 DATABASE_URL
# - Redis 连接失败：检查 REDIS_URL
# - 端口占用：lsof -i :8000
```

### 6.2 Worker 无法认领任务

```bash
# 检查 Worker 日志
sudo journalctl -u kouboo-worker -n 100

# 常见问题
# - 401 Unauthorized：检查 WORKER_TOKEN 是否与后端 GPU_WORKER_TOKEN 一致
# - 404 No tasks：正常，等待任务创建
# - 网络连接失败：检查 API_BASE_URL
```

### 6.3 任务一直处于 processing 状态

```bash
# 检查租约过期时间
psql kouboo -c "SELECT id, status, lease_expires_at FROM tasks WHERE status='processing';"

# 如果租约已过期但状态未更新，重启 Worker
sudo systemctl restart kouboo-worker
```

---

## 七、扩容指南

### 7.1 水平扩展 Worker

```bash
# 在新的 GPU 服务器上重复第二章步骤
# 修改 WORKER_ID 为唯一值
WORKER_ID=worker-gpu-002

# 启动多个 Worker
# 任务会自动负载均衡
```

### 7.2 数据库主从复制

参考 PostgreSQL 官方文档配置流复制。

### 7.3 Redis 集群

参考 Redis 官方文档配置集群模式。

---

## 八、备份策略

### 8.1 数据库备份

```bash
# 每日自动备份
sudo cat > /etc/cron.daily/kouboo-backup << EOF
#!/bin/bash
pg_dump kouboo | gzip > /backup/kouboo-$(date +%Y%m%d).sql.gz
# 保留最近 30 天
find /backup -name "kouboo-*.sql.gz" -mtime +30 -delete
EOF

sudo chmod +x /etc/cron.daily/kouboo-backup
```

### 8.2 OSS 备份

阿里云 OSS 自带版本控制和跨区域复制功能，建议启用。

---

## 联系支持

- **技术文档**：https://docs.kouboo.com
- **问题反馈**：https://github.com/your-org/kouboo/issues
- **紧急支持**：support@kouboo.com
