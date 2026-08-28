# Kouboo Storyboard Fixed Frame Rate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent mixed 25fps/30fps Storyboard inputs from producing runaway duplicate frames by retaining `libx264 veryfast` and fixing the final output rate at 25fps.

**Architecture:** Keep the existing single FFmpeg filter graph, audio mapping, timeout and cancellation path. Replace the undeployable NVENC argument block with the original CPU encoder plus one output `-r 25` constraint; remove the now-meaningless NVENC fallback test and change no other behavior.

**Tech Stack:** Python 3.11, FFmpeg/ffprobe, libx264, pytest

---

### Task 1: Specify the fixed-output-rate command with a failing test

**Files:**
- Modify: `gpu_worker/tests/media/test_storyboard.py:197-287`
- Verify: `gpu_worker/worker/media/scenes.py:184-200`

- [ ] **Step 1: Replace the NVENC command test with the approved CPU fixed-rate contract**

Rename `test_render_storyboard_uses_nvenc_bounded_interruptible_encoding` to `test_render_storyboard_uses_fixed_output_rate_bounded_interruptible_encoding`. Keep its setup and timeout/cancellation assertions, then use this complete command assertion block:

```python
    assert result.success is True
    command = captured["command"]
    assert command[command.index("-c:v") + 1] == "libx264"
    assert command[command.index("-preset") + 1] == "veryfast"
    assert command[command.index("-r") + 1] == "25"
    assert command[command.index("-pix_fmt") + 1] == "yuv420p"
    assert command[command.index("-c:a") + 1] == "aac"
    assert "-shortest" in command
    assert "h264_nvenc" not in command
    assert "-tune" not in command
    assert "-rc" not in command
    assert "-cq" not in command
    assert "-b:v" not in command
    assert captured["timeout_seconds"] == 584
    assert captured["cancel_check"] is cancel_check
    assert captured["stage"] == "storyboard rendering"
    assert captured["expected_duration_ms"] == 73_000
```

- [ ] **Step 2: Delete the obsolete NVENC fallback test**

Delete the complete function below because the approved design has one CPU path and no NVENC initialization or fallback behavior:

```python
def test_render_storyboard_does_not_retry_cpu_after_nvenc_failure(
    tmp_path, monkeypatch
):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "storyboard.mp4"
    avatar.write_bytes(b"media")
    speech.write_bytes(b"media")
    commands = []

    def fail(command, **_kwargs):
        commands.append(command)
        raise RuntimeError("h264_nvenc initialization failed")

    monkeypatch.setattr("worker.media.scenes.run_interruptible", fail)

    result = render_storyboard(
        StoryboardRenderRequest(
            avatar_video_path=avatar,
            speech_audio_path=speech,
            output_path=output,
            intervals=build_storyboard(
                [Sentence("a", 1000)], [{"id": "a"}], {}
            ),
        )
    )

    assert result.success is False
    assert result.error == "h264_nvenc initialization failed"
    assert len(commands) == 1
    assert "h264_nvenc" in commands[0]
    assert "libx264" not in commands[0]
```

Delete only that function, from its `def` line through `assert "libx264" not in commands[0]`.

- [ ] **Step 3: Run the focused command test and verify RED**

Run from the worktree root:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\gpu_worker"
pytest gpu_worker/tests/media/test_storyboard.py::test_render_storyboard_uses_fixed_output_rate_bounded_interruptible_encoding -q
```

Expected: one failure because `render_storyboard()` still emits `h264_nvenc` instead of `libx264`.

### Task 2: Make the minimal encoder argument correction

**Files:**
- Modify: `gpu_worker/worker/media/scenes.py:189-196`
- Test: `gpu_worker/tests/media/test_storyboard.py`

- [ ] **Step 1: Replace only the undeployable NVENC argument block**

Replace:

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

with:

```python
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-r", "25",
                "-pix_fmt", "yuv420p",
```

Do not change the filter graph, AAC, `-shortest`, timeout, cancellation or media validation code.

- [ ] **Step 2: Run the focused test and verify GREEN**

Run:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\gpu_worker"
pytest gpu_worker/tests/media/test_storyboard.py::test_render_storyboard_uses_fixed_output_rate_bounded_interruptible_encoding -q
```

Expected: `1 passed`.

- [ ] **Step 3: Run Storyboard and final-render regressions**

Run:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\gpu_worker"
pytest gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/media/test_final_render.py -q
```

Expected: exit code 0, no failed tests; explicitly marked optional FFmpeg fixtures may remain skipped.

### Task 3: Verify and commit the complete local candidate

**Files:**
- Verify: `gpu_worker/**`
- Commit: `gpu_worker/worker/media/scenes.py`, `gpu_worker/tests/media/test_storyboard.py`

- [ ] **Step 1: Run the approved GPU target matrix**

Run:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\gpu_worker"
pytest gpu_worker/tests/media/test_captions.py gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/media/test_final_render.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/integration/test_p3_pipeline.py gpu_worker/tests/tts/test_content_integrity.py -q
```

Expected: exit code 0 with no failed tests; record the exact passed and skipped counts.

- [ ] **Step 2: Run the full GPU Worker test suite**

Run from the worktree root with the same `PYTHONPATH`:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\gpu_worker"
pytest gpu_worker/tests -q
```

Expected: exit code 0 with no failed tests; record the exact passed and skipped counts and any warnings.

- [ ] **Step 3: Verify scope, whitespace and forbidden NVENC arguments**

Run:

```powershell
git diff --check
git status --short
git diff -- gpu_worker/worker/media/scenes.py gpu_worker/tests/media/test_storyboard.py
$forbidden = rg -n -- "h264_nvenc|-tune|-rc|-cq|-b:v" gpu_worker/worker/media/scenes.py
if ($LASTEXITCODE -ne 1) { throw "Forbidden NVENC arguments remain:`n$forbidden" }
$required = @("h264_nvenc", "-tune", "-rc", "-cq", "-b:v")
foreach ($argument in $required) {
    $needle = "assert `"$argument`" not in command"
    $matches = @(Select-String -SimpleMatch -Pattern $needle -LiteralPath "gpu_worker\tests\media\test_storyboard.py")
    if ($matches.Count -ne 1) { throw "Expected one negative assertion for $argument, found $($matches.Count)" }
}
```

Expected: only the two approved GPU files are modified; the diff contains `libx264`, `veryfast` and `-r 25`; production code has no forbidden NVENC arguments, while the test file retains all five required negative assertions.

- [ ] **Step 4: Obtain a non-author correctness review without an external development team**

Give the two-file diff and fixed-frame-rate specification to the existing read-only local reviewer. The review must confirm:

- no NVENC arguments or fallback remain;
- `-r 25` constrains only the final output;
- AAC, `-shortest`, timeout and cancellation remain unchanged;
- no model, backend, Flutter, database or deployment file changed.

Resolve every P0/P1 finding and rerun Steps 1-3. Record a no-P0/P1 result before committing.

- [ ] **Step 5: Commit the verified implementation**

Run:

```powershell
git add gpu_worker/worker/media/scenes.py gpu_worker/tests/media/test_storyboard.py
git commit -m "fix(worker): bound storyboard output frame rate"
```

Expected: one implementation commit containing only the two approved files.

### Task 4: Re-prove the mixed-frame-rate fix on RTX without deployment

**Files:**
- No repository changes
- Temporary RTX output: `/root/autodl-tmp/kouboo/runtime/storyboard-cpu-preflight/output-forced-fps-veryfast.mp4`

- [ ] **Step 1: Confirm the formal Worker remains on the rollback release and healthy**

Run read-only checks for the formal Worker PID, cwd and health endpoint:

```bash
cat /root/autodl-tmp/kouboo/runtime/gpu-worker/release
cat /root/autodl-tmp/kouboo/runtime/gpu-worker/worker.pid
ps -p "$(cat /root/autodl-tmp/kouboo/runtime/gpu-worker/worker.pid)" -o pid=,stat=,etime=,cmd=
curl -fsS http://127.0.0.1:8001/health
```

Expected: release `01c67a9ef2fdb6400c9b2debb0d31a8d53dc7864`, one live Worker and JSON health with `"ready": true`. Do not stop the Worker.

- [ ] **Step 2: Run the fixed mixed-frame-rate FFmpeg preflight**

Use the preserved 25fps avatar/speech fixtures and the real 30fps acceptance asset:

```bash
d=/root/autodl-tmp/kouboo/runtime/storyboard-cpu-preflight
timeout --signal=TERM 120s ffmpeg -y -v warning \
  -i "$d/avatar.mp4" -i "$d/speech.wav" \
  -i /root/autodl-tmp/kouboo/input/acceptance/avatar.mp4 \
  -filter_complex "[0:v]trim=start=0:duration=1,setpts=PTS-STARTPTS,scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1[v0];[1:a]atrim=start=0:duration=1,asetpts=PTS-STARTPTS[a0];[2:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,trim=duration=4.84,setpts=PTS-STARTPTS[v1];[2:a]atrim=duration=4.84,asetpts=PTS-STARTPTS[a1];[0:v]trim=start=1:duration=1,setpts=PTS-STARTPTS,scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1[v2];[1:a]atrim=start=1:duration=1,asetpts=PTS-STARTPTS[a2];[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[outv][outa]" \
  -map "[outv]" -map "[outa]" \
  -c:v libx264 -preset veryfast -r 25 -pix_fmt yuv420p \
  -c:a aac -shortest "$d/output-forced-fps-veryfast.mp4"
```

Expected: exit code 0 before the 120-second TERM timeout. Do not use KILL, `pkill` or `killall`.

- [ ] **Step 3: Verify output media and complete decode**

Run:

```bash
ffprobe -v error -count_frames -of json \
  -show_entries stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,sample_rate,channels,nb_read_frames:format=duration,size \
  /root/autodl-tmp/kouboo/runtime/storyboard-cpu-preflight/output-forced-fps-veryfast.mp4
ffmpeg -v error -i \
  /root/autodl-tmp/kouboo/runtime/storyboard-cpu-preflight/output-forced-fps-veryfast.mp4 \
  -f null -
```

Expected: H.264 video at 1080×1920, `25/1`, `yuv420p`; AAC audio; approximately 6.84 seconds and 171 video frames; complete decode exits 0.

- [ ] **Step 4: Report the candidate and request deployment approval**

Report the implementation commit, exact local test counts, review result, RTX preflight duration/media output, formal Worker PID/release/health and rollback release. Do not create a release archive, stop the formal Worker, open an acceptance tunnel, deploy the candidate or modify ECS until the user explicitly approves that exact candidate commit.
