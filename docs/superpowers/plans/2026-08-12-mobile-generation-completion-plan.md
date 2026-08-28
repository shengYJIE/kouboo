# Kouboo Mobile Generation Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. This plan is executed inline by the local Codex only; no external agent or agent team is used.

**Goal:** Complete the mobile-to-backend-to-RTX video-generation loop with sentence-based scene insertion, reliable voice capture, first-frame avatar previews, bounded subtitles, and regression-proof Douyin import performance.

**Architecture:** Extend the current project `config_json` and existing asset/task protocols. Keep speech segments, overlays, inserts, and subtitle settings in the project config; let Backend validate ownership and derive the authoritative voice reference text; let GPU Worker build one audio-derived timeline and render all layers from it. Temporary album assets are project-scoped and cleaned after task settlement.

**Tech Stack:** Flutter/Riverpod/Dart, FastAPI/Pydantic/SQLAlchemy/Alembic, PyTorch/Whisper/Qwen/CosyVoice/LstmSync/FFmpeg, pytest and Flutter test.

---

## Execution rules

- Work only in `D:\AI-Agent-Workspaces\kouboo\worktrees\avatar-voice-flutter-kimi`.
- Preserve the two existing `mobile/windows/flutter/generated_*` user changes.
- Never read, print, stage, or commit `mobile/android/key.properties`.
- For every behavioral change: write a failing test, run it and record RED, implement the smallest fix, run GREEN, then commit the focused change.
- Do not deploy to the production entry point. ECS/RTX actions are isolated acceptance actions only and require a separate user approval at the deployment gate.

## File ownership map

- Flutter state/config: `mobile/lib/features/prototype/prototype_state.dart`, `mobile/lib/features/prototype/prototype_fixtures.dart`.
- Flutter pages: `mobile/lib/features/prototype/pages/prototype_scene_page.dart`, `prototype_voice_record_page.dart`, `prototype_avatar_page.dart`, `prototype_text_style_page.dart`, `prototype_production_page.dart`.
- Flutter services/models: `mobile/lib/features/assets/asset_service.dart`, `mobile/lib/features/assets/models/asset.dart`, `mobile/lib/features/projects/project_service.dart`.
- Flutter tests: `mobile/test/prototype/*`, `mobile/test/assets/*`, `mobile/test/projects/*`.
- Backend asset/project protocol: `backend/app/models/asset.py`, `backend/app/schemas/asset.py`, `backend/app/schemas/project.py`, `backend/app/projects/generation_service.py`, `backend/app/api/assets.py`, `backend/app/api/projects.py`, `backend/app/api/worker.py`.
- Backend maintenance/migration: `backend/app/services/temporary_asset_cleanup.py`, `backend/app/maintenance.py`, `backend/migrations/versions/<new_revision>_add_project_temporary_assets.py`.
- Backend tests: `backend/tests/test_assets.py`, `backend/tests/projects/test_task_dispatch.py`, `backend/tests/test_output_cleanup.py`, new focused tests under `backend/tests/projects/` and `backend/tests/imports/`.
- GPU generation/media: `gpu_worker/worker/generation.py`, `gpu_worker/worker/media/timeline.py`, `gpu_worker/worker/media/scenes.py`, `gpu_worker/worker/media/captions.py`, `gpu_worker/worker/media/final_render.py`.
- GPU tests: `gpu_worker/tests/test_task_handlers.py`, `gpu_worker/tests/media/test_scenes.py`, `gpu_worker/tests/media/test_captions.py`, `gpu_worker/tests/media/test_final_render.py`, new `gpu_worker/tests/media/test_storyboard.py`.
- Douyin performance: `backend/app/imports/media.py`, `backend/app/api/worker.py`, `gpu_worker/worker/task_handlers.py`, `backend/app/imports/douyin/service.py`, new `backend/tests/imports/test_performance_contract.py` and `gpu_worker/tests/test_remote_asr_performance.py`.

## Task 1: Add deterministic sentence segmentation and config matching

**Files:**
- Create: `mobile/lib/features/prototype/speech_segments.dart`.
- Modify: `mobile/lib/features/prototype/prototype_state.dart`.
- Test: `mobile/test/prototype/speech_segments_test.dart`, `mobile/test/prototype/prototype_state_test.dart`.

- [ ] **Step 1: Write RED tests.** Test Chinese punctuation/newline splitting, long-clause splitting, exact-text config preservation, changed-text reset, and stable order.

```dart
test('matches identical segment text and drops changed asset config', () {
  final old = [SpeechSegment(id: 's1', text: '甲', order: 0, overlay: '11')];
  final next = matchSpeechSegments(old, '甲。乙。');
  expect(next[0].id, 's1');
  expect(next[0].overlay, '11');
  expect(next[1].overlay, isNull);
});
```

- [ ] **Step 2: Run RED.** `cd mobile; flutter test test/prototype/speech_segments_test.dart -r expanded`; expect missing `SpeechSegment`/`matchSpeechSegments`.
- [ ] **Step 3: Implement minimal helpers.** Split on `。！？!?；;` and line breaks, then split overlong clauses at `，,` until each segment is within the configured display bound. Use a one-to-one text map for preserving old IDs; duplicates are treated as new segments.
- [ ] **Step 4: Integrate state.** Add `speechSegments` to `PrototypeDraft`, recompute from `updateScript`, `confirmRewrite`, import completion and remote project restore; serialize it in `saveDraft`.
- [ ] **Step 5: Run GREEN.** `cd mobile; dart format lib test; flutter test test/prototype/speech_segments_test.dart test/prototype/prototype_state_test.dart -r expanded`.
- [ ] **Step 6: Commit.** `git add mobile/lib/features/prototype mobile/test/prototype && git commit -m "feat: derive sentence scene segments from script"`.

## Task 2: Make fixed-reference voice recording durable

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_voice_record_page.dart`, `mobile/lib/features/prototype/prototype_state.dart`, `mobile/lib/features/projects/project_service.dart`.
- Test: `mobile/test/prototype/prototype_voice_record_page_test.dart`, `mobile/test/prototype/prototype_remote_coordinator_test.dart`, `backend/tests/test_assets.py`.

- [ ] **Step 1: Write RED tests.** Cover fixed non-editable reference text, recorder stop returning null while target file exists, zero-byte rejection, retry preserving file, and generation request omitting client reference text.
- [ ] **Step 2: Run RED.** `cd mobile; flutter test test/prototype/prototype_voice_record_page_test.dart test/prototype/prototype_remote_coordinator_test.dart -r expanded`; expect current editable field/null-path behavior to fail.
- [ ] **Step 3: Implement Flutter fix.** Replace the editable reference `TextField` with fixed text; allocate a stable documents path before recording; after stop use returned path only when non-empty, otherwise use target; require `await file.exists()` and `await file.length() > 0`; do not delete on upload failure; delete only after ready.
- [ ] **Step 4: Implement protocol authority.** Change `ProjectGenerateRequest.voiceReferenceText` to optional/removed from JSON; in `GenerationService.dispatch`, read `voice_asset.voice_reference_text`, reject missing/blank, and inject it into the payload. Keep an internal compatibility read for old callers but ignore conflicting client values.
- [ ] **Step 5: Run GREEN.** `cd mobile; flutter test test/prototype/prototype_voice_record_page_test.dart test/prototype/prototype_remote_coordinator_test.dart`; `cd backend; python -m pytest tests/test_assets.py tests/projects/test_task_dispatch.py -q`.
- [ ] **Step 6: Commit.** `git add mobile backend && git commit -m "fix: persist fixed voice reference text through generation"`.

## Task 3: Use avatar first-frame thumbnails and add temporary album assets

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_avatar_page.dart`, `mobile/lib/features/prototype/pages/prototype_scene_page.dart`, `mobile/lib/features/assets/asset_service.dart`, `mobile/lib/features/assets/models/asset.dart`.
- Modify: `backend/app/models/asset.py`, `backend/app/schemas/asset.py`, `backend/app/api/assets.py`.
- Create: `backend/migrations/versions/<new_revision>_add_project_temporary_asset_fields.py`.
- Test: `mobile/test/prototype/prototype_avatar_page_test.dart`, new `mobile/test/prototype/prototype_scene_page_test.dart`, `backend/tests/test_assets.py`.

- [ ] **Step 1: Write RED tests.** Test avatar cards render `thumbnailUrl`, scene page starts with one card per speech segment without an add button, photo/video picker uploads with `temporary=true` and `project_id`, and temporary assets are excluded from normal library results.
- [ ] **Step 2: Run RED.** `cd mobile; flutter test test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_scene_page_test.dart -r expanded`; `cd backend; python -m pytest tests/test_assets.py -q`.
- [ ] **Step 3: Add minimal DB fields.** Add nullable `project_id` FK and non-null `is_temporary` with default false to `Asset`; create one Alembic migration chained after `k8l9m0n1o234`. Do not add a task-asset join table.
- [ ] **Step 4: Extend upload API.** Accept `project_id` and `temporary`; require owner-scoped project when temporary; reject temporary assets without project; include fields in `AssetResponse`; filter `is_temporary=false` in `/assets` library listing.
- [ ] **Step 5: Implement scene UI.** Remove manual “添加画面段落”; initialize cards from `speechSegments`; use `file_picker` for image/video; insert a separate full-screen node after the selected speech segment; overlay configuration selects four positions; show replacement/removal.
- [ ] **Step 6: Implement avatar cover.** Keep `Image.network(asset.thumbnailUrl)` as the primary card cover, add loading/error/retry states, and keep video preview action.
- [ ] **Step 7: Run GREEN and migration tests.** `cd backend; python -m pytest tests/test_assets.py tests/test_migrations.py -q`; `cd mobile; dart format lib test; flutter test test/prototype/prototype_avatar_page_test.dart test/prototype/prototype_scene_page_test.dart -r expanded`.
- [ ] **Step 8: Commit.** `git add mobile backend && git commit -m "feat: add sentence scene cards and temporary media assets"`.

## Task 4: Close subtitle template and safe-area editing loop

**Files:**
- Modify: `mobile/lib/features/prototype/pages/prototype_text_style_page.dart`, `prototype_production_page.dart`, `prototype_state.dart`.
- Modify: `gpu_worker/worker/media/captions.py`, `gpu_worker/worker/generation.py`.
- Test: `mobile/test/prototype/prototype_module_pages_test.dart`, `mobile/test/prototype/prototype_state_test.dart`, `gpu_worker/tests/media/test_captions.py`.

- [ ] **Step 1: Write RED tests.** Assert template choices, mutable font size/color/position, default `simple_white`, max two lines, safe margins, and generated `CaptionEvent` values.
- [ ] **Step 2: Run RED.** `cd mobile; flutter test test/prototype/prototype_module_pages_test.dart test/prototype/prototype_state_test.dart -r expanded`; `cd gpu_worker; pytest tests/media/test_captions.py -q`.
- [ ] **Step 3: Implement Flutter controls.** Replace static `Slider(value: 28, onChanged: (_) {})` and static chips with state-backed controls; persist template IDs and style fields in config; default to ordinary simple white text.
- [ ] **Step 4: Implement worker subtitle events.** Add bounded phrase splitting and deterministic two-line wrapping against canvas width; clamp normalized positions to safe margins; map templates to real colors/background/stroke; skip events for full-screen insert intervals.
- [ ] **Step 5: Run GREEN.** `cd gpu_worker; pytest tests/media/test_captions.py tests/media/test_final_render.py -q`; `cd mobile; flutter test test/prototype/prototype_module_pages_test.dart test/prototype/prototype_state_test.dart -r expanded`.
- [ ] **Step 6: Commit.** `git add mobile gpu_worker && git commit -m "feat: render bounded selectable subtitle templates"`.

## Task 5: Render speech segments, full-screen inserts and overlays on one timeline

**Files:**
- Create: `gpu_worker/worker/media/storyboard.py`.
- Modify: `gpu_worker/worker/media/final_render.py`, `gpu_worker/worker/media/scenes.py`, `gpu_worker/worker/generation.py`.
- Test: `gpu_worker/tests/media/test_storyboard.py`, `gpu_worker/tests/media/test_scenes.py`, `gpu_worker/tests/media/test_final_render.py`.

- [ ] **Step 1: Write RED tests.** Test an input with speech A, a 3-second photo insert, speech B, a video insert with original audio, and a PIP overlay. Assert segment order, subtitle suppression during inserts, audio source switching, PIP mute and four-corner filter coordinates.
- [ ] **Step 2: Run RED.** `cd gpu_worker; pytest tests/media/test_storyboard.py tests/media/test_scenes.py tests/media/test_final_render.py -q`; expect no storyboard module/insert contract.
- [ ] **Step 3: Implement storyboard builder.** Build typed intervals from actual speech durations; represent speech, `full_insert`, and `overlay` intervals; validate image duration 1–10s and asset existence; generate FFmpeg filter/audio maps with one command per composition stage.
- [ ] **Step 4: Integrate generation.** Deserialize new `speech_segments`/`insert_after`/`overlay` config, download each referenced asset exactly once, pass storyboard intervals to final render, and ensure `finally` removes all task workspace media.
- [ ] **Step 5: Run GREEN.** `cd gpu_worker; pytest tests/media/test_storyboard.py tests/media/test_scenes.py tests/media/test_final_render.py tests/test_task_handlers.py -q`.
- [ ] **Step 6: Commit.** `git add gpu_worker && git commit -m "feat: render speech inserts and overlays on one timeline"`.

## Task 6: Make Douyin import single-pass and measurable

**Files:**
- Modify: `backend/app/imports/douyin/service.py`, `backend/app/imports/routes.py`, `backend/app/imports/media.py`, `backend/app/api/worker.py`, `gpu_worker/worker/task_handlers.py`.
- Test: `backend/tests/imports/test_performance_contract.py`, `backend/tests/imports/test_channel_fallback.py`, `gpu_worker/tests/test_task_handlers.py`, new `gpu_worker/tests/test_remote_asr_performance.py`.

- [ ] **Step 1: Write RED tests.** Assert `/imports/douyin` calls the parser once; task creation returns within the request budget; remote ASR calls `/remote-source` once and downloads once; stage timings are present; temporary directory is removed.
- [ ] **Step 2: Run RED.** `cd backend; python -m pytest tests/imports/test_performance_contract.py tests/imports/test_channel_fallback.py -q`; `cd gpu_worker; pytest tests/test_task_handlers.py tests/test_remote_asr_performance.py -q`. Existing retry-count assertions must fail because the contract currently permits two remote resolutions.
- [ ] **Step 3: Implement single-pass remote source.** Persist the already-resolved media URL as a short-lived, owner/task-scoped source handoff or make `/remote-source` return the cached URL on the first call; remove the second full Douyin parse. Keep one bounded 403/404 media retry only if it reuses the same parsed result and does not call the parser again.
- [ ] **Step 4: Add timings.** Record monotonic stage durations in task output/log-safe metadata: parse, task create, queue wait, download, ASR, cleanup. Never include credentials, auth headers, or signed query values.
- [ ] **Step 5: Implement Flutter polling guard.** Keep one task ID, use capped backoff up to 2 seconds, expose stage text, and prevent a second import while one is active.
- [ ] **Step 6: Run GREEN and performance checks.** `cd backend; python -m pytest tests/imports -q`; `cd gpu_worker; pytest tests/test_task_handlers.py tests/test_remote_asr_performance.py -q`.
- [ ] **Step 7: Commit.** `git add backend gpu_worker mobile && git commit -m "perf: make Douyin import single-pass and measurable"`.

## Task 7: Wire temporary cleanup to task settlement

**Files:**
- Create/modify: `backend/app/services/temporary_asset_cleanup.py`, `backend/app/api/worker.py`, `backend/app/maintenance.py`.
- Test: `backend/tests/projects/test_temporary_asset_cleanup.py`, `backend/tests/test_output_cleanup.py`.

- [ ] **Step 1: Write RED tests.** Cover completed, failed, cancelled, deleted-segment and older-than-24-hour temporary assets; assert only unreferenced project temporary objects are deleted and cleanup failures are retryable.
- [ ] **Step 2: Run RED.** `cd backend; python -m pytest tests/projects/test_temporary_asset_cleanup.py tests/test_output_cleanup.py -q`.
- [ ] **Step 3: Implement cleanup service.** Query owner/project-scoped temporary assets, compare active task input references via `collect_asset_ids`, delete OSS object, mark `is_deleted`, and retain a bounded retry marker on storage failure.
- [ ] **Step 4: Call cleanup after terminal task settlement.** Invoke it after successful complete/fail/cancel paths without changing the terminal task result when cleanup fails.
- [ ] **Step 5: Add maintenance command.** Register `cleanup-temporary-assets --older-than-hours 24 --batch-size N` alongside existing maintenance commands.
- [ ] **Step 6: Run GREEN.** `cd backend; python -m pytest tests/projects/test_temporary_asset_cleanup.py tests/test_output_cleanup.py tests/security/test_tenant_isolation.py -q`.
- [ ] **Step 7: Commit.** `git add backend && git commit -m "feat: clean project temporary assets after task settlement"`.

## Task 8: Integrated local verification and release candidate build

**Files:**
- Modify only if needed: `docs/reports/2026-08-12-mobile-generation-e2e.md`, `docs/reports/2026-08-12-douyin-performance.md`.
- Test commands: repository test suites and APK build.

- [ ] **Step 1: Run Flutter gate.** `cd mobile; dart format --output=none lib test; flutter analyze; flutter test -r expanded`. Expected: exit 0 and no analyzer errors.
- [ ] **Step 2: Run Backend gate.** `cd backend; python -m pytest -q`. Expected: all collected tests pass.
- [ ] **Step 3: Run GPU gate.** `cd gpu_worker; pytest -q`. Expected: all runnable tests pass; documented skips remain only for unavailable real models.
- [ ] **Step 4: Run contract/performance gate.** Execute the new timing harness against mocked parser/worker paths and record P50/P95 plus call counts; fail if 3s/15s/30s thresholds are missed.
- [ ] **Step 5: Build release APK.** Use the existing release signing configuration without printing `key.properties`; run `flutter build apk --release`; record SHA-256 only.
- [ ] **Step 6: Review candidate diff.** Run `git status --short`, `git diff --check`, `git diff HEAD~N`, and verify the two generated Windows files remain untouched by this work.
- [ ] **Step 7: Commit verification reports.** `git add docs/reports/2026-08-12-mobile-generation-e2e.md docs/reports/2026-08-12-douyin-performance.md && git commit -m "docs: record mobile generation verification evidence"`.

## Task 9: Isolated ECS/RTX acceptance and Android device gate

**Deployment boundary:** This task does not modify the production 80/443 entry, DNS, production database, or existing production containers. It requires a separate user approval immediately before any `--Apply` or candidate Worker switch.

- [ ] **Step 1: Run read-only preflight.** Verify ECS acceptance ports, candidate image/release paths, RTX Docker/runtime/model readiness, current Worker release, and OSS temporary-object access. Do not print tokens or signed URLs.
- [ ] **Step 2: Obtain deployment approval.** Stop and report the exact candidate commit and isolated targets before applying.
- [ ] **Step 3: Apply isolated ECS candidate.** Use `scripts/deploy-ecs-acceptance.ps1 -Apply` with an operator-held env file outside Git; preserve rollback metadata and old services.
- [ ] **Step 4: Connect candidate RTX Worker.** Point only the candidate Worker at the ECS acceptance control plane; do not stop the stable Worker until a bounded acceptance window is approved.
- [ ] **Step 5: Run real E2E.** On the unlocked Android device, install the new release APK, log in, import a real Douyin share text, rewrite/edit script, record fixed reference audio, choose avatar first frame, add photo/video insert and PIP, choose subtitle style, generate, download, and verify playback.
- [ ] **Step 6: Verify cleanup and rollback evidence.** Check project temporary assets and OSS objects are gone after terminal task state; record ECS/RTX health, task IDs, timings, APK SHA-256, and media probe output.
- [ ] **Step 7: Keep production switch pending.** Do not merge, push, or switch formal entry until the user explicitly approves the candidate evidence.

## Plan self-review

- Spec coverage: all seven requested behavior groups are covered by Tasks 1–7; all Flutter, Backend, GPU, performance, cleanup and device gates are covered by Tasks 8–9.
- Placeholder scan: no unresolved requirement marker or unspecified implementation step appears in this plan; `<new_revision>` is a path placeholder and must be replaced by the actual Alembic revision generated in Task 3.
- Type consistency: `speechSegments`, `insert_after`, `overlay`, `temporary`, `project_id`, `simple_white`, and `voice_reference_text` use the same names throughout Flutter, Backend and Worker tasks.
- Scope: no production entry switch or external agent dispatch is included.
