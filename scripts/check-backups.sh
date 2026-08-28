#!/bin/bash
# 备份状态检查脚本
# 用法: ./check-backups.sh

BACKUP_DIR="/opt/kouboo/infra/compose/backups"
MAX_AGE_HOURS=25  # 备份不应超过 25 小时

echo "=== Kouboo Backup Status Check ==="
echo "Date: $(date)"
echo ""

# 检查 PostgreSQL 备份
echo "PostgreSQL Backups:"
LATEST_PG_BACKUP=$(find "$BACKUP_DIR" -name "postgres_*.sql.gz" -mtime -1 2>/dev/null | wc -l)

if [ "$LATEST_PG_BACKUP" -eq 0 ]; then
    echo "  ❌ ERROR: No recent PostgreSQL backup found!"
    PG_STATUS=1
else
    echo "  ✅ OK: Found $LATEST_PG_BACKUP recent backup(s)"
    LATEST_FILE=$(ls -t "$BACKUP_DIR"/postgres_*.sql.gz 2>/dev/null | head -1)
    if [ -n "$LATEST_FILE" ]; then
        echo "  Latest: $(basename $LATEST_FILE) ($(du -h $LATEST_FILE | cut -f1))"
    fi
    PG_STATUS=0
fi

echo ""

# 检查 Redis 备份
echo "Redis Backups:"
LATEST_REDIS_BACKUP=$(find "$BACKUP_DIR/redis" -name "redis_*.rdb" -mtime -1 2>/dev/null | wc -l)

if [ "$LATEST_REDIS_BACKUP" -eq 0 ]; then
    echo "  ⚠️  WARNING: No recent Redis backup found!"
    REDIS_STATUS=1
else
    echo "  ✅ OK: Found $LATEST_REDIS_BACKUP recent backup(s)"
    REDIS_STATUS=0
fi

echo ""

# 检查磁盘空间
echo "Disk Space:"
DISK_USAGE=$(df -h "$BACKUP_DIR" | tail -1 | awk '{print $5}' | sed 's/%//')
if [ "$DISK_USAGE" -gt 80 ]; then
    echo "  ⚠️  WARNING: Disk usage is ${DISK_USAGE}%"
    DISK_STATUS=1
else
    echo "  ✅ OK: Disk usage is ${DISK_USAGE}%"
    DISK_STATUS=0
fi

echo ""
echo "=== Summary ==="
if [ $PG_STATUS -eq 0 ] && [ $REDIS_STATUS -eq 0 ] && [ $DISK_STATUS -eq 0 ]; then
    echo "✅ All checks passed"
    exit 0
else
    echo "❌ Some checks failed"
    exit 1
fi
