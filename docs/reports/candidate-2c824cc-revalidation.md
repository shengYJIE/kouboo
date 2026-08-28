# Candidate 2c824cc 后端/GPU 复核记录（2026-08-08）

## 候选身份

- 分支：`ai/release-candidate/codex`
- 提交：`2c824cc85712b3719ff0e7c646bb9efa1fc46f28`
- Git archive SHA-256：`7ED0C8132B8373EF874F4EDD1D4E3EE87C7F6C42268B4AFF2CE81313AFA425FE`
- Flutter：冻结，不纳入本轮后端验收

## Fresh 验证

| 闸门 | 结果 | 证据 |
|---|---|---|
| 后端自动化 | PASS | `cd backend; python -m pytest tests -q -p no:cacheprovider`，322 点通过 |
| GPU Worker 自动化 | PASS（候选环境） | `PYTHONPATH=<root>;<root>/gpu_worker;<root>/backend python -m pytest gpu_worker/tests -q -m "not real_model" -p no:cacheprovider`，310 passed / 117 skipped / 3 deselected |
| 部署契约 | PASS | `python -m pytest tests/deployment -q`，25 passed |
| 静态检查 | PASS | `mypy backend/app gpu_worker/worker`，95 个源文件无错误；`git diff --check` 通过 |
| ECS 隔离运行态 | PASS | 镜像 `kouboo-acceptance-backend:2c824cc85712b3719ff0e7c646bb9efa1fc46f28`，容器 `healthy`；live/ready HTTP 200；未切换 80/443 |
| RTX Worker 健康 | PASS | PID 423735，cwd 为 `/root/autodl-tmp/kouboo/releases/2c824cc85712b3719ff0e7c646bb9efa1fc46f28`；8001 返回 `ready=true` 与 `video_generation` |
| 真实 E2E | PASS | 任务 9 `COMPLETED/100%/retry=0`；Whisper→Qwen→CosyVoice→LstmSync→FFmpeg→MinIO 完整链路 |
| 最终媒体 | PASS | H.264/AAC，1080×1920，25fps，3.400s，1,049,945 bytes；SHA-256 `62a381bebdc0c8ec0c9581c71554f65f2d33f58b0c268d2f6e09accda2b175d3` |

## 仍未关闭的任务 28 闸门

1. 1/3/5/10 分钟 cold/hot 全流水线尚无 `2c824cc` 候选标签的原始 benchmark 归档；旧 31f2/f5d78 数值只能作为 GPU 代码未变化的参考。
2. Worker 重启租约恢复、取消、重复提交、MinIO 短故障和七天清理尚未以当前候选重新执行；旧报告为历史证据。
3. Douyin 50 样本 100% 结果的运行时间早于 2c824cc 且未记录源码归档 hash，不能作为严格候选 provenance。
4. 正式公网入口 80/443 未切换；这是批准的隔离部署边界，不是故障。

## 历史报告处理

`backend-acceptance.md`、`ecs-g6-acceptance.md`、`performance-5090.md`、`reliability-acceptance.md` 和 `douyin-import-rate.md` 中的旧候选记录仍保留，不能直接当作 2c824cc 证据。以本文件为当前候选复核入口，直到性能、可靠性和 Douyin provenance 补齐。

## 结论

后端代码、GPU Worker 候选运行态和真实短链路 E2E 已通过；任务 28 的性能、可靠性和 Douyin 严格候选 provenance 仍是剩余阻塞点。Flutter 不影响本报告，待后端闸门全部关闭后再处理。
