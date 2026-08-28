# 标题与动态字幕预览本地验收记录

> 日期：2026-08-19
> 候选功能代码 HEAD：`90bba4deb2f2ca85c904ab79f482f0624dde0d0b`
> 分支：`codex/title-subtitle-customization`

## 本地质量闸门

- 格式化：`dart format` 检查 7 个受影响文件，`0 changed`，exit 0。
- 定向测试：`flutter test --no-pub test/prototype/prototype_state_test.dart test/prototype/prototype_text_style_page_test.dart test/prototype/prototype_text_previews_test.dart`，41 passed，exit 0。
- 锁定能力回归：`flutter test --no-pub test/auth test/imports test/assets test/projects test/prototype`，231 passed，exit 0。
- 静态分析：`flutter analyze --no-fatal-infos --no-pub`，exit 0；无 error 或 warning，仓库现有 556 条 info 级 lint 债务。本候选新增的两条 trailing-comma info 已修正；受影响文件仅剩 10 条不在本次 diff 行上的既有 info。

## TDD 证据摘要

- `refreshRemoteAsset replaces only the requested asset`：RED 因方法未定义而编译失败；GREEN 后状态测试 19/19 通过。
- `editor uses selected avatar thumbnail instead of project cover`：RED 显示了旧项目封面；GREEN 后只使用当前 `avatarId` 对应首帧。
- 首帧缺失、一次刷新和旧异步结果测试：RED 因缺少回调/状态机而编译失败；GREEN 后页面测试 8/8 通过。
- `color controls expose twelve presets and custom picker`：RED 因共享控件与 12 色表未定义；GREEN 后颜色与页面测试 14/14 通过。
- `six template cards share the main preview image provider`：RED 只有 1 个预览；GREEN 后主预览加 6 张卡共 7 个预览，并共享同一 `ImageProvider`。
- `cover title scales final pixels against 1080 width`：RED 实际 12px，期望 8px；GREEN 后按 1080 宽度换算。
- `cover title reclamps after its font size grows`：RED 标题右边超出 5% 安全区；GREEN 后字体或文字变化会在下一帧重新收敛。

## Release APK 闸门

```text
flutter build apk --release --no-pub --dart-define=API_BASE_URL=https://huameiwenhua.cn/api/v1
exit 0
Built build/app/outputs/flutter-apk/app-release.apk
```

构建时仅向独立 worktree 提供了已忽略的临时签名指针，没有输出任何凭据；构建完成后该临时 hardlink 已删除。`apksigner verify --verbose --print-certs` 验证通过，APK 使用 v2 签名，单一签名者，RSA 4096。

- Candidate APK: `D:\kouboo\.worktrees\title-subtitle-customization\mobile\build\app\outputs\flutter-apk\app-release.apk`
- APK bytes: `91,334,403`
- APK SHA-256: `46418618174C6C3C7BB5337D4F2E3E720E55C2E5BE8E7B956F35B2CCAFEF3CD0`
- Signing certificate SHA-256: `bf985c5ef483e8557d0e8ca2ff7a7201abbc8f0aeb10099c24c8a44ff10b25d9`
- Temporary signing pointer removed: yes
- Android data cleared: no
- Android installation: not performed
- Production deployment: not performed
- Database migration: not performed
- ECS/RTX production configuration changed: no

## ECS acceptance 隔离闸门

- Unified candidate: `da4eece593cd4715f402c55eaed178bd2ff417c2`
- Release archive SHA-256: `d0c82c6cd38ddb39b931d23243c0db134641d8e2f2f5d810cf543bd1ee715755`
- Previous acceptance release: `7299160c54f34b99d2184d050298e6bdf0e7eec6`
- Candidate backend image: `kouboo-acceptance-backend:da4eece593cd4715f402c55eaed178bd2ff417c2`
- `/health/live`: passed
- `/health/ready`: database and Redis ready
- Alembic version: `m0n1o2p3q456`
- Authentication, asset listing and project listing: passed
- Project save contract: project `88` saved `simple_fade`, then patched cover `title_y` to `0.72` and read it back at config version 2
- Candidate was stopped after the gate; acceptance release `7299160...` was restored and its backend/Caddy/PostgreSQL/Redis/MinIO health rechecked
- Production database, Caddy, domain and public API were not modified

## RTX 隔离 Worker 与真实媒体闸门

- Candidate release: `/root/autodl-tmp/kouboo/releases/da4eece593cd4715f402c55eaed178bd2ff417c2`
- Candidate runtime: `/root/autodl-tmp/kouboo/runtime/gpu-worker-da4eece-acceptance`
- Candidate PID during acceptance: `579378`
- Candidate health port: `18001`
- Registration ID: `kouboo-acceptance-da4eece`
- Health, registration and real claim: passed; the Worker claimed the fixed-input generation queue
- Original production Worker before the gate: release `210bd5605317357ff848b4e70d30b6e78c74b4da`, PID `566629`, Python `/root/autodl-tmp/kouboo/envs/p0/bin/python3.11`, runtime `/root/autodl-tmp/kouboo/runtime/gpu-worker-210bd56-production`
- Only TERM was used. After acceptance, the candidate was stopped and the original release was restored as PID `615114`; health port `8001` returned `ready: true`

| Template | Project | Task | Output asset | Main object | Preview object | SHA-256 |
| --- | ---: | ---: | ---: | --- | --- | --- |
| `simple_fade` | 89 | 216 | 244 | `outputs/task_216/final_video.mp4` | `outputs/task_216/preview.jpg` | `F601B18540319FEF74296FA632107320D67DE172B2A88AEA48C1970DE9AD5A03` |
| `yellow_bounce` | 90 | 217 | 245 | `outputs/task_217/final_video.mp4` | `outputs/task_217/preview.jpg` | `A632E3DBDE957AEF0D36CEA7B0135D03C990FFE79F709C3D07D43E7C39323A28` |
| `serif_rise` | 91 | 218 | 246 | `outputs/task_218/final_video.mp4` | `outputs/task_218/preview.jpg` | `8C8B6CF6FA4C593F9E0B0452F2E434AC1DA175685AB3A6756B4C0284CDFFA414` |
| `red_zoom` | 92 | 219 | 247 | `outputs/task_219/final_video.mp4` | `outputs/task_219/preview.jpg` | `1418548ED656D69AAB55546EF265EDBAA0E437D66E15375E03D0FAF8F62A09DF` |
| `cyan_slide` | 93 | 220 | 248 | `outputs/task_220/final_video.mp4` | `outputs/task_220/preview.jpg` | `6532B7462DC11FFEDD152A6D67287AE597120A51302D30620751B859D9318393` |
| `gold_float` | 94 | 221 | 249 | `outputs/task_221/final_video.mp4` | `outputs/task_221/preview.jpg` | `230D92C89422A31CFDF277BCEDA971552916738766B52C37804CA854BB412B3E` |

All six outputs passed:

- terminal state `completed`, output asset `ready`, main object, preview object, cover URL and project preview URL present;
- `1080x1920`, `25/1 fps`, `4.000000 s`, exactly `100` decoded video frames;
- audio duration `4.000000 s`, so A/V difference is `0 ms`;
- full `ffmpeg -v error -i <file> -f null -` decode succeeded;
- punctuation-segmented captions stayed on one line inside the frame;
- frame sheets at `0.04/0.16/0.52/3.92 s` visibly confirmed fade, bounce, rise, zoom, slide and float whole-line motion, with no per-character highlight;
- Noto Sans SC, Noto Serif SC, ZCOOL QingKe HuangYou and Ma Shan Zheng rendered Chinese glyphs without tofu.

Local evidence directory: `C:\Users\syj\AppData\Local\Temp\kouboo-da4eece-media`.

## 后续硬闸门

1. Android 当前未出现在 `adb devices -l`；恢复 USB/调试授权后覆盖安装 APK，不清除用户数据。
2. 真机完成“编辑→生成→封面刷新→播放→保存到相册”以及锁定能力快速回归。
3. 用户亲自确认前不得修改 `docs/acceptance/memory.yaml`；本记录也不授权生产入口或正式 Worker 切换。
