# Kouboo G0/G1 Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a truthful test inventory and reproducible RTX 5090 LstmSync 1/3/5/10-minute cold/hot benchmark with bounded resource evidence.

**Architecture:** Reuse the existing runtime probe, benchmark runner, segmented pipeline, and author model wrapper. Add only missing assertions and reporting fields, then execute the same commands locally for contracts and remotely for real hardware.

**Tech Stack:** Python 3.11, pytest, ONNX Runtime CUDA, FFmpeg/ffprobe, NVIDIA RTX 5090, PowerShell, SSH.

---

### Task 1: Freeze the G0 failure inventory

**Files:**
- Create: `docs/reports/remediation-baseline.md`
- Modify: none.

- [ ] **Step 1: Run complete collection and test commands without hiding failures**

Run from the candidate root and capture stdout, stderr, command line, timestamp, and exit code:

```powershell
python -m pytest backend/tests --collect-only -q
python -m pytest backend/tests -q
python -m pytest gpu_worker/tests --collect-only -q
python -m pytest gpu_worker/tests -q
Push-Location mobile
flutter analyze
flutter test
Pop-Location
```

Expected: the initial run may fail; every failure, error, and skip is copied to `docs/reports/remediation-baseline.md` rather than summarized as passed.

- [ ] **Step 2: Record the inventory schema**

Write each command as one table row with this exact shape:

```markdown
| Command | Exit | Passed | Failed | Errors | Skipped | Evidence file |
|---|---:|---:|---:|---:|---:|---|
```

Expected: no row uses estimates or prior-session counts.

- [ ] **Step 3: Commit the baseline report**

Run:

```powershell
git add docs/reports/remediation-baseline.md
git commit -m "test: record Kouboo remediation baseline"
```

Expected: documentation-only commit; `git diff --check` exits 0.

### Task 2: Make benchmark evidence reject incomplete media

**Files:**
- Modify: `gpu_worker/tests/probes/test_lstmsync_benchmark.py`
- Modify: `gpu_worker/worker/probes/lstmsync_benchmark.py`

- [ ] **Step 1: Add a failing test for complete resource and media checks**

Add a test that requires every successful report to expose these fields:

```python
def test_success_report_requires_resource_and_media_evidence(success_report):
    assert success_report["checks"] == {
        "performed": True,
        "frames_ok": True,
        "duration_ok": True,
        "black_frames_ok": True,
    }
    assert set(success_report["resources"]) >= {
        "peak_gpu_memory_mib",
        "peak_rss_mib",
        "peak_temp_disk_mib",
    }
    assert success_report["output"]["sha256"]
```

- [ ] **Step 2: Run the test and verify the missing fields fail**

Run:

```powershell
python -m pytest gpu_worker/tests/probes/test_lstmsync_benchmark.py::test_success_report_requires_resource_and_media_evidence -q
```

Expected: FAIL naming at least one absent check or resource field.

- [ ] **Step 3: Add the minimum report fields**

Keep the current report object and extend it only with bounded measurements:

```python
report["checks"]["black_frames_ok"] = not black_frame_intervals
report["resources"] = {
    "peak_gpu_memory_mib": resources.peak_gpu_memory_mib,
    "peak_rss_mib": resources.peak_rss_mib,
    "peak_temp_disk_mib": resources.peak_temp_disk_mib,
}
```

Use FFmpeg `blackdetect=d=0.1:pix_th=0.10` through the existing argument-array command runner; do not invoke a shell string.

- [ ] **Step 4: Run probe and lipsync contract tests**

Run:

```powershell
python -m pytest gpu_worker/tests/probes gpu_worker/tests/lipsync -q
```

Expected: exit 0; no new skip.

- [ ] **Step 5: Commit benchmark hardening**

Run:

```powershell
git add gpu_worker/tests/probes/test_lstmsync_benchmark.py gpu_worker/worker/probes/lstmsync_benchmark.py
git commit -m "test: require complete LstmSync benchmark evidence"
```

### Task 3: Resolve and validate the remote model layout

**Files:**
- Create on GPU host: `/opt/kouboo-remediation/evidence/g1/`
- Modify in Git: none.

- [ ] **Step 1: Resolve paths without moving or deleting server files**

Run read-only discovery over SSH for the configured author package, `256m.onnx`, HuBERT directory, checkpoints, and gold video/audio. Record absolute resolved paths and sizes without printing credentials.

Expected: each required path exists; weight hashes match the repository baseline document.

- [ ] **Step 2: Run the strict preflight**

Run on the GPU host:

```bash
python -m gpu_worker.worker.probes.gpu5090_preflight --json \
  --weights "$LSTMSYNC_WEIGHTS" \
  --hubert-model "$HUBERT_MODEL" \
  --checkpoints "$CHECKPOINTS" \
  --output-dir /opt/kouboo-remediation/evidence/g1
```

Expected: exit 0; GPU name contains `RTX 5090`; CUDA execution provider is present; output directory is writable.

### Task 4: Execute the complete cold/hot duration matrix

**Files:**
- Generate on GPU host: `/opt/kouboo-remediation/evidence/g1/duration-*.json`
- Generate on GPU host: `/opt/kouboo-remediation/evidence/g1/result-*.mp4`
- Modify: `docs/reports/performance-5090.md`

- [ ] **Step 1: Run the matrix as one resumable remote job**

Run on the GPU host inside a persistent terminal or background job whose PID and exit code are recorded:

```bash
python -m gpu_worker.worker.probes.lstmsync_benchmark \
  --video "$GOLD_VIDEO" \
  --audio "$GOLD_AUDIO" \
  --weights "$LSTMSYNC_WEIGHTS" \
  --hubert-model "$HUBERT_MODEL" \
  --checkpoints "$CHECKPOINTS" \
  --output-dir /opt/kouboo-remediation/evidence/g1 \
  --durations 1 3 5 10 \
  --startup-modes cold hot
```

Expected: eight JSON reports and eight MP4 outputs; overall exit 0.

- [ ] **Step 2: Verify every report and output**

For each duration/mode pair, require:

```text
status=passed
checks.performed=true
checks.frames_ok=true
checks.duration_ok=true
checks.black_frames_ok=true
peak_gpu_memory_mib < 32607
output.sha256 is non-empty
ffprobe can decode audio/video metadata
```

Expected: the 10-minute cold and hot cases pass without OOM.

- [ ] **Step 3: Write measured results, not targets**

Update `docs/reports/performance-5090.md` with exact wall time, real-time factor, peak GPU memory, peak RAM, temporary disk, output hash, and driver/runtime versions for all eight cases.

- [ ] **Step 4: Commit G1 evidence metadata**

Run:

```powershell
git add docs/reports/performance-5090.md
git commit -m "docs: record RTX 5090 LstmSync baseline"
```

Expected: large media and model files remain outside Git; report references their server paths and hashes.

### Task 5: Gate review

**Files:**
- Modify: none.

- [ ] **Step 1: Independently verify G0/G1**

The verifier runs the local probe/lipsync tests, reads all eight JSON reports, samples `ffprobe` for every output, checks server `nvidia-smi`, and checks `git status --short` plus `git diff --check`.

Expected: reviewer returns `G0/G1 APPROVED`; otherwise execution remains at this gate.
