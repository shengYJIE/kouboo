# Kouboo 部署指南

本文档描述如何在生产环境部署 Kouboo 智能口播数字人系统。

## 架构概览

```
┌─────────────────────────────────────────────────────────────┐
│                       用户设备                               │
│        Android / iOS / HarmonyOS NEXT                       │
└────────────────────┬────────────────────────────────────────┘
                     │ HTTPS
                     ▼
┌─────────────────────────────────────────────────────────────┐
│              阿里云 ECS (8.141.100.216)                      │
│  ┌─────────┐  ┌──────────┐  ┌──────────┐  ┌─────────┐     │
│  │  Caddy  │→ │ Backend  │→ │PostgreSQL│  │  Redis  │     │
│  │反向代理 │  │   API    │  │          │  │         │     │
│  └─────────┘  └────┬─────┘  └──────────┘  └─────────┘     │
│                    │                                         │
│                    │ 任务队列                                │
│                    ▼                                         │
└────────────────────┼─────────────────────────────────────────┘
                     │ HTTP (内网)
                     ▼
┌─────────────────────────────────────────────────────────────┐
│              GPU 服务器 (RTX 5090)                           │
│  ┌──────────────────────────────────────────────────────┐  │
│  │           GPU Worker (Docker)                        │  │
│  │  - LstmSync (唇形同步)                               │  │
│  │  - Whisper (语音识别)                                │  │
│  │  - CosyVoice (语音合成)                              │  │
│  │  - Qwen3-4B (文案改写)                               │  │
│  │  - FFmpeg (视频渲染)                                 │  │
│  └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
                     │
                     ▼
            ┌────────────────┐
            │  阿里云 OSS    │
            │  (对象存储)    │
            └────────────────┘
```

## 一、阿里云 ECS 部署（后端 API）

### 1.1 服务器要求

- **操作系统**: Ubuntu 22.04 LTS
- **配置**: 最低 4 vCPU / 8 GB RAM
- **磁盘**: 40 GB 系统盘 + 100 GB 数据盘
- **网络**: 公网 IP，开放端口 80, 443

### 1.2 前置准备

```bash
# 更新系统
sudo apt update && sudo apt upgrade -y

# 安装 Docker 和 Docker Compose
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER

# 安装 Git
sudo apt install -y git

# 创建部署目录
sudo mkdir -p /opt/kouboo
sudo chown $USER:$USER /opt/kouboo
```

### 1.3 部署步骤

```bash
# 1. 克隆代码（或上传发布包）
cd /opt/kouboo
git clone <repository-url> .

# 2. 创建环境配置
cd infra/ecs
cp env.example .env

# 3. 生成安全密钥
openssl rand -hex 32  # 用于 SECRET_KEY
openssl rand -hex 32  # 用于 GPU_WORKER_TOKEN
openssl rand -base64 24  # 用于 POSTGRES_PASSWORD
openssl rand -base64 24  # 用于 REDIS_PASSWORD

# 4. 编辑 .env 文件，填入密钥和 OSS 配置
vim .env

# 5. 运行数据库迁移（首次部署）
cd ../../backend
docker compose -f ../infra/compose/docker-compose.ecs.yml run --rm backend \
  alembic upgrade head

# 6. 启动服务
cd ../infra/compose
docker compose -f docker-compose.ecs.yml up -d

# 7. 验证健康状态
docker compose -f docker-compose.ecs.yml ps
curl http://localhost:8000/health

# 8. 查看日志
docker compose -f docker-compose.ecs.yml logs -f backend
```

### 1.4 生产环境配置清单

在 `infra/ecs/.env` 中配置以下必填项：

```bash
# 数据库密码（生成强密码）
POSTGRES_PASSWORD=<生成的强密码>
REDIS_PASSWORD=<生成的强密码>

# 安全密钥（使用 openssl rand -hex 32）
SECRET_KEY=<64 字符密钥>

# 阿里云 OSS 配置
S3_ENDPOINT=https://oss-cn-beijing.aliyuncs.com
S3_ACCESS_KEY=<阿里云 AccessKey>
S3_SECRET_KEY=<阿里云 SecretKey>
S3_BUCKET=kouboo
S3_REGION=cn-beijing

# GPU Worker 认证令牌
GPU_WORKER_TOKEN=<64 字符密钥>
```

### 1.5 域名和 HTTPS（可选）

如果需要绑定域名和 HTTPS：

```bash
# 编辑 Caddyfile
vim infra/ecs/Caddyfile

# 取消注释 HTTPS 配置部分，替换为实际域名
# Caddy 会自动申请 Let's Encrypt 证书

# 重启 Caddy
docker compose -f infra/compose/docker-compose.ecs.yml restart caddy
```

## 二、GPU 服务器部署（Worker）

### 2.1 服务器要求

- **GPU**: NVIDIA RTX 5090 (32GB)
- **系统**: Ubuntu 22.04 LTS
- **CUDA**: 12.6+
- **磁盘**: 200 GB（用于模型和临时文件）
- **网络**: 可访问阿里云 ECS 内网 IP

### 2.2 前置准备

```bash
# 安装 NVIDIA 驱动和 CUDA
# 参考: https://docs.nvidia.com/cuda/cuda-installation-guide-linux/

# 安装 Docker 和 NVIDIA Container Toolkit
curl -fsSL https://get.docker.com | sudo sh
distribution=$(. /etc/os-release;echo $ID$VERSION_ID)
curl -s -L https://nvidia.github.io/nvidia-docker/gpgkey | sudo apt-key add -
curl -s -L https://nvidia.github.io/nvidia-docker/$distribution/nvidia-docker.list | \
  sudo tee /etc/apt/sources.list.d/nvidia-docker.list
sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
sudo systemctl restart docker

# 验证 GPU 可用性
docker run --rm --gpus all nvidia/cuda:12.6.3-base-ubuntu22.04 nvidia-smi

# 创建工作目录
sudo mkdir -p /opt/kouboo-gpu /srv/models
sudo chown $USER:$USER /opt/kouboo-gpu /srv/models
```

### 2.3 准备模型文件

将以下模型文件复制到 `/srv/models/`：

```
/srv/models/
├── lstmsync/
│   ├── 256.m.onnx
│   └── checkpoints/
├── hubert/
│   └── chinese-hubert-base/
├── whisper/
│   └── whisper-large-v3-turbo/
├── cosyvoice/
│   └── CosyVoice3-0.5B/
└── qwen/
    └── Qwen3-4B-Instruct/
```

### 2.4 部署步骤

```bash
# 1. 克隆代码
cd /opt/kouboo-gpu
git clone <repository-url> .

# 2. 创建环境配置
cd infra/gpu
cp env.example .env

# 3. 编辑配置
vim .env

# 必填配置项：
# - KOUBOO_API_URL=http://<ECS 内网 IP>:8000
# - WORKER_TOKEN=<与 ECS 一致的 GPU_WORKER_TOKEN>
# - HOST_MODELS_DIR=/srv/models
# - S3_* 配置（与 ECS 一致）

# 4. 构建镜像
docker compose -f docker-compose.gpu.yml build

# 5. 启动 Worker
docker compose -f docker-compose.gpu.yml up -d

# 6. 验证状态
docker compose -f docker-compose.gpu.yml ps
docker compose -f docker-compose.gpu.yml logs -f gpu-worker

# 7. 测试 GPU 可用性
docker exec kouboo-gpu-worker nvidia-smi
```

### 2.5 Worker 配置清单

在 `infra/gpu/.env` 中配置：

```bash
# 后端 API 地址
KOUBOO_API_URL=http://8.141.100.216:8000

# Worker 认证令牌（与 ECS 的 GPU_WORKER_TOKEN 一致）
WORKER_TOKEN=<64 字符密钥>

# 模型目录（宿主机绝对路径）
HOST_MODELS_DIR=/srv/models

# OSS 配置（与 ECS 一致）
S3_ENDPOINT=https://oss-cn-beijing.aliyuncs.com
S3_ACCESS_KEY=<阿里云 AccessKey>
S3_SECRET_KEY=<阿里云 SecretKey>
S3_BUCKET=kouboo
S3_REGION=cn-beijing

# Worker 标识
WORKER_ID=gpu-worker-rtx5090-1
WORKER_CAPABILITIES=asr,rewrite,tts,avatar,lipsync,render,video_generation
MAX_CONCURRENT_TASKS=1

# GPU 配置
CUDA_VISIBLE_DEVICES=0
```

## 三、服务管理

### 3.1 ECS 服务管理

```bash
# 启动所有服务
cd /opt/kouboo/infra/compose
docker compose -f docker-compose.ecs.yml up -d

# 停止所有服务
docker compose -f docker-compose.ecs.yml down

# 重启某个服务
docker compose -f docker-compose.ecs.yml restart backend

# 查看日志
docker compose -f docker-compose.ecs.yml logs -f backend
docker compose -f docker-compose.ecs.yml logs -f postgres

# 查看资源使用
docker stats

# 进入容器调试
docker compose -f docker-compose.ecs.yml exec backend /bin/sh
```

### 3.2 GPU Worker 管理

```bash
# 启动 Worker
cd /opt/kouboo-gpu/infra/gpu
docker compose -f docker-compose.gpu.yml up -d

# 停止 Worker
docker compose -f docker-compose.gpu.yml down

# 重启 Worker
docker compose -f docker-compose.gpu.yml restart

# 查看日志
docker compose -f docker-compose.gpu.yml logs -f gpu-worker

# 监控 GPU 使用
watch -n 1 nvidia-smi
```

### 3.3 数据库迁移

```bash
# 查看当前迁移版本
docker compose -f docker-compose.ecs.yml exec backend alembic current

# 升级到最新版本
docker compose -f docker-compose.ecs.yml exec backend alembic upgrade head

# 回滚一个版本
docker compose -f docker-compose.ecs.yml exec backend alembic downgrade -1

# 查看迁移历史
docker compose -f docker-compose.ecs.yml exec backend alembic history
```

## 四、更新部署

### 4.1 后端 API 更新

```bash
cd /opt/kouboo

# 1. 拉取最新代码
git pull origin main

# 2. 重新构建镜像
cd infra/compose
docker compose -f docker-compose.ecs.yml build backend

# 3. 运行数据库迁移（如有）
docker compose -f docker-compose.ecs.yml run --rm backend alembic upgrade head

# 4. 滚动重启（零停机）
docker compose -f docker-compose.ecs.yml up -d --no-deps backend

# 5. 验证
curl http://localhost:8000/health
docker compose -f docker-compose.ecs.yml logs -f backend
```

### 4.2 GPU Worker 更新

```bash
cd /opt/kouboo-gpu

# 1. 拉取最新代码
git pull origin main

# 2. 重新构建镜像
cd infra/gpu
docker compose -f docker-compose.gpu.yml build

# 3. 停止旧容器并启动新容器
docker compose -f docker-compose.gpu.yml up -d

# 4. 验证
docker compose -f docker-compose.gpu.yml logs -f gpu-worker
```

## 五、监控和日志

### 5.1 日志位置

- **ECS 后端日志**: `/opt/kouboo/infra/compose/logs/`
- **Caddy 日志**: 容器内 `/var/log/caddy/`
- **GPU Worker 日志**: `/opt/kouboo-gpu/infra/gpu/logs/`

### 5.2 健康检查

```bash
# 后端健康检查
curl http://localhost:8000/health

# 数据库连接测试
docker compose -f docker-compose.ecs.yml exec postgres \
  psql -U kouboo -d kouboo -c "SELECT 1;"

# Redis 连接测试
docker compose -f docker-compose.ecs.yml exec redis \
  redis-cli -a $REDIS_PASSWORD ping
```

### 5.3 性能监控

```bash
# 容器资源使用
docker stats

# GPU 使用监控
nvidia-smi dmon -s pucvmet

# 磁盘使用
df -h
docker system df
```

## 六、安全加固

### 6.1 防火墙配置

```bash
# 仅开放必要端口
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 80/tcp    # HTTP
sudo ufw allow 443/tcp   # HTTPS
sudo ufw enable
```

### 6.2 密钥轮换

定期轮换以下密钥：

1. **SECRET_KEY**: 影响所有 JWT 令牌，轮换后用户需重新登录
2. **GPU_WORKER_TOKEN**: 影响 Worker 认证，需同步更新 ECS 和 GPU 服务器
3. **数据库密码**: 需同时更新 `.env` 和数据库实例

### 6.3 数据库安全

- PostgreSQL 仅监听 `127.0.0.1`（容器内网络）
- 使用强密码（至少 24 字符）
- 定期备份数据库（参考 `backup-restore.md`）

## 七、故障排查

### 7.1 后端无法启动

```bash
# 查看详细日志
docker compose -f docker-compose.ecs.yml logs backend

# 常见问题：
# - 数据库连接失败：检查 DATABASE_URL 和 PostgreSQL 状态
# - Redis 连接失败：检查 REDIS_URL 和密码
# - 端口冲突：检查 8000 端口是否被占用
```

### 7.2 GPU Worker 无法连接

```bash
# 检查网络连通性
docker exec kouboo-gpu-worker curl http://8.141.100.216:8000/health

# 检查认证令牌
# 确保 GPU Worker 的 WORKER_TOKEN 与 ECS 的 GPU_WORKER_TOKEN 一致

# 检查 GPU 可用性
docker exec kouboo-gpu-worker nvidia-smi
```

### 7.3 任务处理失败

```bash
# 查看 Worker 日志
docker compose -f docker-compose.gpu.yml logs -f gpu-worker

# 常见问题：
# - OOM：增加 PYTORCH_CUDA_ALLOC_CONF，或减少 MAX_CONCURRENT_TASKS
# - 模型加载失败：检查 /srv/models 目录和文件权限
# - OSS 上传失败：检查 S3_* 配置和网络
```

## 八、备份和恢复

参考 `backup-restore.md` 文档。

## 九、开发环境 vs 生产环境

| 项目 | 开发环境 | 生产环境 |
|------|----------|----------|
| 数据库 | Docker Compose | Docker Compose / 云数据库 |
| Redis | Docker Compose | Docker Compose / 云 Redis |
| OSS | MinIO (本地) | 阿里云 OSS |
| HTTPS | 否 | Caddy 自动证书 |
| Worker | 本地 Python | Docker + GPU |
| 日志级别 | DEBUG | INFO |
| 密钥 | 示例密钥 | 强随机密钥 |

## 十、扩展性考虑

### 10.1 水平扩展

- **后端 API**: 增加 `docker-compose.ecs.yml` 中的 `replicas`，配合负载均衡
- **GPU Worker**: 在多台 GPU 服务器上部署，使用相同的 `KOUBOO_API_URL` 和 `WORKER_TOKEN`
- **数据库**: 考虑使用阿里云 RDS PostgreSQL（主从复制）

### 10.2 高可用

- **后端**: 使用 Nginx/SLB 负载均衡多个后端实例
- **数据库**: RDS 自动备份 + 多可用区部署
- **Redis**: 使用阿里云 Redis 集群模式

## 相关文档

- [备份和恢复指南](backup-restore.md)
- [监控和告警](monitoring.md)
- [故障排查手册](troubleshooting.md)

## RTX 5090 非 Docker 隔离候选

AutoDL RTX 主机无 Docker 且 systemd offline，因此验收候选使用普通进程。源码只能位于 `/root/autodl-tmp/kouboo/releases/<40位提交>`，env 必须位于 Git 外且权限为 600。Worker 健康端口固定绑定 `127.0.0.1:8001`。

```powershell
# 默认 dry-run，不改 RTX
./scripts/deploy-gpu-process.ps1 -Commit (git rev-parse HEAD) -EnvFile D:\path\to\env.worker

# 仅上传新 release/env 并执行远端 dry-run；不会启动 Worker
./scripts/deploy-gpu-process.ps1 -Commit (git rev-parse HEAD) -EnvFile D:\path\to\env.worker -Apply
```

ECS acceptance 后端仍只绑定 `127.0.0.1:18080`。本地创建两条 SSH 连接：本地 `28080 -> ECS 18080`，RTX `18080 -> 本地 28080`。不得把 ECS 私钥复制到 RTX，也不得开放 ECS 验收端口到公网。

```powershell
./scripts/start-acceptance-tunnel.ps1
./scripts/stop-acceptance-tunnel.ps1
```

启动、状态和停止脚本都核对 PID、`/proc/<pid>/cwd`、命令行与 loopback health；停止脚本只发送 TERM，不使用 `pkill`、`killall` 或不受控 KILL。
