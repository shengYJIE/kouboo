# Generation Progress, Navigation, and LstmSync Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep completed projects usable during generation, report real generation stages, and make RTX 5090 LstmSync batch size safely tunable.

**Architecture:** Completed results navigate directly by output asset ID, avoiding mutation of the active production draft. The Worker reports segment-boundary progress through the existing heartbeat path and reads one bounded batch-size setting at startup. No model, frame, caption, or rendering algorithm changes are included.

**Tech Stack:** Flutter/Riverpod, pytest, Python 3.11, FastAPI worker protocol, LstmSync/ONNX Runtime, Android ADB.

---

### Task 1: Open completed projects while generation is running

**Files:**
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_library_pages.dart`

- [ ] **Step 1: Write the failing widget test**

Add a widget test whose state has `remoteMode: true`, `syncStatus: SyncStatus.syncing`, and one completed project with `outputAssetId: 134`. Tap the first project `InkWell`, settle, and assert `find.text('成品预览')` is present.

- [ ] **Step 2: Verify RED**

Run:

```powershell
flutter test test/prototype/prototype_module_pages_test.dart --plain-name "completed project opens while another generation is syncing"
```

Expected: FAIL because the current `InkWell.onTap` is null.

- [ ] **Step 3: Implement direct result navigation**

Make completed projects with an output asset clickable regardless of global sync state. At the beginning of `_openProject`, push `PrototypeResultPage(outputAssetId: project.outputAssetId)` and return. Keep the existing remote project load for non-completed projects and the missing-output message for malformed completed records.

- [ ] **Step 4: Verify GREEN**

Run the command from Step 2 and expect PASS. Then run:

```powershell
flutter test test/prototype/prototype_module_pages_test.dart
```

Expected: all tests pass.

### Task 2: Report real LstmSync segment progress

**Files:**
- Modify: `gpu_worker/tests/lipsync/test_pipeline.py`
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`
- Modify: `gpu_worker/worker/capabilities/lipsync/pipeline.py`
- Modify: `gpu_worker/worker/generation.py`

- [ ] **Step 1: Write the failing pipeline callback test**

Extend the existing two-segment pipeline test with `updates = []`, pass `progress_update=lambda completed, total: updates.append((completed, total))`, and assert:

```python
assert updates == [(1, 2), (2, 2)]
```

- [ ] **Step 2: Verify pipeline RED**

Run:

```powershell
pytest gpu_worker/tests/lipsync/test_pipeline.py -q
```

Expected: FAIL because `execute_segmented_lipsync` does not accept `progress_update`.

- [ ] **Step 3: Implement the segment callback**

Add an optional two-integer callback to `execute_segmented_lipsync`. Materialize the existing lazy jobs once, iterate them, and call the callback only after each segment has passed author-output validation.

- [ ] **Step 4: Write and verify the generation RED test**

Change the generation fake to invoke the new callback for two segments. Assert progress is monotonic and includes `29, 30, 50, 69, 70, 85, 95, 97, 99`. Run:

```powershell
pytest gpu_worker/tests/integration/test_generation_contract.py::test_full_generation_runs_each_stage_once -q
```

Expected: FAIL while TTS still ends at 49 and LstmSync has no mapped callback.

- [ ] **Step 5: Implement true progress ranges**

Map TTS completion to 0–29. Set 30 before LstmSync, pass a callback mapping completed segments monotonically into 30–69, retain 70 for render start and the existing 85/95/97/99 render and upload updates.

- [ ] **Step 6: Verify Worker GREEN**

Run both commands from Steps 2 and 4. Expected: all pass.

### Task 3: Align Flutter stage labels and timeline thresholds

**Files:**
- Modify: `mobile/test/prototype/prototype_generation_test.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`

- [ ] **Step 1: Write failing stage tests**

Add coverage proving 50% displays `口型同步`, only the TTS timeline node is complete at 50%, and 70% displays `画面合成`.

- [ ] **Step 2: Verify RED**

Run:

```powershell
flutter test test/prototype/prototype_generation_test.dart
```

Expected: FAIL because 50% currently maps to `画面合成` and timeline thresholds are fixed 20% steps.

- [ ] **Step 3: Implement the shared production boundaries**

Use `<30`, `<70`, `<95`, `<100`, and terminal mappings for stage text. Replace `(index + 1) * 20` with `[30, 70, 85, 99, 100]` for the five timeline nodes.

- [ ] **Step 4: Verify GREEN**

Run the command from Step 2 and expect all tests pass.

### Task 4: Make LstmSync batch size bounded and configurable

**Files:**
- Modify: `gpu_worker/tests/test_runner.py`
- Modify: `gpu_worker/worker/config.py`
- Modify: `gpu_worker/worker/runner.py`
- Modify: `gpu_worker/.env.example`

- [ ] **Step 1: Write failing configuration tests**

Add a test setting `LSTMSYNC_BATCH_SIZE=8` and asserting `config.lstmsync_batch_size == 8`. Add `0` and `17` to the invariant test matrix and expect `ValueError` mentioning `LSTMSYNC_BATCH_SIZE`.

- [ ] **Step 2: Verify RED**

Run:

```powershell
pytest gpu_worker/tests/test_runner.py -q
```

Expected: FAIL because the config field does not exist.

- [ ] **Step 3: Implement bounded configuration**

Parse `LSTMSYNC_BATCH_SIZE` with default 4, validate `1 <= value <= 16`, store it on `WorkerConfig`, and pass it as `batch_size` when creating the singleton LstmSync runner. Document the variable in `.env.example`.

- [ ] **Step 4: Verify GREEN**

Run the command from Step 2 and expect all tests pass.

### Task 5: Local candidate verification

**Files:**
- Verify only; no new files expected.

- [ ] **Step 1: Run Worker tests**

```powershell
pytest gpu_worker/tests/lipsync/test_pipeline.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/test_runner.py -q
```

- [ ] **Step 2: Run Flutter tests and analysis**

```powershell
flutter test
flutter analyze
```

- [ ] **Step 3: Build signed release APK**

```powershell
flutter build apk --release
```

- [ ] **Step 4: Inspect candidate**

Confirm `git status --short` contains only intended files and review `git diff --check` plus `git diff --stat`.

### Task 6: RTX A/B and unified E2E

**Files:**
- Deployment artifacts only after the production-operation gate.

- [ ] **Step 1: Build and hash one release archive**

Archive the committed candidate once and verify its SHA-256 before upload.

- [ ] **Step 2: Run isolated batch A/B**

Record the current Worker PID, commit, cwd, env path, runtime and rollback command. Use TERM only when the production Worker must be paused. Execute the same fixed input at batch 4, 8, and 16; reject any value that fails health, registration, claim, completion, OSS, VRAM, 1080×1920, 25fps, frame-count, full-decode, or A/V ≤120ms gates.

- [ ] **Step 3: Build the unified Android APK**

Build the APK from the exact candidate commit and verify the installed base APK hash after installation without clearing user data.

- [ ] **Step 4: Run Android real-device E2E**

Submit a generation, open a historical completed result while it runs, return to observe non-stalled progress, wait for completion, play the new result, and save it to `Movies/Kouboo`. Verify the new MP4 and MediaStore entry.
