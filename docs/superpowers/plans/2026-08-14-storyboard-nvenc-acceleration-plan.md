# Kouboo Storyboard NVENC Acceleration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the unusably slow Storyboard CPU H.264 encoder with the RTX NVENC encoder while preserving every existing timeline, cancellation, timeout and media-quality contract.

**Architecture:** Keep the current single FFmpeg filter graph and change only its video encoder arguments. Do not add configuration or fallback logic: RTX encoder initialization errors must fail the task immediately, while the existing final probe and complete-decode checks remain the authority for output quality.

**Tech Stack:** Python 3.11, FFmpeg/ffprobe, NVIDIA NVENC, pytest

---

### Task 1: Specify the NVENC Storyboard command with a failing test

**Files:**
- Modify: `gpu_worker/tests/media/test_storyboard.py`
- Verify: `gpu_worker/worker/media/scenes.py`

- [ ] **Step 1: Replace the existing CPU-encoder assertion with the approved NVENC contract**

Rename `test_render_storyboard_uses_fast_bounded_interruptible_encoding` to `test_render_storyboard_uses_nvenc_bounded_interruptible_encoding`. Keep its existing setup and timeout assertions, then replace the encoder assertion with:

```python
    command = captured["command"]
    assert command[command.index("-c:v") + 1] == "h264_nvenc"
    assert command[command.index("-preset") + 1] == "p4"
    assert command[command.index("-tune") + 1] == "hq"
    assert command[command.index("-rc") + 1] == "vbr"
    assert command[command.index("-cq") + 1] == "23"
    assert command[command.index("-b:v") + 1] == "0"
    assert command[command.index("-r") + 1] == "25"
    assert command[command.index("-pix_fmt") + 1] == "yuv420p"
    assert "libx264" not in command
    assert captured["timeout_seconds"] == 584
    assert captured["cancel_check"] is cancel_check
    assert captured["stage"] == "storyboard rendering"
```

- [ ] **Step 2: Run the focused test and verify RED**

Run:

```powershell
Set-Location gpu_worker
pytest tests/media/test_storyboard.py::test_render_storyboard_uses_nvenc_bounded_interruptible_encoding -q
```

Expected: FAIL because the command still contains `libx264` and does not contain `-tune`, `-rc`, `-cq`, `-b:v` or `-r`.

### Task 2: Make the minimal Storyboard encoder change

**Files:**
- Modify: `gpu_worker/worker/media/scenes.py`
- Test: `gpu_worker/tests/media/test_storyboard.py`

- [ ] **Step 1: Replace only the video-encoder arguments**

In `render_storyboard()`, retain the filter graph, maps, AAC, `-shortest`, timeout and cancellation handling. Replace:

```python
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-pix_fmt", "yuv420p",
```

with:

```python
                "-c:v", "h264_nvenc",
                "-preset", "p4",
                "-tune", "hq",
                "-rc", "vbr",
                "-cq", "23",
                "-b:v", "0",
                "-r", "25",
                "-pix_fmt", "yuv420p",
```

Do not add a CPU fallback, environment variable, encoder helper or new dependency.

- [ ] **Step 2: Run the focused test and verify GREEN**

Run:

```powershell
Set-Location gpu_worker
pytest tests/media/test_storyboard.py::test_render_storyboard_uses_nvenc_bounded_interruptible_encoding -q
```

Expected: `1 passed`.

- [ ] **Step 3: Run the Storyboard and final-render regression suite**

Run:

```powershell
pytest tests/media/test_storyboard.py tests/media/test_final_render.py -q
```

Expected: all tests pass; the existing optional FFmpeg fixtures may remain explicitly skipped.

### Task 3: Verify the complete GPU candidate and obtain independent review

**Files:**
- Verify: `gpu_worker/**`

- [ ] **Step 1: Run the approved GPU target matrix**

Run:

```powershell
Set-Location gpu_worker
pytest tests/media/test_captions.py tests/media/test_storyboard.py tests/media/test_final_render.py tests/integration/test_generation_contract.py tests/integration/test_p3_pipeline.py tests/tts/test_content_integrity.py -q
```

Expected: exit code 0 with no failed tests.

- [ ] **Step 2: Verify scope and whitespace**

Run from the worktree root:

```powershell
git diff --check
git status --short
git diff -- gpu_worker/worker/media/scenes.py gpu_worker/tests/media/test_storyboard.py
```

Expected: only the two approved GPU files are modified in addition to the already committed specification and plan documents; no secrets or generated artifacts appear.

- [ ] **Step 3: Request one non-author review**

The reviewer checks that the change has no CPU fallback, retains AAC/timeout/cancellation, fixes the exact 70% bottleneck and does not touch model parameters. Resolve every P0/P1 finding and rerun Steps 1-2.

- [ ] **Step 4: Commit the verified implementation**

```powershell
git add gpu_worker/worker/media/scenes.py gpu_worker/tests/media/test_storyboard.py
git commit -m "perf(worker): encode storyboard with NVENC"
```

### Task 4: Prove RTX NVENC availability without deploying the candidate

**Files:**
- No repository changes
- Temporary RTX file: `/root/autodl-tmp/kouboo/runtime/nvenc-preflight/storyboard-nvenc-smoke.mp4`

- [ ] **Step 1: Confirm the formal Worker remains on the rollback release and is idle**

Verify the runtime PID, cwd, `http://127.0.0.1:8001/health`, formal database active-task count and `h264_nvenc` encoder listing. Do not stop the Worker.

- [ ] **Step 2: Run a one-second real NVENC encode**

Create the exact temporary directory, then run:

```bash
ffmpeg -y -f lavfi -i color=c=black:s=1080x1920:r=25:d=1 \
  -c:v h264_nvenc -preset p4 -tune hq -rc vbr -cq 23 -b:v 0 \
  -r 25 -pix_fmt yuv420p \
  /root/autodl-tmp/kouboo/runtime/nvenc-preflight/storyboard-nvenc-smoke.mp4
```

Expected: FFmpeg exits 0 without stopping or replacing the formal Worker.

- [ ] **Step 3: Probe and completely decode the smoke output**

Run:

```bash
ffprobe -v error -of json \
  -show_entries stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt:format=duration \
  /root/autodl-tmp/kouboo/runtime/nvenc-preflight/storyboard-nvenc-smoke.mp4
ffmpeg -v error -i \
  /root/autodl-tmp/kouboo/runtime/nvenc-preflight/storyboard-nvenc-smoke.mp4 \
  -f null -
```

Expected: one H.264 video stream, 1080×1920, 25fps, `yuv420p`, approximately one second, and complete decode exit code 0.

- [ ] **Step 4: Report the candidate commit and request a new RTX deployment approval**

Report the implementation commit, exact local test counts, review result, NVENC probe output, formal Worker PID/cwd/health and rollback command. Do not create a release archive, deploy, stop the formal Worker, reopen the acceptance tunnel or modify ECS until the user explicitly approves the new candidate hash.
