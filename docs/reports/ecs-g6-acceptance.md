# ECS G6 隔离候选验收

## 2026-08-08 统一候选复验

- 状态：PASS（隔离端口；正式 80/443 未切换）
- 代码候选：`9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- ECS release：`/opt/kouboo-acceptance/releases/9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- Backend 镜像：`kouboo-acceptance-backend:9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- OCI revision：`9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- 镜像 digest：`sha256:692c3dc0219b3af465b37a94bb7d4a835de4f3ab1d55628869ef59d120b718d1`
- `127.0.0.1:18080/health/live`、`/health/ready` 和 `127.0.0.1:18081/health/ready` 均 HTTP 200。
- ECS stop/start 后隔离栈恢复 ready；既有 `digital-human-ecs-*` 名称、镜像和端口清单保持一致；生产 80/443、生产数据库未修改。
- 既有 `digital-human-ecs-redis-1` 的重启状态在本轮前已存在，本轮未操作。

以下旧候选条目保留作历史对照。

- 状态：PASS（仅隔离候选，不含正式入口切换）
- 验收时间：2026-08-07 17:40:09 +08:00
- 候选提交：`3e2cc946cdb53cb8fb79df1df17242ee9aea6684`
- 归档 SHA-256：`1ed80ef4ebb4dca087a34e4943ddb46443b037fb71bcc78ca62380aaf8c4b715`
- 后端镜像：`kouboo-acceptance-backend:3e2cc946cdb53cb8fb79df1df17242ee9aea6684`
- 镜像 ID：`sha256:764fa7dc54fd6322f08d72372a124a65a69fd410253f1ab6bce522d55ccb17c4`
- Alembic 版本：`h5i6j7k8l901`

## 健康与隔离证据

| 检查 | 结果 |
|---|---|
| Backend `/health/live`（127.0.0.1:18080） | HTTP 200 |
| Backend `/health/ready`（127.0.0.1:18080） | HTTP 200 |
| Caddy `/health/ready`（127.0.0.1:18081） | HTTP 200 |
| PostgreSQL 15432 | 仅 `127.0.0.1` |
| Redis 16379 | 仅 `127.0.0.1` |
| Backend 18080 | 仅 `127.0.0.1` |
| Caddy 18081 | 仅 `127.0.0.1` |
| MinIO API 19000 | `127.0.0.1` 与 `[::1]`，均为回环 |
| MinIO Console 19001 | 仅 `127.0.0.1` |
| 远端 env 权限 | `600` |
| `SNAPSHOT_COMMIT` | 与候选提交一致 |
| 部署记录 | `healthy` |

验收项目包含 PostgreSQL、Redis、MinIO、Backend 和 Caddy；长运行容器均为 healthy，MinIO 初始化容器退出码为 0。未开放新的公网端口，未切换 80/443 或正式域名。

## 既有服务保护

部署脚本在 Apply 前后比较 `digital-human-ecs-*` 运行清单并通过。以下九个既有容器名称保持不变：API、Web、PostgreSQL、Redis、Worker、Rewrite Worker、Pipeline Worker、Subtitle Worker、Overlay Worker。既有 Redis 在本次部署前后均处于自身的重启状态，本候选未修改或重启任何这些容器。

验收数据层复用既有 `kouboo-acceptance-*` volumes；未删除或重建 PostgreSQL、Redis、MinIO 数据卷，也未删除任何历史失败 release。

## 本轮故障与修复证据

1. 官方 PyPI/Fastly 下载在构建中持续等待；固定阿里云 PyPI 镜像并设置 30 秒超时、2 次重试后，依赖层 60.9 秒完成。
2. Caddy 原站点地址被解析为 HTTPS 且监听通配地址；改为显式 HTTP 并绑定 IPv4 loopback 后，代理健康检查返回 200。
3. 当前 MinIO 版本在显式 IPv4 loopback 参数之外打开同端口 IPv6 loopback；验收器允许 `127.0.0.1`/`::1`，仍拒绝通配或非回环监听。

## 尚未覆盖

本报告只关闭 ECS 隔离部署闸门。RTX Worker 同提交部署、真实生成 E2E、取消/租约恢复、备份恢复、回滚和长时性能矩阵仍由后续闸门验收。正式入口切换不在本轮授权范围内。

---

## 2026-08-07 统一候选最终复验

- 运行提交：`31f2a083e9a2127346f9def10dca4a72ab1c0d2f`
- 归档 SHA-256：`1c8dd95db9665297dfb2274bb0c36ea25af2c4f3f4006d94788fecbde94bc998`
- ECS release：`/opt/kouboo-acceptance/releases/31f2a083e9a2127346f9def10dca4a72ab1c0d2f`
- RTX release：`/root/autodl-tmp/kouboo/releases/31f2a083e9a2127346f9def10dca4a72ab1c0d2f`
- Alembic：`i6j7k8l9m012`

| 复验项 | 结果 |
|---|---|
| PostgreSQL、Redis、MinIO、Backend、Caddy 长运行服务 | PASS |
| Backend `/health/live`、`/health/ready` | PASS |
| 六个验收端口仅回环监听 | PASS |
| 80/443、端口 8000 和 `digital-human-ecs-*` 未切换 | PASS |
| 真实上传到终稿 E2E | PASS，任务 `4` |
| 取消 | PASS，任务 `5`，无输出 |
| Worker 崩溃与租约重领 | PASS，任务 `7` |
| PostgreSQL/Redis 备份 | PASS |
| PostgreSQL scratch 恢复与行数比对 | PASS |
| ECS/RTX 非破坏 stop/start | PASS |

真实 E2E 终稿为 H.264/AAC、1080x1920、25 fps、3.400 秒，大小 1,049,945 bytes，SHA-256 为 `62a381bebdc0c8ec0c9581c71554f65f2d33f58b0c268d2f6e09accda2b175d3`，blackdetect 为 0。

备份目录为 `/opt/kouboo-acceptance/backups/31f2a083e9a2127346f9def10dca4a72ab1c0d2f`。PostgreSQL 备份为 39,058 bytes、SHA-256 `9e6a695dfe24a475c9cf62fe184338d706d0ac148b695760c284e5356e11f2b9`；Redis RDB 为 89 bytes、SHA-256 `09603a8f786242dcf1b659cf1c6d73de3b0a4f8b156a40770e21be477437d738`。恢复库 `kouboo_acceptance_restore_check` 与源库一致：Alembic `i6j7k8l9m012`、12 张表、53 行；比对后只删除该 scratch 库。

ECS stop 期间，既有容器 ID/名称/镜像清单前后一致，端口 8000 健康检查保持 HTTP 200。既有 `digital-human-ecs-redis-1` 在本次演练前已处于自身重启状态，本轮未修改或重启它。正式入口切换仍不在本报告范围内。
