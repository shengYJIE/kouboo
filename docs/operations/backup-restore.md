# Kouboo 备份和恢复指南

本文档描述 Kouboo 系统的备份策略和恢复流程。

## 一、备份范围

### 1.1 需要备份的数据

| 数据类型 | 存储位置 | 备份频率 | 保留期限 |
|---------|---------|---------|---------|
| PostgreSQL 数据库 | ECS Docker Volume | 每日 | 30 天 |
| Redis 数据 | ECS Docker Volume | 每日 | 7 天 |
| 用户上传资源 | 阿里云 OSS | OSS 版本控制 | 永久 |
| 生成的视频 | 阿里云 OSS | 7 天自动清理 | 7 天 |
| 配置文件 | ECS 文件系统 | 手动 + Git | - |
| 模型文件 | GPU 服务器 | 手动 | - |

### 1.2 不需要备份的数据

- Docker 镜像（可重新构建）
- 临时文件和缓存
- 日志文件（超过 30 天）
- 应用代码（Git 管理）

## 二、PostgreSQL 数据库备份

### 2.1 自动备份脚本

在 ECS 服务器上创建备份脚本：

```bash
#!/bin/bash
# /opt/kouboo/scripts/backup-postgres.sh

set -e

# 配置
BACKUP_DIR="/opt/kouboo/infra/compose/backups"
CONTAINER_NAME="kouboo-postgres"
DB_NAME="kouboo"
DB_USER="kouboo"
RETENTION_DAYS=30
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="postgres_${DB_NAME}_${DATE}.sql.gz"

# 创建备份目录
mkdir -p "$BACKUP_DIR"

# 执行备份
echo "[$(date)] Starting PostgreSQL backup..."
docker exec -t "$CONTAINER_NAME" pg_dump -U "$DB_USER" -d "$DB_NAME" \
  --format=plain --no-owner --no-acl \
  | gzip > "$BACKUP_DIR/$BACKUP_FILE"

# 验证备份文件
if [ -f "$BACKUP_DIR/$BACKUP_FILE" ]; then
    SIZE=$(du -h "$BACKUP_DIR/$BACKUP_FILE" | cut -f1)
    echo "[$(date)] Backup completed: $BACKUP_FILE ($SIZE)"
else
    echo "[$(date)] ERROR: Backup failed!"
    exit 1
fi

# 清理旧备份
echo "[$(date)] Cleaning old backups (older than $RETENTION_DAYS days)..."
find "$BACKUP_DIR" -name "postgres_*.sql.gz" -mtime +$RETENTION_DAYS -delete

# 列出当前备份
echo "[$(date)] Current backups:"
ls -lh "$BACKUP_DIR"/postgres_*.sql.gz | tail -5

echo "[$(date)] Backup process completed."
```

### 2.2 设置定时任务

```bash
# 添加执行权限
chmod +x /opt/kouboo/scripts/backup-postgres.sh

# 添加到 crontab（每天凌晨 2 点执行）
crontab -e

# 添加以下行
0 2 * * * /opt/kouboo/scripts/backup-postgres.sh >> /var/log/kouboo-backup.log 2>&1
```

### 2.3 手动备份

```bash
# 立即执行备份
/opt/kouboo/scripts/backup-postgres.sh

# 或直接使用 docker exec
docker exec kouboo-postgres pg_dump -U kouboo -d kouboo \
  --format=plain --no-owner --no-acl \
  | gzip > /opt/kouboo/backups/manual_backup_$(date +%Y%m%d).sql.gz
```

## 三、PostgreSQL 数据库恢复

### 3.1 恢复前准备

```bash
# 1. 停止后端服务（防止写入）
cd /opt/kouboo/infra/compose
docker compose -f docker-compose.ecs.yml stop backend

# 2. 确认数据库容器运行
docker compose -f docker-compose.ecs.yml ps postgres

# 3. 列出可用备份
ls -lh /opt/kouboo/infra/compose/backups/postgres_*.sql.gz
```

### 3.2 恢复数据库

```bash
# 方法 1：删除并重建数据库（推荐）
docker exec -it kouboo-postgres psql -U kouboo -d postgres -c "DROP DATABASE IF EXISTS kouboo;"
docker exec -it kouboo-postgres psql -U kouboo -d postgres -c "CREATE DATABASE kouboo;"

# 解压备份并导入
BACKUP_FILE="/opt/kouboo/infra/compose/backups/postgres_kouboo_20260804_020000.sql.gz"
gunzip -c "$BACKUP_FILE" | docker exec -i kouboo-postgres psql -U kouboo -d kouboo

# 方法 2：覆盖现有数据（保留数据库）
gunzip -c "$BACKUP_FILE" | docker exec -i kouboo-postgres psql -U kouboo -d kouboo \
  --set ON_ERROR_STOP=on
```

### 3.3 恢复后验证

```bash
# 1. 检查表和记录数
docker exec kouboo-postgres psql -U kouboo -d kouboo -c "\dt"
docker exec kouboo-postgres psql -U kouboo -d kouboo -c "SELECT COUNT(*) FROM users;"
docker exec kouboo-postgres psql -U kouboo -d kouboo -c "SELECT COUNT(*) FROM assets;"

# 2. 运行数据库迁移（确保架构最新）
docker compose -f docker-compose.ecs.yml run --rm backend alembic upgrade head

# 3. 重启后端服务
docker compose -f docker-compose.ecs.yml start backend

# 4. 测试 API
curl http://localhost:8000/health
```

## 四、Redis 数据备份

### 4.1 自动备份脚本

Redis 默认使用 AOF (Append Only File) 持久化：

```bash
#!/bin/bash
# /opt/kouboo/scripts/backup-redis.sh

set -e

BACKUP_DIR="/opt/kouboo/infra/compose/backups/redis"
CONTAINER_NAME="kouboo-redis"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="redis_${DATE}.rdb"
RETENTION_DAYS=7

mkdir -p "$BACKUP_DIR"

echo "[$(date)] Starting Redis backup..."

# 触发 Redis 保存快照
docker exec "$CONTAINER_NAME" redis-cli -a "$REDIS_PASSWORD" BGSAVE

# 等待快照完成
sleep 5

# 复制 RDB 文件
docker cp "$CONTAINER_NAME:/data/dump.rdb" "$BACKUP_DIR/$BACKUP_FILE"

echo "[$(date)] Backup completed: $BACKUP_FILE"

# 清理旧备份
find "$BACKUP_DIR" -name "redis_*.rdb" -mtime +$RETENTION_DAYS -delete

echo "[$(date)] Redis backup process completed."
```

### 4.2 Redis 恢复

```bash
# 1. 停止 Redis 容器
docker compose -f docker-compose.ecs.yml stop redis

# 2. 恢复备份文件
BACKUP_FILE="/opt/kouboo/infra/compose/backups/redis/redis_20260804_020000.rdb"
docker cp "$BACKUP_FILE" kouboo-redis:/data/dump.rdb

# 3. 启动 Redis
docker compose -f docker-compose.ecs.yml start redis

# 4. 验证
docker exec kouboo-redis redis-cli -a "$REDIS_PASSWORD" PING
docker exec kouboo-redis redis-cli -a "$REDIS_PASSWORD" DBSIZE
```

## 五、阿里云 OSS 备份

### 5.1 启用 OSS 版本控制

```bash
# 使用阿里云 CLI 启用版本控制
aliyun oss bucket-versioning --method put oss://kouboo --status enabled

# 或在阿里云控制台：
# OSS 控制台 -> Bucket 列表 -> kouboo -> 数据保护 -> 版本控制 -> 开启
```

### 5.2 配置生命周期规则

在阿里云 OSS 控制台配置：

1. **用户资源（永久保留）**:
   - 前缀: `assets/voices/`, `assets/avatars/`, `assets/materials/`
   - 操作: 无过期规则

2. **生成视频（7 天自动删除）**:
   - 前缀: `renders/`
   - 操作: 7 天后删除当前版本

3. **临时文件（1 天自动删除）**:
   - 前缀: `temp/`
   - 操作: 1 天后删除

### 5.3 OSS 数据导出

```bash
# 安装 ossutil
wget http://gosspublic.alicdn.com/ossutil/1.7.18/ossutil-v1.7.18-linux-amd64.zip
unzip ossutil-v1.7.18-linux-amd64.zip
sudo mv ossutil-v1.7.18-linux-amd64/ossutil /usr/local/bin/

# 配置 ossutil
ossutil config

# 导出整个 Bucket
ossutil cp -r oss://kouboo /backup/oss-kouboo/

# 仅导出用户资源
ossutil cp -r oss://kouboo/assets /backup/oss-assets/
```

## 六、配置文件备份

### 6.1 关键配置文件

```bash
# 备份配置文件到 Git（移除敏感信息）
/opt/kouboo/infra/ecs/.env.example
/opt/kouboo/infra/ecs/Caddyfile
/opt/kouboo/infra/compose/docker-compose.ecs.yml

# 敏感配置单独备份
/opt/kouboo/infra/ecs/.env  # 包含密钥，不进入 Git
```

### 6.2 配置备份脚本

```bash
#!/bin/bash
# /opt/kouboo/scripts/backup-config.sh

BACKUP_DIR="/opt/kouboo/backups/config"
DATE=$(date +%Y%m%d)

mkdir -p "$BACKUP_DIR"

# 备份配置（加密敏感文件）
tar -czf "$BACKUP_DIR/config_${DATE}.tar.gz" \
  --exclude='*.pyc' \
  --exclude='__pycache__' \
  /opt/kouboo/infra/ecs/.env \
  /opt/kouboo/infra/ecs/Caddyfile

# 使用 GPG 加密（需要先设置 GPG 密钥）
# gpg --symmetric --cipher-algo AES256 "$BACKUP_DIR/config_${DATE}.tar.gz"

echo "Config backup completed: $BACKUP_DIR/config_${DATE}.tar.gz"
```

## 七、完整系统恢复流程

### 7.1 灾难恢复场景

假设 ECS 服务器完全损坏，需要在新服务器上恢复：

```bash
# 1. 准备新服务器（参考 deploy.md）
# - 安装 Docker 和 Docker Compose
# - 克隆代码仓库
# - 创建目录结构

# 2. 恢复配置文件
scp backup-server:/backups/config_latest.tar.gz /tmp/
tar -xzf /tmp/config_latest.tar.gz -C /

# 3. 启动基础服务
cd /opt/kouboo/infra/compose
docker compose -f docker-compose.ecs.yml up -d postgres redis

# 4. 等待数据库就绪
sleep 10
docker compose -f docker-compose.ecs.yml exec postgres pg_isready -U kouboo

# 5. 恢复数据库
BACKUP_FILE="/path/to/postgres_backup.sql.gz"
docker exec kouboo-postgres psql -U kouboo -d postgres -c "CREATE DATABASE kouboo;"
gunzip -c "$BACKUP_FILE" | docker exec -i kouboo-postgres psql -U kouboo -d kouboo

# 6. 恢复 Redis（可选）
docker cp /path/to/redis_backup.rdb kouboo-redis:/data/dump.rdb
docker compose -f docker-compose.ecs.yml restart redis

# 7. 运行数据库迁移
docker compose -f docker-compose.ecs.yml run --rm backend alembic upgrade head

# 8. 启动后端和反向代理
docker compose -f docker-compose.ecs.yml up -d backend caddy

# 9. 验证
curl http://localhost:8000/health
docker compose -f docker-compose.ecs.yml logs -f backend
```

### 7.2 验证清单

- [ ] PostgreSQL 数据库连接正常
- [ ] Redis 连接正常
- [ ] 用户可以登录
- [ ] 资源列表可以加载
- [ ] OSS 访问正常
- [ ] GPU Worker 可以连接
- [ ] 新任务可以创建和处理
- [ ] 日志正常输出

## 八、定期演练

### 8.1 每季度恢复演练

建议每季度执行一次完整恢复演练：

```bash
# 1. 在隔离环境创建测试服务器
# 2. 使用最新备份恢复完整系统
# 3. 验证所有功能正常
# 4. 记录恢复时间和遇到的问题
# 5. 更新本文档
```

### 8.2 恢复时间目标 (RTO)

| 组件 | 目标恢复时间 |
|------|------------|
| PostgreSQL | < 30 分钟 |
| Redis | < 10 分钟 |
| 后端 API | < 15 分钟 |
| GPU Worker | < 20 分钟 |
| **总计** | **< 1.5 小时** |

### 8.3 恢复点目标 (RPO)

| 数据类型 | 最大数据丢失 |
|---------|-----------|
| PostgreSQL | < 24 小时 |
| Redis | < 24 小时 |
| OSS 资源 | 0（版本控制）|

## 九、异地备份

### 9.1 OSS 跨区域复制

在阿里云控制台配置跨区域复制：

1. OSS 控制台 -> Bucket 列表 -> kouboo
2. 数据安全 -> 跨区域复制
3. 配置目标 Bucket（如 `kouboo-backup-shanghai`）

### 9.2 数据库备份上传到 OSS

```bash
#!/bin/bash
# 上传 PostgreSQL 备份到 OSS

BACKUP_DIR="/opt/kouboo/infra/compose/backups"
LATEST_BACKUP=$(ls -t "$BACKUP_DIR"/postgres_*.sql.gz | head -1)

if [ -f "$LATEST_BACKUP" ]; then
    ossutil cp "$LATEST_BACKUP" oss://kouboo/backups/postgres/
    echo "Uploaded to OSS: $LATEST_BACKUP"
fi
```

## 十、监控备份状态

### 10.1 备份监控脚本

```bash
#!/bin/bash
# /opt/kouboo/scripts/check-backups.sh

BACKUP_DIR="/opt/kouboo/infra/compose/backups"
MAX_AGE_HOURS=25  # 备份不应超过 25 小时

LATEST_BACKUP=$(find "$BACKUP_DIR" -name "postgres_*.sql.gz" -mtime -1 | wc -l)

if [ "$LATEST_BACKUP" -eq 0 ]; then
    echo "ERROR: No recent PostgreSQL backup found!"
    # 发送告警（邮件/webhook）
    exit 1
else
    echo "OK: Found $LATEST_BACKUP recent backup(s)"
    ls -lh "$BACKUP_DIR"/postgres_*.sql.gz | tail -1
fi
```

### 10.2 添加到监控系统

```bash
# 添加到 crontab（每小时检查一次）
0 * * * * /opt/kouboo/scripts/check-backups.sh || echo "Backup check failed" | mail -s "Kouboo Backup Alert" admin@example.com
```

## 相关文档

- [部署指南](deploy.md)
- [故障排查手册](troubleshooting.md)
