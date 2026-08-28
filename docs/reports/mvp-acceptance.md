# Kouboo MVP 验收入口

## 当前状态（2026-08-09）

- 后端/GPU 统一部署候选：`b8c59d83ec0f25a9276c74f4c56908767f0df411`（应用运行源码基线 `ee8274ca`）
- 正式 API：`https://api.huameiwenhua.cn`
- 后端技术内测：**PASS**
- 完整商业 MVP：**BLOCKED**
- Flutter：按用户要求冻结，不在本轮验收范围

## 后端/GPU 闸门

| 闸门 | 结果 | 证据摘要 |
|---|---|---|
| RTX 性能矩阵 | PASS | 1/3/5/10 分钟 cold/hot 8/8；最长 598.643 秒，无 OOM、黑帧和时长合同失败 |
| 正式 HTTPS E2E | PASS | 当前候选 3/3；Whisper→Qwen→CosyVoice→LstmSync→FFmpeg→OSS 完整链路 |
| 取消与租约恢复 | PASS | 正式任务 `3` 取消无输出；任务 `4` 在 Worker 崩溃、租约过期后恢复完成 |
| ECS 与数据保护 | PASS | 正式 TLS、PostgreSQL/Redis ready；自动备份、scratch restore、回滚元数据齐全 |
| 抖音导入 | PASS | 固定 50 样本 50/50；当前候选未改导入模块 |
| 最终自动化 | PASS | Backend 324；GPU 317 passed/120 skipped；deployment 29；mypy/compileall/diff check 通过 |
| 清晰普通话 CER | BLOCKED | 缺合格音频与人工逐字稿；现有验收 MP3 损坏且标签不匹配 |
| 商业许可归档 | BLOCKED | LstmSync 授权原件的内部位置、SHA-256 和授权范围尚未登记 |
| 三端 App | OUT OF SCOPE | Flutter 在后端完成前冻结；不能据此声明 APK/IPA/HAP 最终 MVP 通过 |

## 发布判定

后端生产环境已经上线并可进行受控技术内测。完整商业 MVP 仍不得标为完成；必须先关闭 CER 和商业授权归档两个阻塞项，之后再单独恢复 Flutter 方案与三端验收。

详细证据见 `docs/reports/backend-acceptance.md`、`docs/reports/reliability-acceptance.md`、`docs/reports/performance-5090.md` 和 `docs/reports/douyin-import-rate.md`。
