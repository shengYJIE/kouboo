# Kouboo Mobile Real Flow Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the reachable Flutter prototype simulations with the approved authenticated flow: Douyin import or local upload, editable script and AI rewrite, owned avatar/voice selection, generation polling, and final video download.

**Architecture:** Keep FastAPI as the trusted control plane and the RTX worker as the only AI executor. The ECS backend safely materializes a parsed Douyin video and extracted audio as private owned assets, then dispatches ASR; Flutter consumes only owned integer asset IDs through the existing `projects/assets/tasks` APIs. One Riverpod prototype store remains the UI state owner, while service classes express backend contracts and never expose credentials or parse JSON in pages.

**Tech Stack:** FastAPI, SQLAlchemy 2, PostgreSQL/SQLite tests, private OSS/S3, FFmpeg, Flutter/Dart, Riverpod, Dio, `file_picker`, `share_plus`, pytest, flutter_test.

---

## Architecture, dependencies, and conflict boundaries

```text
Backend rewrite contract ───────────────┐
Douyin safe materialization → ASR task ├→ Flutter service contracts
Generation output asset settlement ────┘          ↓
                                      authentication gate
                                               ↓
                         import/upload → project/store hydration
                                               ↓
                         avatar + voice selection → generation
                                               ↓
                                  task polling → download/share
```

- Backend route, task, asset, and Worker completion files are one serial conflict boundary.
- `prototype_state.dart`, prototype pages, and fixture/provider bootstrap are one serial Flutter conflict boundary.
- No new state-management framework, import database table, public remote-URL task payload, or second project API is introduced.
- Production deployment is not changed in this plan; Docker image definitions may only be updated to contain the FFmpeg runtime required by the approved import contract.

## Task 1: Make rewrite and completed output contracts executable

**Files:**
- Modify: `backend/app/projects/copy_service.py`
- Modify: `backend/app/api/projects.py`
- Modify: `backend/app/api/worker.py`
- Modify: `gpu_worker/worker/generation.py`
- Test: `backend/tests/projects/test_rewrite_route.py`
- Test: `backend/tests/test_worker_protocol.py`
- Test: `gpu_worker/tests/integration/test_generation_contract.py`

- [ ] Write a failing rewrite route test that posts `text` and `style_prompt`, then asserts the queued task contains a non-empty `sentences` array.
- [ ] Run `python -m pytest backend/tests/projects/test_rewrite_route.py -q` and verify the failure is caused by the missing request payload contract.
- [ ] Add the minimum request schema and dispatch the supplied text as one rewrite sentence.
- [ ] Write a failing Worker completion test asserting a successful generation creates an owned video `Asset`, adds `output_asset_id`, and updates the owning project with a seven-day expiry.
- [ ] Run the focused Worker protocol test and verify RED.
- [ ] Return `final_video_s3_key` and `final_video_size_bytes` from the generation handler, then settle the output asset atomically in the completion transaction.
- [ ] Run the focused backend and GPU tests and verify GREEN.
- [ ] Commit with `fix(api): settle rewrite and generation outputs`.

## Task 2: Materialize Douyin imports and dispatch ASR

**Files:**
- Create: `backend/app/imports/media.py`
- Modify: `backend/app/imports/routes.py`
- Modify: `backend/app/services/ssrf_guard.py`
- Modify: `backend/app/services/storage.py`
- Modify: `backend/Dockerfile`
- Modify: `infra/ecs/Dockerfile.backend`
- Create: `backend/tests/imports/test_prepare_route.py`
- Modify: `backend/tests/imports/test_url_policy.py`

- [ ] Write failing tests for authenticated success, unsafe media redirect, size overflow, FFmpeg failure, storage cleanup, and cross-user asset ownership.
- [ ] Run `python -m pytest backend/tests/imports/test_prepare_route.py -q` and verify RED.
- [ ] Add a bounded streaming download helper that validates every redirect and connected peer without buffering the full video.
- [ ] Materialize the parsed video and an FFmpeg-extracted WAV under owner-scoped private object keys, add both asset rows in the same transaction, and dispatch the existing `asr` capability using the audio asset.
- [ ] Return `video_asset_id`, `source_audio_asset_id`, `transcription_task_id`, metadata, and channel from `POST /imports/douyin`.
- [ ] Add FFmpeg to both backend Docker image definitions.
- [ ] Run the import and security tests and verify GREEN.
- [ ] Commit with `feat(api): prepare douyin imports for mobile`.

## Task 3: Add the authenticated Flutter application gate

**Files:**
- Modify: `mobile/lib/app.dart`
- Modify: `mobile/lib/main.dart`
- Modify: `mobile/lib/features/auth/auth_provider.dart`
- Create: `mobile/lib/features/auth/auth_page.dart`
- Create: `mobile/test/auth/auth_gate_test.dart`

- [ ] Write Widget tests for session restoration, login, registration, validation, error retention, and logout.
- [ ] Run `flutter test --no-pub test/auth/auth_gate_test.dart` and verify RED.
- [ ] Add real providers for `AuthService` and `AuthNotifier`, check the stored session once, and show the existing shell only when authenticated.
- [ ] Keep an explicit test-only/local-preview override so existing visual tests can inject the shell without secure storage.
- [ ] Run auth and existing shell tests and verify GREEN.
- [ ] Commit with `feat(mobile): require backend authentication`.

## Task 4: Connect Douyin import, local upload, and remote libraries

**Files:**
- Create: `mobile/lib/features/imports/import_service.dart`
- Modify: `mobile/lib/features/assets/asset_service.dart`
- Modify: `mobile/lib/features/assets/asset_provider.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/prototype_fixtures.dart`
- Modify: `mobile/lib/features/prototype/prototype_shell.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_extract_page.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_library_pages.dart`
- Modify: `mobile/pubspec.yaml`
- Create: `mobile/test/imports/import_service_test.dart`
- Modify: `mobile/test/prototype/prototype_remote_coordinator_test.dart`
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`

- [ ] Write service tests for the import response and ASR task output text, plus store tests proving successful remote hydration replaces fixture projects/assets with an empty or populated backend result.
- [ ] Run focused tests and verify RED.
- [ ] Add `ImportService`, task polling, and file selection via `file_picker`; map uploaded/imported owned IDs into the draft as `sourceAudioAssetId`.
- [ ] Load real projects and assets after authentication and render loading, empty, retry, and populated states in project/resource pages.
- [ ] Keep fixtures only behind the explicit preview/test override; never mix them into authenticated results.
- [ ] Run focused tests and verify GREEN.
- [ ] Commit with `feat(mobile): connect import and remote libraries`.

## Task 5: Connect owned avatar/voice selection and generation

**Files:**
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/lib/features/projects/models/project.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_production_page.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`
- Modify: `mobile/test/projects/project_service_test.dart`
- Modify: `mobile/test/prototype/prototype_generation_test.dart`
- Modify: `mobile/test/prototype/prototype_module_pages_test.dart`

- [ ] Write failing tests for the real `/projects/{id}/rewrite` task, `final_video_url`, `output_asset_id`, owned integer avatar/voice IDs, generation progress, cancellation, failure, and retry.
- [ ] Run focused tests and verify RED.
- [ ] Save `source_audio_asset_id`, `voice_asset_id`, `voice_reference_text`, and `avatar_asset_id` in versioned project config and submit the exact `ProjectGenerateRequest`.
- [ ] Replace authenticated timer progress with task polling; keep timer generation only in explicit preview tests.
- [ ] Show actionable missing-resource and backend error messages without discarding the draft.
- [ ] Run focused tests and verify GREEN.
- [ ] Commit with `feat(mobile): run backend video generation`.

## Task 6: Download, share, and pass release gates

**Files:**
- Modify: `mobile/lib/features/assets/asset_service.dart`
- Modify: `mobile/lib/features/prototype/pages/prototype_generation_pages.dart`
- Modify: `mobile/pubspec.yaml`
- Modify: `mobile/test/assets/asset_service_test.dart`
- Modify: `mobile/test/prototype/prototype_generation_test.dart`

- [ ] Write failing tests that request `/assets/{output_asset_id}/download`, save to an application file, and expose that file to system sharing without persisting the signed URL.
- [ ] Run focused tests and verify RED.
- [ ] Download with progress into the app documents directory and share the local file through `share_plus`; report expiry or permission errors clearly.
- [ ] Run `dart format --output=none --set-exit-if-changed lib test`.
- [ ] Run `flutter analyze --no-pub --no-fatal-infos --no-fatal-warnings` and `flutter test --no-pub`.
- [ ] Run `python -m pytest backend/tests -q` and the focused GPU integration suite.
- [ ] Build `flutter build apk --release --dart-define=API_BASE_URL=https://api.huameiwenhua.cn` and record absolute path, size, SHA-256, package, and version.
- [ ] Commit with `test(mobile): verify authenticated creation flow`.

## Release blockers

The branch is not complete or deployable while any of these remain true:

- an authenticated page displays fixture project, asset, avatar, voice, generation, or result data;
- Douyin import returns only a public remote URL rather than owned asset IDs;
- rewrite calls `/ai/rewrite` or sends a task without sentences;
- generation completion has no durable `output_asset_id` and fresh download route;
- local upload cannot select video/audio files;
- any focused test, full backend/Flutter suite, static analysis, or release APK build fails;
- production deployment, database migration, formal endpoint switch, or merge is performed without separate user approval.
