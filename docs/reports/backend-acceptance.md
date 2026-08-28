# Kouboo 后端生产验收报告

## 结论（2026-08-09）

后端 API、生产数据层、RTX Worker、阿里云 OSS 和正式 HTTPS 入口已部署并通过技术硬闸门。正式入口为 `https://api.huameiwenhua.cn`，不依赖本机 SSH 隧道。

当前可以进行受控技术内测，但还不能声明“完整商业上线验收完成”：清晰普通话 CER 缺少合格的人工金标音频/逐字稿，LstmSync 商业授权原件也尚未形成可核验的内部归档记录。Flutter 按用户要求冻结，不属于本报告范围。

## 生产运行身份

- 统一部署候选：`b8c59d83ec0f25a9276c74f4c56908767f0df411`
- 应用运行源码基线：`ee8274ca616b737c0f4690248282821172534745`；两提交间 `backend/` 与 `gpu_worker/worker/` 无差异，后者只增加生产运维、验收测试和报告
- ECS：`kouboo-green-caddy`、`kouboo-green-backend`、`kouboo-green-postgres`、`kouboo-green-redis`
- RTX Worker：release `/root/autodl-tmp/kouboo/releases/b8c59d83ec0f25a9276c74f4c56908767f0df411`
- 正式 Worker PID（统一候选切换后）：`711761`
- 生产数据库：全新库 `kouboo`
- OSS：阿里云北京 Bucket，ECS/RTX 使用相互独立的 RAM 用户与最小权限策略

## 硬闸门

| 闸门 | 状态 | 证据 |
|---|---|---|
| DNS、TLS、HTTP 跳转 | PASS | `api.huameiwenhua.cn -> 8.141.100.216`；HTTP 308；Let's Encrypt 证书有效期至 2026-11-07 |
| ECS 就绪 | PASS | Backend/PostgreSQL/Redis/Caddy 均运行；`/health/ready` 返回 database/redis ready |
| Redis 鉴权与持久化 | PASS | 无密码返回 `NOAUTH`；带密码 SAVE 通过；RDB 校验通过 |
| RTX Worker 注册 | PASS | Worker 以正式 HTTPS 地址注册；故障演练后 PID `703453`、`video_generation` ready |
| 正式 HTTPS 真实 E2E | PASS | 当前候选 3/3；H.264/AAC、3.4 秒、黑帧 0；证据 `evidence-formal-official-e2e.json` |
| 处理中取消 | PASS | 正式任务 `3`：`CANCELLED`、`retry_count=0`、无 `output_data` |
| Worker 崩溃与租约重领 | PASS | 正式任务 `4`：PID `699810` 崩溃，60 秒租约后由 PID `703453` 重领并完成；单一确定性对象 `/outputs/task_4/final_video.mp4` |
| 备份与 scratch restore | PASS | PostgreSQL custom dump、Redis RDB、逐表行数/内容哈希清单生成；恢复到临时库成功并删除临时库；生产库未修改 |
| 定时任务 | PASS | cron 服务 active；02:10 备份、03:20 清理到期成品；备份保留 30 天 |
| 安全与隔离自动化 | PASS | 后端安全/权限/SSRF/租约测试包含在 324 项后端回归中 |
| 1/3/5/10 分钟 cold/hot | PASS（复用） | `9d3db113` 的 8/8 RTX 矩阵；到当前候选只改 OSS 配置/上传，未改 LstmSync 与媒体算法；最长 598.643 秒、无 OOM/黑帧 |
| 抖音 50 样本 | PASS（复用） | 固定样本 50/50、100%；当前差异未改导入模块 |
| 清晰普通话 CER ≤ 5% | BLOCKED | 现有 `speech.mp3` 帧头损坏且合同参考文本与实际内容不符，不能作为金标；需要合格音频和人工逐字稿 |
| 商业许可证归档 | BLOCKED | 用户已说明取得 LstmSync 授权，但仓库/服务器只有台账说明，没有内部存放位置、原件校验值和授权范围复核记录 |
| 外部告警通知 | WARN | Docker restart、健康检查、日志轮转和 cron 已有；尚无可用的邮件/Webhook/监控平台接收地址 |

## 最终自动化

- `python -m pytest backend/tests -q -ra`：324 项通过，退出码 0。
- `python -m pytest gpu_worker/tests -q -ra`：317 passed、120 skipped；skip 为本机缺 CUDA/FFmpeg/Whisper/librosa 等，真实 RTX 链路另有正式证据。
- `python -m pytest tests/deployment -q -ra`：29 passed。
- `python -m mypy backend/app gpu_worker/worker`：95 个源文件无问题。
- `python -m compileall -q backend gpu_worker moxing scripts`：通过。
- `git diff --check`：通过（仅有 PowerShell LF→CRLF 工作区提示）。

## 数据保护与回滚

- 生产 env 为 `600 root:root`，未在报告中记录任何密码、Token 或 AccessKey。
- 正式切换前的回滚元数据保存在 `/opt/kouboo-production-green/backups/formal-cutover-20260809/`。
- 旧商业容器及数据保留；未删除旧数据库、volume 或用户文件。
- 本轮只创建并删除精确 scratch 数据库；没有删除生产数据。

## 上线前仅剩的外部输入

1. 提供一组清晰普通话 WAV/FLAC（建议至少 20 条）及人工校对逐字稿，以运行可复核 CER；不得继续使用当前损坏的 `speech.mp3`。
2. 给出 LstmSync 商业授权原件的内部只读存放位置，并记录文件 SHA-256、授权主体、允许的产品/平台和有效期。
3. 如要求无人值守生产运维，提供告警 Webhook、邮件或监控平台接入信息。

在 1、2 未关闭前，本报告只批准技术内测，不批准对外商业发布；这两个阻塞点不能通过代码代替。
