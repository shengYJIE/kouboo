#!/bin/bash
# Redis 自动备份脚本
# 用法: ./backup-redis.sh

set -e

BACKUP_DIR="/opt/kouboo/infra/compose/backups/redis"
CONTAINER_NAME="kouboo-redis"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="redis_${DATE}.rdb"
RETENTION_DAYS=7

mkdir -p "$BACKUP_DIR"

echo "[$(date)] Starting Redis backup..."

# 触发 Redis 保存快照
docker exec "$CONTAINER_NAME" redis-cli -a "${REDIS_PASSWORD}" BGSAVE

# 等待快照完成
sleep 5

# 复制 RDB 文件
docker cp "$CONTAINER_NAME:/data/dump.rdb" "$BACKUP_DIR/$BACKUP_FILE"

if [ -f "$BACKUP_DIR/$BACKUP_FILE" ]; then
    SIZE=$(du -h "$BACKUP_DIR/$BACKUP_FILE" | cut -f1)
    echo "[$(date)] Backup completed: $BACKUP_FILE ($SIZE)"
else
    echo "[$(date)] ERROR: Backup failed!"
    exit 1
fi

# 清理旧备份
find "$BACKUP_DIR" -name "redis_*.rdb" -mtime +$RETENTION_DAYS -delete

echo "[$(date)] Redis backup process completed."
