# Kouboo GPU AI and Media Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every production GPU capability execute a real model or FFmpeg path and let one Worker process typed backend tasks into a verified final video.

**Architecture:** Keep one polling Worker process with a small capability-handler dictionary. Each handler reads task inputs from S3-compatible storage, invokes one existing adapter, writes structured artifacts, and uploads outputs; the full video handler composes the same tested capability functions rather than duplicating model logic.

**Tech Stack:** Python 3.11, httpx, boto3, PyTorch, ONNX Runtime CUDA, openai-whisper, transformers, Qwen3-4B, CosyVoice, OpenCV, LstmSync, FFmpeg/ffprobe, pytest.

---

### Task 1: Make GPU runtime dependencies and entrypoint coherent

**Files:**
- Create: `gpu_worker/worker/runner.py`
- Create: `gpu_worker/worker/config.py`
- Create: `gpu_worker/worker/health.py`
- Create: `gpu_worker/tests/test_runner.py`
- Modify: `gpu_worker/main.py`
- Modify: `gpu_worker/pyproject.toml`
- Modify: `gpu_worker/requirements.txt`
- Modify: `infra/gpu/Dockerfile.worker`

- [ ] **Step 1: Write failing configuration and health tests**

Require matching environment names, fail-fast secrets, and health output:

```python
def test_config_uses_compose_environment(monkeypatch):
    monkeypatch.setenv("KOUBOO_API_URL", "http://backend:8000")
    monkeypatch.setenv("WORKER_TOKEN", "x" * 32)
    config = WorkerConfig.from_env()
    assert config.api_base_url == "http://backend:8000"

def test_health_is_not_ready_when_required_model_is_missing(config):
    state = build_health(config, loaded_capabilities={})
    assert state["ready"] is False
```

Run:

```powershell
python -m pytest gpu_worker/tests/test_runner.py -q
```

Expected: FAIL because `worker.runner` and coherent configuration do not exist.

- [ ] **Step 2: Implement one environment contract**

`WorkerConfig.from_env()` must parse `KOUBOO_API_URL`, `WORKER_TOKEN`, `WORKER_ID`, `WORKER_CAPABILITIES`, model paths, S3 fields, workspace, lease, heartbeat, and polling intervals. It must reject missing token, missing bucket, and absent required model paths before claiming work.

- [ ] **Step 3: Implement the actual module entrypoint**

`python -m worker.runner` starts a loop and a loopback health server. Keep `gpu_worker/main.py` as a thin compatibility import:

```python
from worker.runner import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Align dependencies and image command**

Install only packages actually imported by production handlers, pin versions proven on the RTX 5090, and keep:

```dockerfile
CMD ["python", "-m", "worker.runner"]
```

The healthcheck must use Python stdlib `urllib.request` so it does not require an extra `requests` dependency.

- [ ] **Step 5: Run runner tests and image syntax checks**

Run:

```powershell
python -m pytest gpu_worker/tests/test_runner.py -q
docker compose -f infra/gpu/docker-compose.gpu.yml config -q
```

Expected: exit 0.

- [ ] **Step 6: Commit runtime coherence**

Run:

```powershell
git add gpu_worker/worker/runner.py gpu_worker/worker/config.py gpu_worker/worker/health.py gpu_worker/tests/test_runner.py gpu_worker/main.py gpu_worker/pyproject.toml gpu_worker/requirements.txt infra/gpu/Dockerfile.worker
git commit -m "fix: align GPU Worker runtime entrypoint"
```

### Task 2: Connect real Whisper and Qwen3-4B inference

**Files:**
- Modify: `gpu_worker/worker/capabilities/asr/whisper_adapter.py`
- Modify: `gpu_worker/worker/capabilities/copywriting/qwen_adapter.py`
- Modify: `gpu_worker/tests/asr/test_whisper_contract.py`
- Modify: `gpu_worker/tests/copywriting/test_rewrite_contract.py`
- Modify: `gpu_worker/tests/copywriting/test_emotion_contract.py`
- Create: `gpu_worker/tests/integration/test_real_asr_rewrite.py`

- [ ] **Step 1: Add injectable-model contract tests**

Tests must prove exact model call arguments and output normalization without loading weights:

```python
adapter = WhisperAdapter(model=fake_whisper, model_size="medium", device="cuda")
result = adapter.transcribe(audio_path, language="zh", word_timestamps=True)
fake_whisper.transcribe.assert_called_once_with(
    str(audio_path), language="zh", word_timestamps=True, initial_prompt=None, verbose=False
)

adapter = QwenAdapter(model=fake_model, tokenizer=fake_tokenizer, device="cuda")
assert adapter.rewrite(["原句"], style_prompt="自然").rewritten_sentences == ["新句"]
```

- [ ] **Step 2: Run focused tests and capture failures**

Run:

```powershell
python -m pytest gpu_worker/tests/asr gpu_worker/tests/copywriting -q
```

Expected before fixes: failures identify constructor/model-output mismatches; tests that need weights use an explicit `real_model` marker rather than silently skipping production behavior.

- [ ] **Step 3: Implement lazy but real model loading**

Allow an injected model for unit tests; otherwise load once on first use. Whisper uses `whisper.load_model(model_path_or_size, device=device)`. Qwen uses `AutoTokenizer.from_pretrained(path, trust_remote_code=True)` and `AutoModelForCausalLM.from_pretrained(path, torch_dtype="auto", device_map=device)` followed by the chat template and deterministic JSON parsing.

- [ ] **Step 4: Execute a real RTX 5090 smoke**

Run on the GPU host with resolved model paths:

```bash
python -m pytest gpu_worker/tests/integration/test_real_asr_rewrite.py -m real_model -q
```

Expected: a real Chinese WAV produces non-empty timestamped text; Qwen produces valid JSON with one rewritten sentence and one allowed emotion.

- [ ] **Step 5: Commit ASR/rewrite integration**

Run:

```powershell
git add gpu_worker/worker/capabilities/asr gpu_worker/worker/capabilities/copywriting gpu_worker/tests/asr gpu_worker/tests/copywriting gpu_worker/tests/integration/test_real_asr_rewrite.py
git commit -m "feat: run real Whisper and Qwen inference"
```

### Task 3: Connect real CosyVoice sentence synthesis

**Files:**
- Modify: `gpu_worker/worker/capabilities/tts/schemas.py`
- Modify: `gpu_worker/worker/capabilities/tts/cosyvoice_adapter.py`
- Modify: `gpu_worker/tests/tts/test_synthesis_contract.py`
- Modify: `gpu_worker/tests/tts/test_voice_quality.py`
- Create: `gpu_worker/tests/integration/test_real_cosyvoice.py`

- [ ] **Step 1: Replace the placeholder expectation with a real backend contract**

`VoiceProfile` must include the reference transcript required by zero-shot cloning:

```python
profile = VoiceProfile(
    voice_id="voice-1",
    reference_audio=reference_wav,
    reference_text="这是参考声音文本。",
    sample_rate=16000,
    language="zh-CN",
)
```

The unit test injects a fake CosyVoice object and asserts that `synthesize()` writes a decodable WAV instead of raising an expected placeholder exception.

- [ ] **Step 2: Run the focused test and verify failure**

Run:

```powershell
python -m pytest gpu_worker/tests/tts/test_synthesis_contract.py -q
```

Expected: FAIL at the current placeholder generation path.

- [ ] **Step 3: Implement the installed CosyVoice API exactly**

After probing the installed package version on the GPU host, pin that version and use its official entrypoint. For the selected CosyVoice repository API the call shape is:

```python
from cosyvoice.cli.cosyvoice import CosyVoice

self.model = CosyVoice(str(self.model_path), load_jit=False, load_trt=False, fp16=True)
chunks = self.model.inference_zero_shot(
    request.text,
    request.voice_profile.reference_text,
    str(request.voice_profile.reference_audio),
    stream=False,
    speed=request.speed,
)
speech = torch.cat([chunk["tts_speech"] for chunk in chunks], dim=1)
torchaudio.save(str(output_path), speech.cpu(), self.model.sample_rate)
```

If the installed pinned version exposes a different signature, adapt this single method and its unit assertion; do not add a multi-version compatibility framework.

- [ ] **Step 4: Make cache deletion correct**

Include `voice_id` in cache metadata or key prefix so `clear_cache(voice_id)` deletes only that voice. Assert other voice cache files remain.

- [ ] **Step 5: Execute a real synthesis smoke**

Run on the GPU host:

```bash
python -m pytest gpu_worker/tests/integration/test_real_cosyvoice.py -m real_model -q
```

Expected: output WAV is non-empty, mono, decodable, has the model sample rate, and duration greater than zero.

- [ ] **Step 6: Commit CosyVoice integration**

Run:

```powershell
git add gpu_worker/worker/capabilities/tts gpu_worker/tests/tts gpu_worker/tests/integration/test_real_cosyvoice.py
git commit -m "feat: synthesize speech with CosyVoice"
```

### Task 4: Complete avatar, scene, audio, caption, and final rendering

**Files:**
- Modify: `gpu_worker/worker/capabilities/avatar/quality.py`
- Modify: `gpu_worker/worker/capabilities/avatar/prepare.py`
- Modify: `gpu_worker/worker/media/scenes.py`
- Modify: `gpu_worker/worker/media/final_render.py`
- Modify: `gpu_worker/tests/avatar/test_video_quality.py`
- Modify: `gpu_worker/tests/avatar/test_preprocessing.py`
- Modify: `gpu_worker/tests/media/test_scenes.py`
- Modify: `gpu_worker/tests/media/test_final_render.py`
- Modify: `gpu_worker/tests/integration/test_p3_pipeline.py`

- [ ] **Step 1: Turn integration placeholders into real FFmpeg assertions**

Generate tiny synthetic video/audio fixtures and require:

```python
probe = ffprobe_json(result.video_path)
assert stream_types(probe) == {"video", "audio"}
assert abs(media_duration(probe) - expected_seconds) <= 0.08
assert result.cover_path and Path(result.cover_path).stat().st_size > 0
```

Also assert that invalid face count, blur, duration, and FPS produce concrete validation issues.

- [ ] **Step 2: Run media and avatar suites**

Run:

```powershell
python -m pytest gpu_worker/tests/avatar gpu_worker/tests/media gpu_worker/tests/integration/test_p3_pipeline.py -q
```

Expected before fixes: failures in final scene/audio orchestration and any remaining empty integration body.

- [ ] **Step 3: Replace direct copy with the tested scene renderer and audio mux**

`render_video()` must call `render_scenes()` for configured scenes, then mux `temp_audio.wav` with the rendered video using the existing FFmpeg argument runner:

```python
cmd = [
    "ffmpeg", "-y", "-i", video_for_scenes, "-i", temp_audio_path,
    "-c:v", "copy", "-c:a", "aac", "-shortest", request.output_path,
]
run_checked(cmd)
```

Atomic output uses a sibling `.partial.mp4` and `Path.replace()` only after `ffprobe` validates video and audio streams.

- [ ] **Step 4: Run full media contracts**

Run:

```powershell
python -m pytest gpu_worker/tests/avatar gpu_worker/tests/media gpu_worker/tests/integration/test_p3_pipeline.py -q
```

Expected: exit 0 with real FFmpeg integration enabled where FFmpeg is installed.

- [ ] **Step 5: Commit media completion**

Run:

```powershell
git add gpu_worker/worker/capabilities/avatar gpu_worker/worker/media gpu_worker/tests/avatar gpu_worker/tests/media gpu_worker/tests/integration/test_p3_pipeline.py
git commit -m "feat: complete avatar and final media rendering"
```

### Task 5: Implement typed task handlers and lease-safe polling

**Files:**
- Create: `gpu_worker/worker/task_handlers.py`
- Create: `gpu_worker/worker/storage.py`
- Modify: `gpu_worker/worker/runner.py`
- Modify: `gpu_worker/tests/test_runner.py`
- Create: `gpu_worker/tests/test_task_handlers.py`

- [ ] **Step 1: Write failing claim/handler/cancel tests**

Use an injected HTTP client and handler dictionary:

```python
handlers = {"asr": asr_handler, "tts": tts_handler}
result = await execute_claim(claim, handlers, storage)
assert result["artifacts"][0]["sha256"]
assert heartbeat_payload["lease_token"] == claim["lease_token"]
```

Assert unknown capability fails, cancellation stops between stages, lost lease never calls complete, and repeated completion is idempotent.

- [ ] **Step 2: Run runner/handler tests and verify failure**

Run:

```powershell
python -m pytest gpu_worker/tests/test_runner.py gpu_worker/tests/test_task_handlers.py -q
```

Expected: FAIL because typed handlers and lease tokens are not wired.

- [ ] **Step 3: Implement the minimal handler dictionary**

Use exact keys:

```python
HANDLERS = {
    "asr": handle_asr,
    "rewrite": handle_rewrite,
    "tts": handle_tts,
    "avatar": handle_avatar,
    "lipsync": handle_lipsync,
    "render": handle_render,
    "video_generation": handle_video_generation,
}
```

Each handler receives `(claim, workspace, storage, models, cancellation)` and returns JSON-serializable artifact metadata. All downloads and uploads use `worker.storage`; no presigned URL or token is logged.

- [ ] **Step 4: Implement lease-safe completion**

Registration sends capabilities/model versions/free VRAM. Claim includes capability list. Heartbeat sends lease token and current stage progress. Before every expensive stage and before upload, query cancellation; a 409/403 heartbeat response cancels work and prevents complete/fail from overwriting a newer lease owner.

- [ ] **Step 5: Run handler and complete GPU suites**

Run:

```powershell
python -m pytest gpu_worker/tests -q -ra
```

Expected: exit 0; real-model tests are the only tests permitted to use the explicit hardware marker locally.

- [ ] **Step 6: Commit Worker integration**

Run:

```powershell
git add gpu_worker/worker/task_handlers.py gpu_worker/worker/storage.py gpu_worker/worker/runner.py gpu_worker/tests/test_runner.py gpu_worker/tests/test_task_handlers.py
git commit -m "feat: execute typed GPU tasks safely"
```

### Task 6: Close G3 on the RTX 5090

**Files:**
- Create: `gpu_worker/tests/integration/test_real_generation.py`
- Modify: `docs/reports/reliability-acceptance.md`

- [ ] **Step 1: Execute every real-model test on the GPU host**

Run:

```bash
python -m pytest gpu_worker/tests -m real_model -q -ra
```

Expected: all selected tests pass; zero model test is skipped for a missing dependency in the deployed image.

- [ ] **Step 2: Execute one real short full-generation fixture**

The test uses a real avatar clip, Chinese input text, reference voice audio/transcript, and real models. Require non-empty ASR/rewrite/TTS/lipsync/render artifacts and a final decodable MP4.

- [ ] **Step 3: Scan reachable production code for placeholders**

Run:

```powershell
rg -n "NotImplementedError|暂时返回错误|直接复制视频" gpu_worker/worker gpu_worker/main.py
```

Expected: no match in an end-to-end reachable path.

- [ ] **Step 4: Independent G3 review**

Reviewer reruns the complete GPU suite locally, the real-model selection remotely, checks output hashes and `ffprobe`, and inspects all subprocess calls for argument arrays and checked return codes.

Expected: `G3 APPROVED`; otherwise remain at G3.
