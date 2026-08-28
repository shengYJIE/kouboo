# Kouboo 手机端人物/声音真实 E2E 验收

验收日期：2026-08-12（Asia/Shanghai）
隔离候选基线：`cbc22df6b86f95f68400df711e5a609be4b03aa3`
范围：隔离 ECS `18080`、RTX 5090 候选 Worker、Android 真机；未切换正式域名、80/443 或生产入口。

## 结论

真实链路已跑通：Android 登录状态恢复 → 抖音导入/Whisper → Qwen3-4B 改写 → 数字人和声音资源质检 → CosyVoice → LstmSync → FFmpeg → OSS/MinIO 成片 → 真机播放。Project 26 的远程重开缺口已在 Flutter 候选差异中修复并通过自动化测试，尚未合并或推送。

## 环境与标识

- Android：OnePlus PHK110，Android 16 / API 36，包名 `cn.huameiwenhua.kouboo`。
- ECS 隔离后端镜像：`kouboo-acceptance-backend:cbc22df6b86f95f68400df711e5a609be4b03aa3`，`/health/ready` 返回 database/redis ready。
- RTX 候选 release：`/root/autodl-tmp/kouboo/releases/cbc22df6b86f95f68400df711e5a609be4b03aa3`，验收时 PID `891924`。
- Project：26，owner user 28，最终 config version 6，output Asset 66。
- Task：34，VIDEO_GENERATION，Avatar 64，Voice 65。

## 资源与故障证据

- Asset 62：上传后停留 processing，未作为本次生成输入。
- Asset 63：人物质检失败，错误码 `PREPARATION_FAILED`。
- Asset 64：人物质检 ready，预览图 `users/28/assets/previews/64.jpg`。
- Asset 65：声音质检 ready，13.267 秒、22050 Hz、单声道、无削波/噪声/静音/多人，SNR 35.06 dB；生成请求使用资源上的真实 reference text。
- `7477b64` 修复 Worker 完成回传前 NumPy 等模型输出的 JSON 序列化。
- `cbc22df` 修复 transcript-only 项目在已有 ready voice 时的生成契约。

## Task 34

- created：2026-08-12 05:18:49.834188 UTC
- started：2026-08-12 05:18:50.166488 UTC
- completed：2026-08-12 05:28:40.588656 UTC
- 从 started 到 completed：590.422 秒（约 9 分 50 秒）
- 结果：COMPLETED，100%，13 个句子，成片时长 126160 ms。
- 成片对象：`outputs/task_34/final_video.mp4`
- 成片大小：41,411,859 字节
- Output Asset：66，role output，status ready。

## 独立媒体与真机验证

- 本地验收副本：`D:\AI-Agent-Workspaces\kouboo\acceptance\task-34\final_video.mp4`
- SHA-256：`e439d02e3232acbc7ee2817219705287f9cf7173f3f4415995872d4227ff116c`
- ffprobe：MP4；H.264 High，1080×1920，YUV420P，25 fps；AAC-LC，16000 Hz，单声道；126.160 秒。
- 真机自动进入“成品预览”；点击播放器后 ExoPlayer 初始化视频/音频解码器，AudioTrack 开始输出，画面可见人物口型与中文字幕。
- RTX 日志显示输出 validation passed、对象上传完成、Task 34 completed。
- RTX `workspace/task_34` 已删除；运行目录未发现 `douyin-*` 或目标视频 ID临时文件。

## Flutter 项目重开修复

- 项目摘要保留 ID，项目卡点击通过 `GET /projects/{id}` 获取新鲜详情。
- 只恢复当前 owner-scoped 资源库中 role 正确且 ready 的人物/声音；声音 reference text以 Asset 为准。
- schema 缺失、类型错误或不等于整数 1 时原子拒绝，不覆盖当前草稿。
- 资源和来源引用只接受严格正整数，带小数的损坏 ID不会截断后误绑定合法资源。
- 打开另一个项目时清理旧 rewrite/generation，并从默认 draft/production 构造，避免继承上一个项目的可选状态。
- 恢复后的字幕开关与持久化的 `subtitle.enabled` 保持一致；同时清理旧 extraction/compliance 状态。
- 恢复 `projectId` 与 `configVersion`，下一次保存使用 `PATCH /projects/26` 并携带版本 5；未知配置字段保留。
- 项目详情请求进行中重复打开被静默忽略，只派发一个 GET且不显示虚假失败提示。
- 本次边界是当前已持久化的核心成片配置；现有 writer 尚未持久化 cover/production，因此不宣称这两项可跨重启 round-trip。

## 新鲜回归证据

- Flutter：`flutter test --no-pub`，168 passed。
- Flutter 定向：remote coordinator 26 passed；module pages 14 passed。
- Flutter analyze：`flutter analyze --no-pub --no-fatal-infos` 退出 0，无 error/warning；545 条 info。
- Backend：`python -m pytest tests -q -ra -p no:cacheprovider`，退出 0，全量通过。
- GPU：`PYTHONPATH='.;gpu_worker;backend' python -m pytest gpu_worker/tests -q -ra -m "not real_model" -p no:cacheprovider`，358 passed、117 skipped、3 deselected。
- GPU skip 原因是本机缺 CUDA、Whisper、FFmpeg、OpenCV、librosa 等；真实 RTX 的 CosyVoice/LstmSync/FFmpeg 已由 Task 34 覆盖。
- 部署契约：31 passed。
- `git diff --check`：通过。
- 独立只读复核发现的问题均已关闭：字幕 UI 状态不一致、fractional ID 截断误绑定及非法 source ID 回写、嵌套未知配置丢失、切项目残留生成 Timer，以及双击时虚假失败提示；修复后定向 40/40 和 Flutter 全量 168/168 通过。

## Android release

- 构建入口：`https://api.huameiwenhua.cn`
- APK：`mobile/build/app/outputs/flutter-apk/app-release.apk`
- APK SHA-256：`C3E63A3A890178E4691D13C15DDFEC969608AAA4D0C1AE76BD4F59401DCCF075`
- apksigner：v2 verifies，1 个 signer，RSA 4096。
- 证书 SHA-256：`bf985c5ef483e8557d0e8ca2ff7a7201abbc8f0aeb10099c24c8a44ff10b25d9`，与历史正式 APK 一致。
- 本地 ignored `key.properties` 的 alias 已从错误的 `kouboo-release` 修正为 JKS 实际 alias `kouboo`；密钥、密码和配置文件均未提交或输出。

## 未越界与遗留项

- 未切换正式域名、80/443 或生产入口；正式绿色 ECS 后端保持运行。
- ECS 隔离数据库、Redis、MinIO 和容器保留，未删除。
- 两份预先存在的 Flutter Windows 自动生成文件改动不属于本候选提交。
- Flutter/插件有未来 Kotlin built-in 迁移警告和既有 lint info，当前不阻断构建。
- RTX 候选 PID `891924` 已停止；原正式 release `87f9639d5130d5523ca0d9dab37fdd98b4a7936d` 已恢复为 PID `901768`，健康检查 ready 且能力列表完整。
- 验收 tunnel 已停止，本机 `28080/19000` 监听已清理，ADB reverse 为空，stay-awake 已关闭。
- 经单独批准后，设备原 debug 包已卸载并成功安装正式 release APK；随后以相同正式签名覆盖安装正确 API 构建。真机直连 `/health/ready` 返回 200，App 加载出服务端项目列表，且无 ADB reverse、崩溃或网络错误。
