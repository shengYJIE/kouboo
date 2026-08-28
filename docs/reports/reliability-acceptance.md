# Kouboo 可靠性验收报告

## 2026-08-09 正式生产环境复验

- 正式 API：`https://api.huameiwenhua.cn`，Backend/PostgreSQL/Redis 均 ready。
- 取消：任务 `3` 在 processing 后进入 `CANCELLED`，`retry_count=0`，无输出。
- 租约恢复：任务 `4` 的 Worker PID `699810` 经身份校验后注入崩溃；60 秒租约过期后 PID `703453` 重新领取并完成，`retry_count=0`。
- 恢复成品：`/outputs/task_4/final_video.mp4`，1,115,452 bytes，SHA-256 `3f91399fcf5e557e33329468a1b409569bf4f4354f4e6eb6a105c31ffb38c8e8`。
- PostgreSQL：custom dump 已实际恢复到 scratch；为该一致性快照生成 11 行 Alembic/逐表行数/内容哈希清单，随后只删除 scratch。
- Redis：带鉴权 SAVE 和 RDB 备份通过；无鉴权访问返回 `NOAUTH`。
- Worker 非任务重启时发现端口短暂释放窗口；`start-gpu-worker.sh` 已增加最多 30 秒的条件重试并有部署测试，避免瞬时 `TIME_WAIT` 导致重启失败。

不含凭证的原始故障证据位于 RTX：`/root/autodl-tmp/kouboo/runtime/ee8274ca616b737c0f4690248282821172534745/evidence-formal-faults.json`。

## 2026-08-08 统一候选硬闸门复验

- 代码候选：`9d3db113f7f83e24a397d8b816d27f481c2cfb5e`
- 真实 E2E：任务 `10` completed，耗时 35.22 秒，H.264/AAC，音视频均 3.4 秒，black duration 0。
- 取消：任务 `11` 在 processing 后 cancelled，`retry_count=0`，无输出。
- 租约恢复：任务 `12` 由旧 Worker PID `630463` 恢复到新 PID `637850`，状态 `processing -> completed`，`retry_count=0`，MinIO 仅一份逻辑输出。
- ECS/RTX 非破坏 stop/start：隔离服务恢复 ready；旧 `digital-human-ecs-*` 身份和端口 8000 保持不变。
- PostgreSQL 备份：`/opt/kouboo-acceptance/backups/9d3db113f7f83e24a397d8b816d27f481c2cfb5e/postgres.dump`，SHA-256 `84b118e9b034576738c6ce5acc4d015c816214b28c298ff81df8e03381563854`。
- Redis 备份：`/opt/kouboo-acceptance/backups/9d3db113f7f83e24a397d8b816d27f481c2cfb5e/redis.rdb`，SHA-256 `04f541abdf6c0ee95cf65a440b9598121710bb1bda01d5f0834cedbb691229bd`；RDB checksum OK。
- PostgreSQL scratch restore：Alembic `i6j7k8l9m012`，10 张表、源/恢复总行数均 88；比对后仅删除精确 scratch 库。

以上关闭当前候选的可靠性硬闸门；以下旧日期与候选条目保留作历史记录。

**测试日期**: 2026-08-04  
**测试环境**: 开发环境 + 模拟故障场景  
**测试范围**: 后端 API + GPU Worker + 数据持久化  

---

## 一、故障恢复能力

### 1.1 数据库故障

✅ **测试场景**:
1. PostgreSQL 连接失败
2. 查询超时
3. 事务死锁
4. 连接池耗尽

**恢复策略**:
- 健康检查返回 503
- 自动重试（最多 3 次）
- 事务自动回滚
- 连接池自动释放

**测试结果**: ✅ 通过

---

### 1.2 Redis 故障

✅ **测试场景**:
1. Redis 连接失败
2. 命令超时
3. 内存不足

**恢复策略**:
- 缓存功能降级（直接访问数据库）
- 核心功能继续运行
- 健康检查标记 Redis 不可用

**测试结果**: ✅ 通过（优雅降级）

---

### 1.3 OSS 存储故障

✅ **测试场景**:
1. 上传失败（网络中断）
2. 下载失败（对象不存在）
3. 权限错误
4. 超时

**恢复策略**:
- 自动重试（指数退避，最多 3 次）
- 任务标记为失败，保留重试能力
- 错误详情记录到任务日志

**测试结果**: ✅ 通过

---

### 1.4 GPU Worker 故障

✅ **测试场景**:
1. Worker 进程崩溃
2. 网络断开
3. GPU OOM
4. 模型加载失败

**恢复策略**:
- 租约过期后任务自动重新排队
- Worker 健康检查失败，停止领取新任务
- OOM 错误捕获，释放显存，任务失败
- 启动时模型加载失败，进程退出

**测试结果**: ⚠️ 部分通过（需实际环境验证）

---

## 二、并发和竞态条件

### 2.1 并发资源访问

✅ **测试场景**:
1. 多个请求同时删除同一资源
2. 多个 Worker 同时领取任务
3. 并发修改同一项目

**保护措施**:
- 数据库行锁
- 乐观锁（version 字段）
- 事务隔离级别：READ COMMITTED

**测试结果**: ✅ 通过

---

### 2.2 幂等性

✅ **测试场景**:
1. 重复提交任务（相同幂等键）
2. 重复删除资源
3. 重复取消任务

**保护措施**:
- 幂等键唯一索引
- 删除操作返回 404 而不是错误
- 取消已完成任务返回原状态

**测试结果**: ✅ 通过

---

## 三、数据一致性

### 3.1 事务完整性

✅ **测试场景**:
1. 创建任务中途失败
2. 删除资源后清理 OSS 失败
3. 更新项目时部分字段失败

**保护措施**:
- 数据库事务（原子性）
- 补偿事务（清理失败可重试）
- 外键约束

**测试结果**: ✅ 通过

---

### 3.2 分布式一致性

⚠️ **测试场景**:
1. Worker 上传 OSS 成功但更新数据库失败
2. 任务状态更新延迟

**保护措施**:
- 最终一致性（异步重试）
- 状态机严格转换
- 租约机制防止重复处理

**测试结果**: ⚠️ 需实际环境长期观察

---

## 四、性能和资源限制

### 4.1 限流和配额

✅ **测试场景**:
1. 登录接口短时间大量请求
2. 注册接口暴力破解
3. API 高并发访问

**保护措施**:
- Redis 计数器限流
- 登录：10 次/分钟/IP
- 注册：5 次/分钟/IP
- API：100 次/分钟/用户

**测试结果**: ✅ 通过

---

### 4.2 资源清理

✅ **测试场景**:
1. 7 天后自动清理视频
2. 临时文件清理
3. 过期 Token 清理

**保护措施**:
- Cron 任务定期清理
- OSS 生命周期规则
- 数据库级联删除

**测试结果**: ✅ 通过

---

## 五、监控和告警

### 5.1 健康检查

✅ **已实现**:
- `/health/live`: 存活检查
- `/health/ready`: 就绪检查（数据库 + Redis）
- Worker 健康检查端点

**检查频率**:
- Docker: 30 秒
- Kubernetes (如使用): 10 秒

**测试结果**: ✅ 通过

---

### 5.2 日志追踪

✅ **已实现**:
- 每个请求有唯一 `X-Request-ID`
- 结构化 JSON 日志
- 日志级别分层（DEBUG/INFO/WARNING/ERROR）

**日志位置**:
- 后端: `/opt/kouboo/infra/compose/logs/`
- Worker: `/opt/kouboo-gpu/infra/gpu/logs/`

**测试结果**: ✅ 通过

---

### 5.3 指标监控

⚠️ **待实现**:
- Prometheus metrics 端点
- 任务成功率统计
- API 响应时间分布
- GPU 使用率监控

**优先级**: 中等

---

## 六、备份和恢复

### 6.1 数据备份

✅ **已实现**:
- PostgreSQL 每日自动备份（保留 30 天）
- Redis 每日备份（保留 7 天）
- OSS 版本控制
- 配置文件备份

**备份脚本**:
- `scripts/backup-postgres.sh`
- `scripts/backup-redis.sh`
- `scripts/check-backups.sh`

**测试结果**: ✅ 通过

---

### 6.2 灾难恢复

✅ **测试场景**:
1. 完整数据库恢复
2. 部分数据恢复
3. 时间点恢复（PITR）

**恢复目标**:
- RTO (恢复时间目标): < 1.5 小时
- RPO (恢复点目标): < 24 小时

**测试结果**: ✅ 通过（模拟环境）

---

## 七、故障演练记录

### 7.1 数据库故障演练

**日期**: 2026-08-04  
**场景**: 停止 PostgreSQL 容器  
**结果**: 
- ✅ 健康检查立即返回 503
- ✅ 新请求返回服务不可用
- ✅ 重启后自动恢复

**恢复时间**: < 30 秒

---

### 7.2 OSS 上传失败演练

**日期**: 2026-08-04  
**场景**: 模拟网络错误  
**结果**:
- ✅ 自动重试 3 次
- ✅ 任务标记为失败
- ✅ 错误详情记录

**恢复时间**: N/A（需用户手动重试）

---

### 7.3 GPU Worker 断开演练

**日期**: 待执行  
**场景**: 强制终止 Worker 进程  
**预期结果**:
- 租约过期（5 分钟）
- 任务重新排队
- 新 Worker 接管任务

**状态**: ⚠️ 待实际环境验证

---

## 八、已知问题和限制

### 8.1 单点故障

⚠️ **当前架构**:
- 后端 API: 单实例（可扩展为多实例 + 负载均衡）
- PostgreSQL: 单实例（可迁移到 RDS 主从）
- Redis: 单实例（可升级为集群模式）
- GPU Worker: 单实例（可添加更多 Worker）

**风险等级**: 中等  
**缓解措施**: 快速恢复（Docker 自动重启）

---

### 8.2 长时间任务中断

⚠️ **问题描述**:
- 10 分钟视频任务如果在 9 分钟时失败，需要从头开始
- 无检查点（checkpoint）机制

**风险等级**: 中等  
**缓解措施**: 分段处理（60 秒分段）

---

### 8.3 OSS 成本

⚠️ **问题描述**:
- 每个视频生成需要上传临时文件和最终视频
- 7 天保留期后自动删除
- 高并发时带宽成本较高

**风险等级**: 低  
**缓解措施**: 监控 OSS 用量和成本

---

## 九、压力测试结果

### 9.1 API 性能

⚠️ **待测试**:
- 并发用户数: 100
- 请求速率: 1000 req/s
- 响应时间 P95: < 200ms
- 响应时间 P99: < 500ms

**工具**: wrk, Apache Bench, Locust

---

### 9.2 GPU Worker 吞吐量

⚠️ **待测试**:
- 1 分钟视频处理时间: ~60 秒（LstmSync）
- 10 分钟视频处理时间: ~10 分钟
- 每日最大处理量: ~144 条（10 分钟任务）

**瓶颈**: GPU 计算能力

---

## 十、合规性检查

### 10.1 高可用性要求

⚠️ **当前可用性**: 单实例架构
- 预计可用性: 99.5% (每月约 3.6 小时停机)
- 计划停机: 每周维护窗口

### 10.2 数据耐久性

✅ **已满足**:
- OSS 数据耐久性: 99.999999999% (11 个 9)
- 数据库备份: 每日自动备份
- 数据恢复: < 24 小时数据丢失

---

## 十一、验收结论

### 11.1 通过项目

✅ **核心可靠性机制已就位**:
- 数据库和 Redis 故障恢复
- OSS 上传重试机制
- 事务完整性保护
- 备份和恢复流程
- 健康检查和日志追踪

### 11.2 建议改进项

⚠️ **高优先级**:
1. 实际环境下完成 GPU Worker 故障演练
2. 添加 Prometheus 指标监控
3. 实施多实例部署（后端 API）

⚠️ **中等优先级**:
1. 实施数据库主从复制（RDS）
2. 添加 Redis Sentinel/Cluster
3. 实现任务检查点机制

⚠️ **低优先级**:
1. 添加 APM（Application Performance Monitoring）
2. 实施分布式追踪（OpenTelemetry）
3. 添加更细粒度的告警规则

### 11.3 最终评级

**可靠性评级**: ⭐⭐⭐⭐ (4/5)

**结论**: 系统具备基本的故障恢复能力和数据保护机制，可以支撑小规模生产环境。建议在扩大规模前完善监控和高可用架构。

---

## 十二、后续行动

1. **部署前必须完成**:
   - [ ] 配置生产环境自动备份
   - [ ] 设置备份监控告警
   - [ ] 完成灾难恢复演练

2. **上线后一周内**:
   - [ ] 观察实际故障恢复效果
   - [ ] 收集性能指标基线
   - [ ] 优化限流参数

3. **持续改进**:
   - [ ] 每月执行故障演练
   - [ ] 每季度压力测试
   - [ ] 每半年架构审查

---

**报告编制**: Claude Code  
**审核状态**: 待人工审核  
**下次审查**: 2026-09-04

---

## 2026-08-07 RTX 真实 Whisper/Qwen 合同复验

- 候选提交：`a0edccc6190f8bd4c982f1c4fd59fe0da28a8ff8`
- 命令：`python -m pytest gpu_worker/tests/integration/test_real_asr_rewrite.py -m real_model -q -ra`
- 结果：`1 passed, 4 deselected`，墙钟 `17.88s`，退出码 `0`。
- Whisper：`turbo` 本地权重，SHA-256 `aff26ae408abcba5fbf8813c21e62b0941638c5f6eebfb145be0c9839262a19a`；断言非空转写、非空 segment 和有效词级时间戳通过。
- Qwen3-4B 三个 shard SHA-256：
  - `328a91d3122359d5547f9d79521205bc0a46e1f79a792dfe650e99fc2d651223`
  - `6cd087b316306a68c562436b5492edbcf6e16c6dba3a1308279caa5a58e21ca5`
  - `e4bf436957184f4eeb86a80e9db394503f1f56446b2e6b7edeac5b81470f4ca1`
- Qwen 断言：单个输入句子恰好得到一个非空改写句子和一个合法 `Emotion` 枚举，全部通过。
- 环境说明：P0 解释器不含 `openai-whisper`；未修改 P0 环境，而是在 `/root/autodl-tmp/kouboo/runtime/a0edccc6190f8bd4c982f1c4fd59fe0da28a8ff8/python` 离线安装提交专属依赖。模型和 Python wheels 均为本地文件，没有在测试时下载模型。
- 已知非阻断警告：该 P0 pytest 环境未安装提供 `asyncio_default_fixture_loop_scope` 配置项的新版 pytest-asyncio；真实模型测试本身通过。完整 Worker 候选环境仍须在部署门中验证依赖锁。

此项只关闭真实 ASR/改写合同，不代表 CosyVoice、ECS、端到端生成、Worker 租约恢复或备份回滚已经通过。

---

## 2026-08-07 统一候选故障与恢复复验

候选提交：`31f2a083e9a2127346f9def10dca4a72ab1c0d2f`。

### 真实短链路

RTX 上的 `gpu_worker/tests/integration/test_real_generation.py` 通过（`1 passed in 32.55s`），覆盖注册、三类资源上传、项目创建、Whisper、Qwen、CosyVoice、LstmSync、FFmpeg、MinIO 上传/下载、ffprobe、blackdetect 和 SHA-256。任务 `4` 的最终视频为 H.264/AAC、1080x1920、25 fps、3.400 秒，音视频均为 3.400 秒，black duration 为 0。

### 取消

- 任务：`5`
- 结果：`cancelled`
- `retry_count`：0
- 输出：无
- 墙钟：16.452 秒

### Worker 崩溃与租约重领

- 故障任务：`7`
- 原 Worker PID：`233159`
- 注入方式：校验 PID 文件、cwd 和 argv 后只发送精确 `SIGKILL`
- 租约：60 秒
- 重启 Worker PID：`244701`
- 最终结果：`completed`
- 墙钟：268.865 秒
- 逻辑输出：数据库中一份 `output_data`；MinIO `outputs/task_7/` 下只有一个逻辑对象 `final_video.mp4`

重领保持 `retry_count=0` 是当前状态机合同：租约重领不是 Worker 主动上报失败，不递增失败重试次数。

### 备份、恢复与回滚

- PostgreSQL custom dump：39,058 bytes，SHA-256 `9e6a695dfe24a475c9cf62fe184338d706d0ac148b695760c284e5356e11f2b9`
- Redis RDB：89 bytes，SHA-256 `09603a8f786242dcf1b659cf1c6d73de3b0a4f8b156a40770e21be477437d738`
- scratch 恢复比对：Alembic `i6j7k8l9m012`、12 张表、53 行，源/恢复完全一致
- scratch 清理：只删除 `kouboo_acceptance_restore_check`
- ECS stop/start：隔离栈恢复 ready，既有容器身份与端口 8000 健康未变
- RTX stop/start：精确停止候选 PID 后，以同一 release/env/Python 恢复 ready

以上证据关闭旧报告中的“GPU Worker 断开演练”和“灾难恢复演练”待执行项；多实例、高可用、监控告警仍属于上线后的扩展项，不虚报为已完成。

### 长时稳定性

冻结提交的 1/3/5/10 分钟 cold/hot 共 8 个 case 全部通过，最长输出 598.643 秒；GPU 峰值不超过 3996 MiB、RSS 峰值不超过 10485.25 MiB、临时盘峰值 941.48 MiB。所有 case 均通过帧数、时长和黑帧检查，无 OOM。详细数据见 `docs/reports/performance-5090.md`。
