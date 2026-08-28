# Kouboo 商业生成队列 T12 生产候选报告

日期：2026-08-17

分支：`codex/commercial-generation-queue-integration`

候选提交：`994de60f7b339dd13de6c515174f7a56558a3028`

## 1. 结论

本轮已关闭移动端前后台瞬时断网误判、成品播放触发完整下载、项目即时置顶、独立保存到相册，以及单个真实成品的 OSS/媒体质量闸门。

当前状态是：**移动端 T12 修复和单成品真机 E2E 通过，但统一商业上线候选尚未完成，禁止据此切换生产。**

直接阻塞点：

1. 公开生产 API 仍运行旧 `digital-human-commercial` 栈，OpenAPI 不含商业队列字段；隔离 acceptance 才包含这些字段。
2. RTX 正式 Worker 仍是 `8cce195117f4f1ee797b92004a0485983853d4f1`、batch 16，不是 `994de60...` 统一候选。
3. 现有 batch 16/24/32 文件是显存采样，不足以证明三轮完整 A/B 和约 2 分钟固定输入五轮热态 P50/P95。
4. 尚无可审计的 10 账号真实并发、全局 20/单账号 2、10 个连续任务、故障注入与资源泄漏验收结果。
5. acceptance 数据库已在目标 revision，但本轮没有重新执行 upgrade → downgrade → upgrade 往返。
6. 按用户要求本轮未调用外部 Agent，因此只有主代理复核，没有新的独立审查人签收。

## 2. 候选组成

基线：`b8617ddff7614f1b860062854bfc81a9c78d3ff2`

候选新增提交按顺序如下：

1. `dc2b8d9a0b99fae7ed29c7a6aeb0ac9c5ec0d6eb` — 商业生成队列性能设计
2. `9edb6131c2ffffc9facd3bff94d75680edefae71` — 商业生成队列实施计划
3. `2057071f0fd18e562c236120aa3034cd1750be95` — 生成队列数据与 API 契约
4. `8ad618924e3d6a31f0a7d2060ca35ab06eaa8675` — 原子准入和容量控制
5. `b9628865a4233440df9b6e46cf493882a75c76b0` — FIFO 与一次安全重试
6. `fecda2a8a356ede4b220ea2e00e161540673aeea` — Worker 真实阶段和可重试性
7. `9739984b4450ecfed834aec232bc961c518caae7` — Flutter 队列和阶段展示
8. `17f9d790ea4aae2092e55d018d6c0d95b735bdf4` — 队列健康运维报告
9. `e5aade3ef0a67b2cdea905abbc47f4a5f6fec0b5` — LstmSync batch 16/24/32 可测
10. `fa17c01317df1fca7080a26a3e62c46360ff8e61` — 租约故障测试修正
11. `d4f20fe5378b24d4354c78cff692734cac70e775` — acceptance 端口预检
12. `c29856eef7900f65f1a9705c4661696d26d010cc` — Worker 配置健康端口探测
13. `5d0e40c578ab4bf953b350cb4019529172080262` — Worker 端口状态输出
14. `2095df5fdedd9772dfd037bf6e23141e749bda6b` — 任务间释放 CUDA cache
15. `76d84b311952c1f499e23e9548ffd4143241c110` — 瞬时网络错误不中止轮询
16. `6c5cc7dc999aeb5246eb11089fe79b56d1619dff` — 成品网络流播放与保存分离
17. `994de60f7b339dd13de6c515174f7a56558a3028` — 播放回归测试计数器类型修正

相对基线的已提交差异：49 个文件，4,850 行新增，176 行删除。

## 3. 自动化、构建与制品

| 项目 | 结果 | 证据 |
|---|---|---|
| Backend 自动化 | PASS/PARTIAL | 463 passed、5 skipped；5 个 skip 均为缺少 `TEST_DATABASE_URL` 的真实 PostgreSQL 队列用例 |
| GPU Worker 自动化 | PASS | 452 passed、121 skipped；skip 为 Windows 开发机无真实模型/GPU 的条件用例 |
| Flutter 静态检查 | PASS | `flutter analyze --no-fatal-infos`：exit 0；无 analyzer error/warning，保留 549 条既有 info lint |
| Flutter 自动化 | PASS | `flutter test`：216/216 passed |
| 瞬时断网轮询回归 | PASS | 单次 Dio 连接错误后继续 processing，第三次轮询得到 completed |
| 播放/保存分离回归 | PASS | 播放调用 preview URL 1 次，完整下载 0 次 |
| release APK 构建 | PASS | application ID `cn.huameiwenhua.kouboo`，版本 `0.1.0 (1)`，APK Signature v2 有效 |
| 覆盖安装 | PASS | `adb install -r` 返回 `Success`，未清除 App 数据 |

制品：

- APK：`mobile/build/app/outputs/flutter-apk/app-release.apk`
  - 大小：56,782,452 bytes
  - SHA-256：`35120A62A62788CA9DE3F6D4319A2F25A8D694F498BCC4057098837719DF6A7B`
- GPU slim archive：`D:\AI-Agent-Workspaces\kouboo\artifacts\t12-994de60\994de60f7b339dd13de6c515174f7a56558a3028.gpu.slim.tar.gz`
  - 大小：961,250 bytes
  - SHA-256：`E1EA34AF12A8AF7B0CDFCD8C41B1C4B9047BD2C029FC230C21C8DED01D67B70C`
  - 已验证可完整列目录，且按既有部署规则排除 `author_package/checkpoints.zip`

## 4. ECS acceptance 与公开生产 API

### 4.1 Acceptance

| 检查 | 结果 |
|---|---|
| `kouboo-acceptance-backend` 容器 | `healthy` |
| 正确健康端点 | 容器内 `GET /health/ready` 返回 200 |
| Alembic revision | `n1o2p3q4r567` |
| `TaskResponse.queue_position` | 存在 |
| `TaskResponse.ahead_count` | 存在 |
| `TaskResponse.estimated_wait_seconds` | 存在 |
| `TaskResponse.stage` | 存在 |
| `TaskResponse.stage_progress` | 存在 |
| `TaskResponse.max_retries` | 存在 |

上一次将 `/health` 的 404 当作失败是检查路径错误。容器自身 Healthcheck 明确使用 `/health/ready`，本轮按该真实契约复核为 200。

### 4.2 公开生产

公开 `GET /health/ready` 返回 200，但公开 OpenAPI 中上述六个商业队列字段全部缺失。当前公开 API 容器仍是：

`digital-human-commercial/api:release-20260724-mobile-ai-script-26af43f`

因此只能证明隔离 acceptance 合同成立，不能证明商业队列后端已经上线。

旧 `kouboo-green-backend` 当前处于 restarting；它使用旧镜像 `5f22f6b...`，不属于本次 acceptance 容器，本轮未修改。

## 5. RTX 当前事实与性能证据边界

正式 Worker 当前保持：

- commit：`8cce195117f4f1ee797b92004a0485983853d4f1`
- PID：`127849`
- Python：`/root/autodl-tmp/kouboo/envs/p0/bin/python3.11`
- health port：`8001`
- batch：`16`
- health：`ready=true`，当前无任务
- capabilities：`asr/avatar/lipsync/render/rewrite/tts/video_generation`

显存采样：

| batch | 采样数 | 峰值已用显存 | 最小空闲显存 | 2 GiB 门槛 |
|---:|---:|---:|---:|---|
| 16 | 1,274 | 24,269 MiB | 7,842 MiB | PASS |
| 24 | 1,314 | 24,163 MiB | 7,948 MiB | PASS |
| 32 | 684 | 29,299 MiB | 2,812 MiB | PASS，但余量最窄 |

这些 CSV 证明采样期间没有跌破 2 GiB 显存余量，但不含可审计的每轮任务起止、输入时长、输出时长和实时系数，因此不能据此宣称：

- 三个 batch 各三轮完整 A/B 已通过；
- 最快合格 batch 已选出；
- 五轮热态 P50 ≤ 2.5、P95 ≤ 3.0。

在这些证据补齐前，继续保持生产 batch 16 是风险最低的选择。

## 6. Android 真机 E2E

设备：PHK110，ADB ID `77820727`。

任务 170 的真机结果：

| 场景 | 结果 |
|---|---|
| 完成后项目列表即时刷新 | PASS |
| 最新成品位于双列项目页左上首位 | PASS |
| 点击项目进入成品预览 | PASS |
| 点击播放使用网络流，不写入相册 | PASS |
| 播放 8 秒内显示真实视频帧 | PASS |
| 播放时保存按钮保持“保存到设备” | PASS |
| 单独点击保存后写入系统相册 | PASS |
| 新文件位于 `Movies/Kouboo/` | PASS |

MediaStore 视频数在播放前后保持 113；单独保存后由 113 增至 114。保存文件大小 150,704,206 bytes，系统识别时长 389,440 ms。

重要边界：任务 170 由当前生产旧 API 与 RTX `8cce195...` 完成，用于证明移动端修复和既有生产媒体链路；它不是 `994de60...` 统一 Backend/Worker 的 E2E 证明。

真机证据目录：

`D:\AI-Agent-Workspaces\kouboo\worktrees\artifacts\t12-2095df5`

关键证据：`projects-after-complete.png`、`result-open.png`、`result-streaming-fixed.png`、`task170-contact-sheet.jpg`。

## 7. 任务 170 OSS、媒体与耗时

OSS HEAD：

- `outputs/task_170/final_video.mp4`：150,704,206 bytes，`video/mp4`
- `outputs/task_170/preview.jpg`：40,804 bytes，`image/jpeg`

未在报告中记录 ETag、凭证或完整预签名 URL。

媒体探测：

| 指标 | 结果 |
|---|---:|
| 分辨率 | 1080×1920 |
| 帧率 | 25 fps |
| 视频时长 | 389.44 s |
| 音频时长 | 389.44 s |
| 实际帧数 / 目标帧数 | 9,736 / 9,736 |
| A/V 结束偏差 | 0 ms |
| FFmpeg `-xerror` 完整解码 | PASS |

抽帧确认前段为数字人口播和单行字幕，约 12–15 秒切入全屏素材，素材区无数字人口播字幕。素材源画面本身较黑，不等于未插入。

任务耗时：

| 阶段 | 耗时 |
|---|---:|
| asset_download | 2,654 ms |
| tts | 207,840 ms |
| whisper_validation | 14,744 ms |
| storyboard | 57 ms |
| lstmsync | 952,794 ms |
| captions | 69,660 ms |
| finalize_validate | 113,487 ms |
| oss_upload | 12,899 ms |

任务从 claim 到 completed 约 24 分钟；主要瓶颈是 LstmSync，其次为 TTS 和终稿校验。该长输入不满足“约 2 分钟固定输入五轮热态”性能样本定义，不能纳入 P50/P95 SLA 结论。

## 8. 尚未完成的商业硬闸门

| 硬闸门 | 状态 | 缺失证据 |
|---|---|---|
| 真实 PostgreSQL 并发准入 | 未完成 | 10 账号、20 全局、单账号第 3 个拒绝、无超卖 |
| FIFO/幂等/取消/一次重试 | 部分完成 | 自动化已有覆盖；缺生产等价隔离环境的多账号真实时间序列 |
| 10 个连续短任务 | 未完成 | 无完整 claim/completed 顺序和资源首尾对比 |
| 三轮 batch A/B | 未完成 | 当前只有显存采样，缺每轮真实任务和媒体结果 |
| 五轮热态 P50/P95 | 未完成 | 缺五个同输入实时系数 |
| 故障注入 | 未完成 | TERM、Worker 恢复、OSS 临时失败、租约过期未形成本候选证据包 |
| 数据库迁移往返 | 部分完成 | current revision 正确；本轮未执行 downgrade/upgrade 往返 |
| 统一 Backend/Worker/Flutter E2E | 未完成 | 任务 170 使用旧生产 API 和 Worker `8cce195...` |
| 独立审查 | 未完成 | 本轮遵循“不调用外部 Agent”，仅主代理复核 |
| 生产切换 | 未执行 | 公开 API、数据库、Caddy、RTX 均未切换 |

## 9. 回滚事实与命令

以下命令仅记录，不在本轮执行。

### 9.1 ECS/API

生产未被本轮修改，当前回滚基线仍是：

```bash
cd /opt/digital-human/releases/release-20260724-mobile-ai-script-26af43f
docker compose -p digital-human-ecs -f compose.ecs.yaml up -d
```

若只需撤销隔离 acceptance 候选，不接触生产数据：

```bash
docker stop kouboo-acceptance-caddy kouboo-acceptance-backend
```

### 9.2 RTX Worker

回到当前正式 `8cce195...`：

```bash
bash /root/autodl-tmp/kouboo/releases/8cce195117f4f1ee797b92004a0485983853d4f1/scripts/start-gpu-worker.sh \
  --release /root/autodl-tmp/kouboo/releases/8cce195117f4f1ee797b92004a0485983853d4f1 \
  --env-file /root/autodl-tmp/kouboo/secrets/rtx-oss.env \
  --python /root/autodl-tmp/kouboo/envs/p0/bin/python \
  --runtime-dir /root/autodl-tmp/kouboo/runtime/gpu-worker-8cce195-production
```

停止任何候选时必须调用该候选 release 的 `stop-gpu-worker.sh` 并传入其独立 runtime，只允许 TERM，不使用 KILL、`pkill` 或 `killall`。

### 9.3 Android

已保留并验证 v2 签名的回滚 APK：

- 路径：`D:\AI-Agent-Workspaces\kouboo\artifacts\kouboo-4587c8f5-release.apk`
- SHA-256：`41F921FAA091D470585E4B3734CB023BBE8C59645676DAC080E508F4FFC281D8`

不清用户数据回滚：

```powershell
adb install -r D:\AI-Agent-Workspaces\kouboo\artifacts\kouboo-4587c8f5-release.apk
```

## 10. Git 与审查状态

候选代码提交完整，`git diff --check 2095df5..994de60` 无错误。

当前工作树仍有以下既有生成文件噪音，本轮未修改、未暂存、未删除：

```text
 M mobile/test/auth/auth_provider_test.mocks.dart
 M mobile/test/auth/auth_service_test.mocks.dart
 M mobile/test/core/api_client_test.mocks.dart
 M mobile/windows/flutter/generated_plugin_registrant.cc
 M mobile/windows/flutter/generated_plugin_registrant.h
 M mobile/windows/flutter/generated_plugins.cmake
?? mobile/ios/Flutter/
```

本候选相对基线的业务代码与文档变更已经由主代理检查；Backend、GPU Worker 和 Flutter 本机全量矩阵均已执行。Backend 的 5 个真实 PostgreSQL 用例与 Worker 的 121 个真实模型/GPU 条件用例仍按 skip 记录，不能视为对应远程硬闸门已通过。由于本轮禁止调用外部 Agent，不能把该复核描述为独立审查。

## 11. 下一硬闸门

要达到“商业上线候选完成”，必须在同一隔离候选上按顺序补齐：

1. acceptance 迁移 downgrade/upgrade 往返和真实 PostgreSQL 并发准入；
2. RTX 同输入 batch 16/24/32 各三轮，选择最快且显存合格的 batch；
3. 选定 batch 的约 2 分钟固定输入五轮热态 P50/P95；
4. 10 个账号/10 个连续短任务、FIFO、重试、故障注入和资源泄漏；
5. `994de60...` 统一 Backend/Worker/Flutter 的真实 E2E 与媒体硬闸门；
6. 独立审查或由用户明确豁免该门槛；
7. 上述全部通过后，再单独批准生产数据库、Caddy/API、RTX 和 Android 的统一切换。

在这些门槛关闭前，本报告不批准生产切换、主分支合并或推送。
