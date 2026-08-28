# Kouboo 封面标题与动态字幕候选验收记录

> 日期：2026-08-18
> 基线：`210bd5605317357ff848b4e70d30b6e78c74b4da`
> 产品实现范围：`ac395eb..351e705`
> 分支：`codex/title-subtitle-customization`
> 状态：本地质量、ECS/RTX 隔离验收和 Android 真机 E2E 硬闸门均已通过

## 1. 候选提交

1. `ac395eb` docs: specify cover title and dynamic subtitles
2. `b2cb55d` build: vendor licensed subtitle fonts
3. `21f0eeb` feat: validate project visual styles
4. `2428109` feat: verify bundled render fonts
5. `a20605c` feat: add trusted dynamic caption templates
6. `c3bbe53` feat: render whole-caption motion phases
7. `9f45e25` feat: publish styled project covers
8. `436609b` feat: persist cover and subtitle styles
9. `c5e8d6e` feat: add text style preview controls
10. `d6a6005` feat: complete cover and subtitle editors
11. `270c839` fix: keep dynamic previews aligned with templates
12. `351e705` chore: close worker type gate

未执行 merge、push、rebase、数据库迁移、ECS/RTX 部署或正式入口切换。

## 2. 已实现契约

- 封面标题只写入项目 JPEG 预览图，不烧录到最终 MP4。
- 项目名称与封面标题在客户端和 Backend 边界保持一致。
- 封面标题支持 4 款打包中文字体、24–120 字号、ARGB 颜色和 9:16 预览内拖动定位。
- 字幕支持 6 个整条出现/消失的动态模板；不包含逐字变色或逐字高亮。
- 3 个旧字幕模板 ID 保持原值和静态语义，普通保存不会自动升级。
- 字幕继续保持单行、标点切分、顶部/居中/底部位置和 56–96 可读字号范围。
- 未知模板、未打包字体、非法颜色、字号、坐标和 Worker-owned ASS 字段在 Backend 边界被拒绝。
- Worker 启动时校验字体清单、许可证文件和 SHA-256；新字体不得静默回退系统字体。
- 生成完成后 Flutter 主动刷新一次项目列表，使新的 `cover_url` 无需重启 App 即可显示。
- 未修改队列、TTS、LstmSync、全屏素材、播放、保存到相册和账号链路的业务算法。

## 3. 字体来源和完整性

Google Fonts 固定提交：

```text
e1118da94a8cb00cf6d06cdac9ef13eb1e5c6ab7
```

| 字体 | SHA-256 |
| --- | --- |
| Noto Sans SC | `a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da` |
| Noto Serif SC | `050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9` |
| ZCOOL QingKe HuangYou | `54f0c0df4308cd74cd0f2fd3494ae054dbc4a1fd6fa7d71f4807eb4cdd8b4136` |
| Ma Shan Zheng | `6d2546bb189c732a8ca29af9e22457b152387d158aa459e4ac2ce1e51788b7fb` |

4 份字体均随对应 OFL 许可证文本和 `manifest.json` 打包。

## 4. 本地验证证据

### Backend

```text
python -m pytest -q
489 passed, 5 skipped
```

5 项仅因本机未配置 `TEST_DATABASE_URL` 而跳过，均为 PostgreSQL 队列专项测试。

```text
python -m mypy app
Success: no issues found in 64 source files
```

### GPU Worker

全量测试必须从仓库根运行，以满足历史测试中的仓库根相对路径契约：

```text
python -m pytest gpu_worker/tests -q
484 passed, 121 skipped, 1 warning
```

跳过项依赖本机未安装的 FFmpeg、CUDA、模型或真实外部运行时；不是测试失败。

```text
python -m mypy gpu_worker/worker
Success: no issues found in 42 source files
```

### Flutter / Android

```text
flutter analyze --no-fatal-infos
exit 0; 556 条 info 级项目 lint 债；无 error 或 warning

flutter test --no-pub -r expanded
232 passed

flutter build apk --release --no-pub
Built app-release.apk (87.1 MB)
```

APK：

```text
D:\kouboo\.worktrees\title-subtitle-customization\mobile\build\app\outputs\flutter-apk\app-release.apk
大小：91,317,923 bytes
SHA-256：14C1E30A5DEC4387EB00D0F1DE6C7484F8D1437CCF6154C7CB8349A79E48AE83
签名证书 SHA-256：BF:98:5C:5E:F4:83:E8:55:7D:0E:8C:A2:FF:7A:72:01:AB:BC:8F:0A:EB:10:09:9C:24:C8:A4:4F:F1:0B:25:D9
```

构建使用正式签名备份；临时 `mobile/android/key.properties` 已在构建后删除，未进入 Git。

## 5. 回归保护

Flutter 全量 232 项、Backend 全量 494 项和 Worker 全量 605 项均已执行。以下既有能力未被本候选有意改动：

- 账号登录与注册；
- 抖音链接导入和文案识别；
- AI 文案改写与 AI 文案定制；
- 数字人导入、首帧预览和选择；
- 录音、声音克隆和声音选择；
- 全屏素材插入；
- 生成队列、真实进度、口播视频生成；
- 历史项目、资源查看、视频播放和保存到相册。

`docs/acceptance/memory.yaml` 未修改；只有用户完成 Android 真机人工验收后才能更新不可回归基线。

## 6. 审查和远程硬闸门范围

已按批准规格逐项复核候选 diff，未发现阻断级或高风险问题。当前执行模式由用户明确选择为“当前会话内联执行”且不调用外部 Agent；本报告因此只记录当前会话的代码复核和可复现验证证据，不虚构非作者审查。

本机没有可用于真实媒体渲染的完整 RTX/FFmpeg/模型环境，因此下列项目不以本地单元测试代替，均由第 7、8 节的隔离环境和 Android 真机证据验证：

- 6 个动态模板的真实 ASS/FFmpeg 抽帧视觉效果；
- 4 款字体在 RTX 容器中的真实中文渲染；
- 1080×1920、25fps、目标帧数、完整解码和 A/V≤120ms；
- 标题 JPEG 上传到 OSS 后的正式项目卡片显示；
- Android 真机上的编辑、生成、播放和保存到相册。

上述项目不是本地代码闸门的通过声明；其真实环境结果见第 7、8 节。

## 7. Isolated ECS and RTX evidence (2026-08-18)

Product candidate: `7299160c54f34b99d2184d050298e6bdf0e7eec6`.

- Tracked-file-only ECS/GPU archive SHA-256: `6faecf7c34bb24b7695618d322a1312b6edc043a190e66b8e327156248c398c8`.
- Archive scope: 634 entries; four fonts, manifest, OFL licenses, Backend and Worker present; no `.env`, Worker env, JKS, model checkpoints, workspace or generated MP4 files.
- ECS acceptance image and OCI revision label both matched the product candidate.
- Acceptance PostgreSQL Alembic revision remained `n1o2p3q4r567`; this candidate added no migration.
- Acceptance ports `15432`, `16379`, `18080`, `18081`, `19000` and `19001` were loopback-only.
- Health, all six dynamic template IDs, all three legacy IDs, title/project mismatch rejection and unknown-template rejection passed.
- RTX candidate PID was `504750`, using the existing P0 Python/model environment and isolated health port `18001`.
- Worker startup font-manifest/hash gate, health, registration, claim, lease and heartbeat passed.
- Formal Worker release `210bd5605317357ff848b4e70d30b6e78c74b4da` was paused and restored with TERM-only scripts. Restored PID: `551302`; restored health passed.

Real fixed-input generation evidence:

| Template | Accepted task | Wall time |
| --- | ---: | ---: |
| `simple_fade` | 205 | 65.64 s |
| `yellow_bounce` | 206 | 65.72 s |
| `serif_rise` | 211 | 61.66 s |
| `red_zoom` | 208 | 65.52 s |
| `cyan_slide` | 209 | 60.15 s |
| `gold_float` | 210 | 61.27 s |

For every accepted task: `COMPLETED`, OSS `final_video.mp4` and `preview.jpg`, H.264/AAC, 1080x1920, yuv420p, 25 fps, 100 target frames, full decode, 4.000 s video, 4.000 s audio and 0 ms A/V difference.

The first `serif_rise` trial (task 207) intentionally supplied an unsuitable white user override on the template's white background. It completed correctly but was excluded from visual acceptance. Task 211 used a readable dark override and passed; no product code was changed.

Extracted entry/stable/exit frames confirmed whole-caption fade, bounce, rise, zoom, slide and float motion. Chinese glyphs rendered through all four bundled families, and RTX registry hashes matched the manifest:

- Noto Sans SC: `a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da`
- Noto Serif SC: `050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9`
- ZCOOL QingKe HuangYou: `54f0c0df4308cd74cd0f2fd3494ae054dbc4a1fd6fa7d71f4807eb4cdd8b4136`
- Ma Shan Zheng: `6d2546bb189c732a8ca29af9e22457b152387d158aa459e4ac2ce1e51788b7fb`

Fresh focused regression after remote acceptance: Backend visual/project gate 80 passed plus mypy success; Worker media/generation gate 112 passed, 11 skipped plus mypy success; Flutter full suite 232 passed. The acceptance APK built successfully as package `cn.huameiwenhua.kouboo.acceptance`, SHA-256 `1255b4aea5c57ce0b749a90eed5d0289d5e75dbf474bae57b98d378ee70bfe19`.

## 8. Android device E2E evidence (2026-08-18)

The acceptance APK was installed side-by-side without uninstalling the formal App or clearing its data:

- Device serial/model: `77820727` / `PHK110`.
- Package: `cn.huameiwenhua.kouboo.acceptance`.
- APK SHA-256: `1255b4aea5c57ce0b749a90eed5d0289d5e75dbf474bae57b98d378ee70bfe19`.
- Acceptance API and object-storage reverse mappings: `tcp:28080` and `tcp:19000`.

The real device flow created project `86` (`Kouboo Title`) and generation task `214`; the completed output asset is `243`. The saved cover-title configuration used `Noto Serif SC`, size `90`, RGBA `255,77,94,1`, `x ~= 0.3686` and `y = 0.18`. All six dynamic caption templates were opened on device; the final generation used `yellow_bounce`, size `84`, middle position and a custom color.

Task `214` completed and uploaded both `outputs/task_214/final_video.mp4` and `outputs/task_214/preview.jpg`. The downloaded final media passed the hard gates: H.264/AAC, 1080x1920, yuv420p, 25 fps, 591/591 frames, 23.640 s video, 23.640 s audio, 0 ms A/V difference and complete FFmpeg decode. Evidence file:

```text
D:\kouboo\.worktrees\artifacts\title-subtitle-7299160\task-214-final.mp4
Size: 7,189,746 bytes
SHA-256: 3E5C675D61CDDA66F9B5125CFB0F34520F6B8F31B09913552E020CF9C8827B2B
```

The first playback attempt failed because the acceptance-only signed object URL pointed at `127.0.0.1:19000` while the phone initially had only the API reverse mapping. Adding `adb reverse tcp:19000 tcp:19000` fixed that environment mapping; the same completed asset then played normally through ExoPlayer with visible avatar video and captions. This was an acceptance-network issue and required no product-code change.

Saving from the App reported success and Android MediaStore contained the new item:

```text
_id=1000086043
_display_name=kouboo-1787064157271.mp4
relative_path=Movies/Kouboo/
date_added=1787064157
```

The new `Kouboo Title` project appeared first in the project list without restarting the App, and its generated `preview.jpg` displayed the avatar frame plus the configured cover title. Device screenshots are stored under `D:\kouboo\.worktrees\artifacts\title-subtitle-7299160`.

After isolated acceptance, the candidate Worker was stopped with TERM and the formal Worker release `210bd5605317357ff848b4e70d30b6e78c74b4da` was restored. Fresh verification found PID `566629`, the expected release working directory, ready health, all seven capabilities and no active task.

This records an automated/operated Android E2E pass, not the user's personal acceptance declaration. `docs/acceptance/memory.yaml` remains unchanged until the user explicitly confirms the feature as qualified. No formal ECS/Caddy/API switch, merge, push, App-data clear or formal-App uninstall was performed.
