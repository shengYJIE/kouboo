# Kouboo 部署和运维脚本

本目录包含用于部署、备份和监控的运维脚本。

## 备份脚本

### backup-postgres.sh
PostgreSQL 数据库自动备份脚本。

**功能**:
- 创建 PostgreSQL 数据库备份（gzip 压缩）
- 自动清理 30 天前的旧备份
- 验证备份文件完整性

**使用**:
```bash
# 手动执行
cd /opt/kouboo
./scripts/backup-postgres.sh

# 添加到 crontab（每天凌晨 2 点）
0 2 * * * /opt/kouboo/scripts/backup-postgres.sh >> /var/log/kouboo-backup.log 2>&1
```

### backup-redis.sh
Redis 数据自动备份脚本。

**功能**:
- 触发 Redis BGSAVE 创建 RDB 快照
- 复制快照到备份目录
- 自动清理 7 天前的旧备份

**使用**:
```bash
# 手动执行
cd /opt/kouboo
REDIS_PASSWORD=<密码> ./scripts/backup-redis.sh

# 添加到 crontab（每天凌晨 3 点）
0 3 * * * REDIS_PASSWORD=<密码> /opt/kouboo/scripts/backup-redis.sh >> /var/log/kouboo-backup.log 2>&1
```

### check-backups.sh
备份状态监控脚本。

**功能**:
- 检查最近 24 小时内是否有 PostgreSQL 备份
- 检查最近 24 小时内是否有 Redis 备份
- 检查备份目录磁盘空间使用率

**使用**:
```bash
# 手动执行
cd /opt/kouboo
./scripts/check-backups.sh

# 添加到监控系统（每小时检查）
0 * * * * /opt/kouboo/scripts/check-backups.sh || echo "Backup check failed" | mail -s "Kouboo Backup Alert" admin@example.com
```

## 权限设置

部署到服务器后，设置执行权限：

```bash
chmod +x /opt/kouboo/scripts/*.sh
```

## 日志

建议将脚本输出重定向到日志文件：

```bash
# 创建日志目录
sudo mkdir -p /var/log/kouboo
sudo chown $USER:$USER /var/log/kouboo

# 在 crontab 中添加日志重定向
0 2 * * * /opt/kouboo/scripts/backup-postgres.sh >> /var/log/kouboo/backup.log 2>&1
```

## 告警

建议配置备份失败告警：

1. **邮件告警**: 使用 `mail` 命令发送邮件
2. **Webhook 告警**: 使用 `curl` 发送到监控系统
3. **日志监控**: 使用 ELK/Loki 监控日志文件

示例（邮件告警）:
```bash
0 2 * * * /opt/kouboo/scripts/backup-postgres.sh || echo "PostgreSQL backup failed on $(hostname)" | mail -s "Kouboo Backup Failed" admin@example.com
```

## 相关文档

- [部署指南](../docs/operations/deploy.md)
- [备份和恢复](../docs/operations/backup-restore.md)

## RTX 非 Docker Worker

RTX 主机没有 Docker/systemd。候选 Worker 使用版本化 release、600 权限 env 和 PID 所有权检查：

```bash
bash scripts/start-gpu-worker.sh --release /root/autodl-tmp/kouboo/releases/<commit> --env-file /root/autodl-tmp/kouboo/runtime/<commit>/env.worker --dry-run
bash scripts/start-gpu-worker.sh --release /root/autodl-tmp/kouboo/releases/<commit> --env-file /root/autodl-tmp/kouboo/runtime/<commit>/env.worker
bash scripts/status-gpu-worker.sh --release /root/autodl-tmp/kouboo/releases/<commit>
bash scripts/stop-gpu-worker.sh --release /root/autodl-tmp/kouboo/releases/<commit>
```

本地双跳隧道只使用 loopback：

```powershell
./scripts/start-acceptance-tunnel.ps1
./scripts/stop-acceptance-tunnel.ps1
```

`deploy-gpu-process.ps1` 默认只做本地 dry-run；必须显式传 `-Apply` 才会创建 RTX release，且仍只执行远端 Worker dry-run，不会自动启动进程。

## ECS 隔离候选

`deploy-ecs-acceptance.ps1` 默认执行只读 dry-run；只有显式 `-Apply` 才会创建 `/opt/kouboo-acceptance` 并启动 acceptance-prefixed 服务：

```powershell
./scripts/deploy-ecs-acceptance.ps1 -Commit (git rev-parse HEAD)
./scripts/deploy-ecs-acceptance.ps1 -Commit (git rev-parse HEAD) -EnvFile D:\path\to\env.acceptance -Apply
```

脚本不操作现有 `digital-human-ecs-*` 容器，不绑定公网端口，不删除 release、volume 或数据库。
