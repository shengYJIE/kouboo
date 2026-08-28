#!/bin/bash
# PostgreSQL 自动备份脚本
# 用法: ./backup-postgres.sh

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
ls -lh "$BACKUP_DIR"/postgres_*.sql.gz 2>/dev/null | tail -5 || echo "No backups found"

echo "[$(date)] Backup process completed."
