# TTS 内容一致性、全屏素材与验收记忆 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 修复 CosyVoice 内容漂移、提高字幕可读性、把新移动端场景统一为全屏素材，并建立用户确认驱动的验收基线。

**Architecture:** 先修 GPU Worker 的运行时与 TTS 共同契约，再修改渲染默认值和 Flutter 新请求；保留后端旧 PIP 读取兼容。验收记忆只记录证据，不替代运行时校验。

**Tech Stack:** Python、CosyVoice3、Whisper、FFmpeg、Flutter/Dart、pytest、flutter analyze/test、YAML。

---

### Task 1: 锁定 CosyVoice 官方运行时

**Files:** `gpu_worker/pyproject.toml`, `gpu_worker/requirements.txt`, `gpu_worker/cosyvoice.lock.json`, `gpu_worker/tests/tts/test_cosyvoice_runtime_contract.py`

- [ ] 写测试要求 `transformers==4.51.3` 与 `tokenizers==0.21.4`。
- [ ] 运行测试确认当前 4.56.1 契约失败。
- [ ] 修改依赖锁和运行时契约。
- [ ] 运行 TTS 运行时测试确认通过。

### Task 2: 修复 TTS 缓存键和内容门禁

**Files:** `gpu_worker/worker/capabilities/tts/schemas.py`, `gpu_worker/worker/capabilities/tts/cosyvoice_adapter.py`, `gpu_worker/tests/tts/test_synthesis_contract.py`

- [ ] 添加缓存键失败测试：参考音频或参考文案变化必须产生不同键。
- [ ] 添加内容归一化与覆盖率失败测试。
- [ ] 运行测试确认 RED。
- [ ] 实现参考音频哈希、锁文件/运行时摘要和中文转写门禁。
- [ ] 保持缓存命中路径不重复推理，但命中结果必须经过已记录的内容验证元数据。
- [ ] 运行 TTS 全量测试确认 GREEN。

### Task 3: 增大字幕默认值

**Files:** `gpu_worker/worker/generation.py`, `mobile/lib/features/prototype/prototype_state.dart`, `gpu_worker/tests/media/test_captions.py` 或现有字幕测试文件

- [ ] 写测试锁定新默认字号 56、最大两行和安全区域。
- [ ] 运行 RED。
- [ ] 修改 GPU 与 Flutter 默认值，保持显式旧配置兼容。
- [ ] 运行字幕测试和相关生成合同测试。

### Task 4: 新移动端请求只发送全屏素材

**Files:** `mobile/lib/features/prototype/prototype_state.dart`, `mobile/lib/features/prototype/pages/prototype_scene_page.dart`, `mobile/lib/features/prototype/pages/prototype_production_page.dart`, 相关 Dart 测试

- [ ] 写测试断言新生成 payload 不包含 `mode=pip`，句后素材使用 `insert_after`/`fullscreen`。
- [ ] 运行 RED。
- [ ] 删除新 UI 的 PIP 入口和位置选择，保留旧配置读取兼容。
- [ ] 修改图片/视频上传 payload 和替换/删除行为。
- [ ] 运行 `flutter analyze` 与原型测试。

### Task 5: 建立验收记忆基线

**Files:** `docs/acceptance/memory.yaml`, `docs/acceptance/memory.md`, `tests/acceptance/test_memory_baseline.py`

- [ ] 写状态、必填证据和锁定变更测试。
- [ ] 运行 RED。
- [ ] 添加当前用户已确认的抖音导入、AI 改写、数字人导入为 `user-verified`；生成视频、字幕、全屏素材保持 `candidate`。
- [ ] 运行记忆测试。

### Task 6: 全量验证与候选部署前报告

- [ ] 运行 GPU/Backend pytest、Flutter analyze/test。
- [ ] 运行真实 RTX TTS 回转写和短视频生成验收。
- [ ] 检查 `git status`、`git diff`，形成候选提交和证据报告。
- [ ] 报告候选版本并等待用户批准 RTX/ECS 隔离部署，不切换生产入口。
