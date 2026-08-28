# Kouboo Storyboard Speech-Interval Tail Padding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan inline. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reproduce the RTX-proven filter chain by padding each speech interval before concat, then fixing the concatenated output at 25fps and trimming it to the exact Storyboard target duration.

**Architecture:** Keep the existing single FFmpeg command and filter graph. Change only speech-video normalization and the post-concat video filter; retain existing audio, encoding, timeout, cancellation and final-validation behavior.

**Tech Stack:** Python 3.12, FFmpeg/ffprobe, pytest

---

### Task 1: Lock the corrected filter graph with a failing regression

**Files:**
- Modify: `gpu_worker/tests/media/test_storyboard.py`
- Verify against: `gpu_worker/worker/media/scenes.py`

- [x] **Step 1: Change the ordered-concat command assertions**

Assert that both speech video chains contain their own finite padding and interval trim, and that the post-concat chain is:

```python
assert "setsar=1,tpad=stop_mode=clone:stop_duration=2.0,trim=duration=2.0,setpts=PTS-STARTPTS[v0]" in filter_graph
assert "setsar=1,tpad=stop_mode=clone:stop_duration=1.5,trim=duration=1.5,setpts=PTS-STARTPTS[v2]" in filter_graph
assert "[storyboard_v]fps=25,trim=duration=9.0,setpts=PTS-STARTPTS[outv]" in filter_graph
assert "[storyboard_v]tpad=" not in filter_graph
```

- [x] **Step 2: Run the focused test and verify RED**

```powershell
$env:PYTHONPATH = "$PWD;$PWD\gpu_worker"
python -m pytest gpu_worker/tests/media/test_storyboard.py::test_render_storyboard_builds_ordered_video_and_audio_concat -q
```

Expected: FAIL because `8f5249a` pads only after concat and does not apply the `fps=25` filter there.

### Task 2: Implement the RTX-proven filter chain

**Files:**
- Modify: `gpu_worker/worker/media/scenes.py`
- Test: `gpu_worker/tests/media/test_storyboard.py`

- [x] **Step 1: Pad and trim each speech interval**

Append the following to the normalized speech video chain before its output label:

```python
f"setsar=1,tpad=stop_mode=clone:stop_duration={duration},"
f"trim=duration={duration},setpts=PTS-STARTPTS[{video_label}]"
```

- [x] **Step 2: Replace global padding with fixed-fps exact trimming**

Use this post-concat chain:

```python
filters.append(
    f"[storyboard_v]fps=25,trim=duration={expected_duration_s},"
    f"setpts=PTS-STARTPTS[outv]"
)
```

Keep `-r 25`, `libx264 veryfast`, AAC, `-shortest`, timeout and cancellation unchanged.

- [x] **Step 3: Run the focused test and verify GREEN**

```powershell
python -m pytest gpu_worker/tests/media/test_storyboard.py::test_render_storyboard_builds_ordered_video_and_audio_concat -q
```

Expected: `1 passed`.

### Task 3: Verify behavior and review the candidate

**Files:**
- Modify only the two approved docs, `gpu_worker/worker/media/scenes.py`, and `gpu_worker/tests/media/test_storyboard.py`

- [x] **Step 1: Run Storyboard tests**

```powershell
python -m pytest gpu_worker/tests/media/test_storyboard.py -q
```

- [x] **Step 2: Run the media target matrix**

```powershell
python -m pytest gpu_worker/tests/media/test_captions.py gpu_worker/tests/media/test_storyboard.py gpu_worker/tests/media/test_final_render.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/integration/test_p3_pipeline.py gpu_worker/tests/tts/test_content_integrity.py -q
```

- [x] **Step 3: Run the full GPU Worker suite**

```powershell
python -m pytest gpu_worker/tests -q
```

- [x] **Step 4: Check syntax, whitespace and scope**

```powershell
python -m compileall -q gpu_worker/worker gpu_worker/tests
git diff --check
git status --short
```

Review every changed line against the approved design. Do not modify `final_render.py`, create an archive, connect to RTX, alter ECS, merge, push, rebase, reset or clean.

- [ ] **Step 5: Commit the reviewed local candidate**

```powershell
git add gpu_worker/worker/media/scenes.py gpu_worker/tests/media/test_storyboard.py docs/superpowers/specs/2026-08-14-storyboard-av-duration-alignment-design.md docs/superpowers/plans/2026-08-14-storyboard-av-duration-alignment-plan.md
git commit -m "fix(worker): pad storyboard speech intervals"
```

Report the candidate commit and fresh verification evidence. RTX isolated acceptance remains a separate approval-required phase.
