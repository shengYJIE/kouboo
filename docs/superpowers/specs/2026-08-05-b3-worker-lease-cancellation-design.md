# B3 Worker 注册、租约与协作式取消补充规格

- 日期：2026-08-05
- 状态：设计已批准，等待书面规格确认
- 适用范围：P1 任务 6「任务状态机、租约和 GPU Worker 协议」与任务 7「GPU 能力注册和资源调度」
- 上位规格：`2026-08-01-digital-human-agent-design.md`
- 上位计划：`../plans/2026-08-01-digital-human-agent-implementation.md`

## 1. 目标

补齐 ECS 后端与实际 GPU Worker 之间的注册、租约和取消合同，使全新 Worker 可以自行注册并处理任务，所有 Worker 状态回报都绑定本次租约，处理中的取消能在 Worker 正常运行或崩溃两种情况下最终收敛，同时 Task 状态与 Worker 活跃任务计数保持一致。

本规格不引入 Redis 新队列、后台微服务、新数据库表或第三方依赖。

## 2. 不变量

1. 未注册、已禁用、能力不匹配、显存不足或达到并发上限的 Worker 不得领取任务。
2. claim 返回的 `lease_token` 必须由同一次任务执行的 heartbeat、complete 和 fail 原样回传；旧租约不能修改新租约或终态任务。
3. 每个 PROCESSING 任务最多贡献一个 `active_tasks` 计数；只有成功完成唯一终态转换的事务可以释放该计数。
4. 用户发出取消请求后，任务不得被重新领取，取消优先于之后到达的 complete 或 fail。
5. 用户取消 PROCESSING 任务时不得立即释放 Worker 容量；必须等 Worker 确认停止，或原租约过期后再释放，避免 GPU 尚未停止却收到新任务。
6. PostgreSQL 涉及 Task 和 Worker 的事务固定按 Task → Worker 顺序加锁；SQLite 不依赖 `FOR UPDATE`，使用条件更新比较并交换保证唯一赢家。
7. 任意失败或竞争结果都不得留下终态 Task 携带有效租约、负数 Worker 计数或永久不可收敛的取消任务。

## 3. Worker 注册合同

GPU Worker 在模型加载成功后、进入 claim 轮询前调用 `POST /worker/register`。注册失败时不得开始领取任务；连接类临时失败沿用轮询退避，认证或配置错误必须记录并停止启动。

注册请求包含：

- `worker_id`：稳定的节点标识。
- `capabilities`：当前已加载且可执行的显式能力列表，首个实现至少包含 `video_generation`。
- `model_versions`：已加载模型的可追踪版本；LstmSync 至少报告配置的模型版本或权重标识。
- `available_vram_mib`：启动时检测的 GPU 显存 MiB，可由显式环境配置覆盖以保留实际硬件校准能力。
- `max_concurrency`：节点并发上限；重型视频生成默认值为 1。

重复注册必须更新能力、模型版本、显存和并发上限，但不得重置后端维护的 `active_tasks` 或 `enabled`。

## 4. 租约合同

Worker 成功 claim 后保存响应中的 `task_id`、`lease_token` 和 `lease_expires_at`。heartbeat、complete 和 fail 请求必须同时携带 `worker_id` 与当前 `lease_token`。

后端只接受同时满足以下条件的状态回报：

- Task 仍为 PROCESSING；
- Task 当前 `worker_id` 与请求一致；
- Task 当前 `lease_token` 与请求一致。

正常 heartbeat 使用条件更新延长租约和更新进度。complete 与 fail 使用条件终态更新，并在同一事务中将对应 Worker 的 `active_tasks` 减 1、清除 Task 租约。竞争失败的一方不得再次释放计数。

## 5. 协作式取消状态机

### 5.1 PENDING 任务

用户取消 PENDING 任务时，后端执行带用户归属和当前状态条件的原子更新：

```text
PENDING -> CANCELLED
```

若取消赢得与 claim 的竞争，claim 的状态条件更新必须失败，Worker 计数不得增加。

### 5.2 PROCESSING 任务

用户取消 PROCESSING 任务时只设置 `cancel_requested = true`，保留 PROCESSING、Worker 归属、租约和 `active_tasks`。重复取消保持幂等。

Worker 下一次 heartbeat、complete 或 fail 到达时，后端先检查取消标记。若取消已请求，则取消优先并执行唯一终态转换：

```text
PROCESSING + cancel_requested -> CANCELLED
```

该事务必须：

- 验证 Worker 和租约；
- 将 Task 设为 CANCELLED；
- 设置完成时间；
- 清除 `lease_token` 和 `lease_expires_at`；
- 将对应 Worker 的 `active_tasks` 恰好减 1；
- 返回 HTTP 409 和稳定机器码 `TASK_CANCELLED`。

Worker 收到 `TASK_CANCELLED` 后停止当前执行，不得再发送 fail 或 complete。

### 5.3 Worker 崩溃

若 Worker 在确认取消前崩溃，Task 保持 PROCESSING 和 `cancel_requested = true`，直到租约过期。后续 claim 在分配新任务前清算已过期的取消任务：将其设为 CANCELLED、清除租约并恰好回收旧 Worker 计数，然后继续正常调度。

清算不得依赖发起 claim 的 Worker 是否具备被取消任务的能力，防止取消任务因能力过滤而永久滞留。

## 6. Worker 本地停止机制

Worker 为当前任务保存取消事件。heartbeat 循环必须在长时间模型执行期间持续运行；同步 LstmSync 调用通过 Python 标准库线程卸载，避免阻塞 asyncio 事件循环。

heartbeat 收到 `TASK_CANCELLED` 时设置取消事件。分段 LstmSync 管线在开始每个片段前以及片段完成后检查该事件；一旦取消，不再开始下一片段或最终拼接，并以专用取消结果返回上层。上层将取消与执行失败分开处理：取消只清理临时工作目录，不发送 fail。

无法安全中断正在执行的单个模型片段；取消延迟上限由 heartbeat 间隔、当前片段剩余时间和请求往返时间共同决定。默认 60 秒片段仍保留，实际部署可缩短 heartbeat 间隔，但不得以忙轮询替代。

## 7. 配置与文档合同

后端配置中的 JWT `SECRET_KEY` 与 Worker 认证 `GPU_WORKER_TOKEN` 必须独立生成。`QUICKSTART.md` 和 `DEPLOYMENT.md` 的后端 `.env` 示例必须显式定义 `GPU_WORKER_TOKEN`，Worker 的 `WORKER_TOKEN` 使用同一个值。

Worker 文档同时说明能力列表、模型版本、显存检测或覆盖值，以及 `MAX_CONCURRENCY=1` 的重型任务默认值。任何真实密钥不得进入 Git。

## 8. 错误处理

- 未注册或无可用任务：claim 返回 404，Worker 按现有轮询间隔重试。
- Worker 凭证错误：返回 401，启动注册失败并停止进入工作循环。
- Worker、租约或状态不匹配：返回现有 400/403 合同，不改变 Task 或计数。
- 已请求取消：合法当前租约的 heartbeat、complete 或 fail 收到 409 `TASK_CANCELLED`。
- 临时网络失败：Worker 记录错误并继续 heartbeat 或下一轮轮询；租约超时后由后端恢复，不伪造成功。

## 9. 自动化测试

### 9.1 后端

- PENDING cancel 与 claim 竞争，最终只能是未领取的 CANCELLED，或带取消标记的 PROCESSING；计数与状态一致。
- PROCESSING cancel 后的 heartbeat 收到 `TASK_CANCELLED`，Task 终结、租约清空、计数减 1。
- cancel 与 heartbeat、complete、fail 竞争时只有一个终态赢家，计数恰好释放一次。
- 已请求取消的 Task 不得续租、完成、失败或重新领取。
- Worker 崩溃后，过期取消任务在后续 claim 前收敛并释放旧 Worker 计数。
- 以上 SQLite 测试不得依赖 `FOR UPDATE` 生效；真实 PostgreSQL 锁行为在隔离 ECS 验收中复测。

### 9.2 GPU Worker

- 启动在第一次 claim 前发送完整注册请求。
- claim 返回的 lease token 出现在 heartbeat、complete 和 fail 请求中。
- `TASK_CANCELLED` 设置取消事件，取消路径不发送 fail 或 complete。
- heartbeat 在长时间分段执行期间继续发送。
- 分段管线在取消后不开始下一段或最终拼接。

### 9.3 文档与回归

- 文档扫描不得再出现 Worker token 等同 JWT `SECRET_KEY` 的描述。
- 两份后端启动示例必须定义 `GPU_WORKER_TOKEN`。
- B3 全量测试、并发重复测试、Alembic 单一 head、`git diff --check` 全部通过。
- 在 B6 实现前，全后端允许失败集合只能是已登记的四个 B6 RED，不得出现其他失败。

## 10. 验收边界

本地自动化验证协议状态、SQLite CAS 和 Worker 请求合同。以下证据不能由本地 SQLite 替代，必须在后续已批准的隔离部署阶段补齐：

- PostgreSQL `FOR UPDATE`、`SKIP LOCKED` 和 Task → Worker 锁顺序的真实竞争行为；
- ECS 与 RTX 5090 Worker 的注册、claim、heartbeat、取消、complete/fail 实际 HTTP 往返；
- Worker 处理中取消与 Worker 进程强制终止后的恢复；
- 最终 MP4 生成与 ffprobe 验收。

上述部署证据未取得前，不得声称生产端到端验收完成。
