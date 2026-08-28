# Kouboo 统一候选、性能优化与隔离部署设计

**状态：** 用户已批准方案 1（ECS 隔离部署和端到端验收通过后，再单独批准正式入口切换）
**日期：** 2026-08-07
**执行者：** 仅当前本地 Codex；不调用 Claude、Kimi 或外部 Agent 团队

## 1. 目标

本轮把分散的后端/GPU、Qwen、Flutter 和 ECS 计划整合为一个可追踪候选版本，优先缩短 LstmSync 实际耗时，在 RTX 5090 当前 AutoDL 业务容器内以非 Docker 进程运行 GPU Worker，并把同一候选以隔离 Compose 栈部署到阿里云 ECS。候选必须完成真实端到端验收，才允许进入另一次正式入口切换审批。

完成条件不是“文件存在”，而是统一提交、自动化测试、真实模型、服务器健康、备份恢复、回滚和端到端产物均有可复验记录。

## 2. 非目标

- 不在本轮接管 ECS 的 80/443，也不停止或修改现有 `digital-human-ecs`。
- 不在本轮停止或覆盖 ECS 端口 8000 上的旧 Kouboo systemd 服务。
- 不修改现有生产 PostgreSQL、Redis、卷或备份；不修复 `digital-human-ecs-redis-1` 的损坏 AOF。
- Flutter 前端方案未确定前，不创建业务 UI，不宣称 APK、IPA 或 HAP 完成。
- 不把模型权重、商业许可原件、Cookie、Token、OSS 凭证或数据库密码提交到 Git。
- 不自动合并到 `bootstrap`、`main` 或 `master`，不 push，不执行正式流量切换。

## 3. 已确认环境与约束

### 3.1 本地仓库

- 主检出为 `bootstrap@e743f404505aa4efbcb0e6c62aa714c53c2fddfa`。
- 主检出保留用户未跟踪文件 `gpu_worker_deployment_status.md` 和 `ssh_config_temp`。
- 工作在 `D:\AI-Agent-Workspaces\kouboo\worktrees\` 下的独立 worktree。

### 3.2 RTX 5090

- SSH 目标为 `root@connect.westd.seetacloud.com:25428`。
- 登录点是 AutoDL 业务容器，GPU 和 CUDA 可用。
- Docker、Podman、nerdctl、containerd CLI 和 Docker socket 均不可用；systemd 为 offline。
- 因此 GPU Worker 固定采用非 Docker 进程部署。
- 现有 vendor Supervisord 正在运行，但其原始配置文件不在业务容器可见路径内，不向其中注入项目配置。

### 3.3 阿里云 ECS

- `ssh aliyun` 可稳定连接，Docker 和 Docker Compose 可用。
- 80/443 已由 `digital-human-ecs` 使用，8000 已由旧 Kouboo systemd API 使用。
- 15432、16379、18080、18081、19000 和 19001 用于隔离验收栈，全部仅绑定 `127.0.0.1`。
- 隔离根目录固定为 `/opt/kouboo-acceptance`。

## 4. 统一候选版本

统一候选分支固定为 `ai/release-candidate/codex`，工作目录固定为：

```text
D:\AI-Agent-Workspaces\kouboo\worktrees\release-candidate-codex
```

候选按以下顺序组成：

1. 基线 `2ee7367d8255e0136315c281e9a47f36d252fb11`，包含累计后端/GPU/媒体和 Qwen prompt 基数修复。
2. 合入 `2ccc33d5bcfcbc9304813a2f17e6dcc59497a6b9` 的 Flutter 可执行检查修复。
3. 合入 `e9f526283f6d4938a39b7a98702a0f2bb2a31e77` 的 ECS 验收计划。
4. 在同一分支依次加入性能、GPU 非 Docker 部署、ECS 隔离 Compose、端到端和验收修补。

`git merge-tree` 已证明前两组合并均无文本冲突。每次合入后运行 `git diff --check` 和对应范围的测试。最终只报告候选提交，不自动合入主分支。

## 5. 缩短反馈周期

测试采用逐级升级，不在每次修改后重复执行完整长视频矩阵：

| 闸门 | 验证 | 进入条件 |
|---|---|---|
| G1 | 单元、合同、静态检查 | 每次实现修改 |
| G2 | 5.5 秒真实 LstmSync 金标 | LstmSync G1 通过 |
| G3 | 30 秒 cold/hot A/B | G2 输出时长、帧数、黑帧和哈希合同通过 |
| G4 | 1 分钟 cold/hot | G3 相对基线有明确改善且无回归 |
| G5 | 3/5/10 分钟 cold/hot | 统一候选功能冻结后仅执行一次 |
| G6 | 真实全生成短片 | ECS 和 RTX 均运行统一候选 |
| G7 | OSS、抖音、故障、恢复和最终报告 | G6 通过 |

G1-G4 失败时立即停在失败层修复，不继续消耗更长 GPU 时间。G5 只在最终候选运行，避免以小时为单位的重复返工。

## 6. LstmSync 性能设计

### 6.1 已确认根因

当前授权运行时的 `LstmSync.run()` 每次调用都会：

- 创建新的 ONNX Runtime `InferenceSession`；
- 从磁盘加载新的 HuBERT feature extractor；
- 从磁盘加载 HuBERT model 并移动到 GPU；
- 对分段视频重新执行逐帧人脸检测和复原。

外层虽然复用了 Runner 对象，但 60 秒分段仍重复前三项初始化。该问题确定会放大长视频耗时，但不能单独解释 1 分钟约 5 分钟，因此优化必须以 A/B 数据推进。

### 6.2 第一阶段最小优化

- ONNX Session、HuBERT extractor 和 HuBERT model 在 Runner 第一次使用时加载并保存在 Runner 生命周期内。
- 连续 `run()` 调用复用相同实例。
- 不改变模型权重、推理输入、batch size、sync offset、分段大小、帧序或输出编码合同。
- Worker 一个进程只建立一个 LstmSync Runner，`MAX_CONCURRENT_TASKS` 保持 1。
- 增加行为测试，证明两次 `run()` 只调用一次三个模型加载入口，并证明加载失败不会把半初始化对象标记为可用。

### 6.3 第二阶段条件优化

如果 G3/G4 相比当前基线提升不足 20%，才对人脸检测、HuBERT 推理、ONNX 推理、逐帧复原和 FFmpeg 阶段分别计时。只有数据证明人物帧预处理是主要瓶颈时，才按“人物输入哈希 + 预处理配置版本”缓存检测结果；不预先引入并行分段、分布式推理或新缓存服务。

### 6.4 正确性底线

- 输出包含视频和音频流。
- 25fps 合同不变。
- 音画时长、尾帧容差和黑帧合同不放宽。
- 10 分钟不得 OOM。
- 相同输入和模型版本保持可复现输出。

## 7. Codex CLI 配置修复

当前本机使用 `codex-cli 0.145.0`。`C:\Users\syj\.codex\config.toml` 第 4 行的 `disable_response_storage` 不是该版本支持的字段，严格配置模式会失败。

修复只删除这一字段，不修改 Provider、模型、API 地址、认证、sandbox 或其他配置。修复后运行：

```powershell
codex doctor
codex exec --strict-config --help
```

随后使用一个无写入的最小 `codex exec` 检查严格配置能够进入正常调用路径。后续项目执行只由当前本地 Codex 完成。

## 8. RTX 非 Docker Worker 部署

### 8.1 目录

```text
/root/autodl-tmp/kouboo/releases/<candidate-commit>/
/root/autodl-tmp/kouboo/shared/env.worker
/root/autodl-tmp/kouboo/runtime/
/root/autodl-tmp/kouboo/logs/
```

模型继续保存在数据盘既有模型目录，不复制进 release。release 记录统一候选提交、源码归档 SHA-256、模型哈希和 Python/CUDA/ONNX/PyTorch 版本。

### 8.2 进程控制

仓库提供 `start-worker.sh`、`stop-worker.sh` 和 `status-worker.sh`：

- `start-worker.sh` 校验绝对路径、环境文件权限、候选提交、GPU、模型文件和健康端口，然后通过独立进程组启动 Worker；PID 原子写入 runtime 目录。
- 重复启动返回当前健康状态，不产生第二个 Worker。
- `stop-worker.sh` 只终止 PID 文件记录且命令行匹配当前 release 的进程，不使用模糊 `pkill`。
- `status-worker.sh` 同时检查 PID、进程命令、loopback 健康端点和 GPU capability readiness。
- 日志不输出 Token、密码、预签名 URL 或 OSS 凭证。

AutoDL 业务容器重启后，先由同一个 `start-worker.sh` 人工恢复。只有发现平台提供可审计的自定义启动命令入口时，才注册该脚本；不创建另一套启动逻辑。

### 8.3 ECS 连接

RTX 使用受控 SSH 隧道访问 ECS loopback 后端：

```text
RTX 127.0.0.1:18080 → SSH tunnel → ECS 127.0.0.1:18080
```

隧道使用独立 PID 和状态文件，断开时 Worker readiness 变为失败且不领取新任务。

## 9. ECS 隔离候选部署

### 9.1 拓扑

Compose project 固定为 `kouboo-ecs-acceptance`：

| 服务 | 宿主机绑定 |
|---|---|
| PostgreSQL 16 | `127.0.0.1:15432` |
| Redis 7 | `127.0.0.1:16379` |
| Backend | `127.0.0.1:18080` |
| Caddy | `127.0.0.1:18081` |
| MinIO API | `127.0.0.1:19000` |
| MinIO Console | `127.0.0.1:19001` |

容器名、网络、卷和镜像全部带 `kouboo-acceptance-` 或统一候选提交标识，不复用现有项目对象。

### 9.2 版本化目录

```text
/opt/kouboo-acceptance/releases/<candidate-commit>
/opt/kouboo-acceptance/shared/env.acceptance
/opt/kouboo-acceptance/deployments/<candidate-commit>.json
/opt/kouboo-acceptance/backups/<candidate-commit>
```

部署脚本默认 dry-run；`--apply` 才允许创建上述新目录、构建候选镜像、创建隔离卷、对隔离数据库运行迁移并启动服务。脚本拒绝任何不在 `/opt/kouboo-acceptance` 下的目标，不执行 `down -v`、卷删除、旧 release 删除或现有服务停止。

### 9.3 数据与恢复

- 迁移只连接 `kouboo_acceptance` 数据库。
- PostgreSQL 和 Redis 备份写入当前候选备份目录并记录大小和 SHA-256。
- PostgreSQL 恢复只进入 scratch database，核对 Alembic 版本和表行数。
- 仅 scratch database 可在验收记录完成后删除；此删除属于单独的明确目标操作。
- 回滚只使用 `compose stop` 和先前 release 记录，不删除卷和备份。

## 10. 端到端数据流

真实验收固定覆盖：

```text
创建用户/项目
→ 上传或导入输入
→ 创建 ASR 任务
→ RTX Whisper
→ Qwen 单句改写与情绪
→ CosyVoice 按句语音
→ LstmSync 口型
→ 字幕、场景、画中画和封面
→ 最终 MP4 上传
→ ECS 查询完成状态并下载验证
```

同时记录注册、claim、heartbeat、取消、完成、Worker 中断恢复和重复提交幂等证据。最终 MP4 必须用 ffprobe、黑帧检测、时长、帧数、音轨和 SHA-256 验证。

## 11. Flutter 范围

前端方案未定期间只完成不会因 UI 设计改变而返工的合同层：

- API Client、认证、assets、projects、editor 和 output provider/service 测试；
- multipart 上传恢复；
- polling cancel/dispose；
- 后端 ID、路由、任务状态和错误字段一致性；
- `flutter analyze` 和 `flutter test`。

不创建业务页面、导航视觉方案或签名安装包；这些在前端书面方案批准后进入独立规格。

## 12. 故障与回滚

- 本地候选合入失败：保留各原始分支，放弃未批准的统一候选提交，不改主分支。
- RTX 启动失败：保留上一 release 和模型目录，停止候选 PID，恢复上一启动记录。
- ECS 构建或迁移失败：停止隔离候选栈，保留日志、release、卷和备份；现有系统继续运行。
- Worker 隧道断开：停止领取新任务，已有任务依租约超时恢复，不能伪造完成。
- E2E 失败：停在对应能力修复并重跑最近的短闸门，不回到已通过的长矩阵。
- 任何凭证疑似泄漏：立即停止验收、撤销或轮换凭证并扫描 Git 与日志。

## 13. 验收与正式切换边界

隔离阶段完成必须同时满足：

1. 统一候选 worktree clean，`git diff --check` 通过。
2. 后端/GPU 目标测试和 Flutter 静态/自动化测试通过。
3. Qwen 修复在 RTX 真实复跑通过。
4. RTX Worker 健康、注册、心跳和能力 readiness 通过。
5. ECS 所有隔离服务健康且只绑定 loopback。
6. 备份、scratch restore 和无数据删除回滚通过。
7. 完整真实生成产生合格 MP4。
8. 现有 `digital-human-ecs` 和旧 Kouboo 状态与验收前一致。
9. 没有未解决的 Critical/Important 问题或发布阻断条件。

达到这些条件后只提交候选提交、镜像标签、部署记录、测试证据、风险和正式切换变更清单。正式入口、域名、80/443、旧服务停止和生产数据库操作仍需要用户再次明确批准。
