# Kouboo Mobile Backend Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the approved APK visual prototype while connecting authentication, projects, assets, rewrite tasks, generation tasks, and downloads to the real Kouboo backend.

**Architecture:** Normalize the backend contract in the existing Flutter service layer, then use one `RemoteCoordinator` to map remote models into `PrototypeState`. Store subtitle, scene, PIP, cover, and production settings in versioned project `config_json`; keep fixture mode as an explicit local fallback.

**Tech Stack:** FastAPI, Pydantic 2, SQLAlchemy 2, PostgreSQL tests, Flutter/Dart, Riverpod, Dio, Flutter Test, Android release APK.

---

## Scope and file ownership

Backend work is limited to the project update and rewrite routes plus their tests:

- Modify: `backend/app/schemas/project.py`
- Modify: `backend/app/api/projects.py`
- Modify: `backend/tests/test_projects.py`
- Create: `backend/tests/projects/test_rewrite_route.py`

Flutter contract and bootstrap work is limited to:

- Modify: `mobile/lib/core/api/api_client.dart`
- Modify: `mobile/lib/core/auth/session_store.dart`
- Modify: `mobile/lib/main.dart`
- Modify: `mobile/lib/app.dart`
- Modify: `mobile/lib/features/auth/auth_service.dart`
- Modify: `mobile/lib/features/projects/models/project.dart`
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/lib/features/assets/asset_service.dart`
- Modify: `mobile/lib/features/assets/asset_provider.dart`
- Create: `mobile/lib/features/prototype/remote_coordinator.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/prototype_shell.dart`

Flutter tests are added or updated only in:

- Modify: `mobile/test/core/api_client_test.dart`
- Modify: `mobile/test/auth/auth_service_test.dart`
- Create: `mobile/test/projects/project_service_test.dart`
- Create: `mobile/test/assets/asset_service_test.dart`
- Create: `mobile/test/prototype/remote_coordinator_test.dart`
- Modify: `mobile/test/prototype/prototype_shell_test.dart`

No fixture page is redesigned and no unrelated infrastructure file is changed.

## Task 1: Add the minimum backend project contract

**Files:**
- Modify: `backend/app/schemas/project.py`
- Modify: `backend/app/api/projects.py`
- Test: `backend/tests/test_projects.py`

- [ ] **Step 1: Write failing project update tests.**

Add tests that create a project with `config_version == 1`, then assert:

```python
response = await client.patch(
    f"/projects/{project.id}",
    json={"config_json": '{"schema_version": 1, "script": "新文案"}',
          "config_version": 1},
    headers=auth_headers,
)
assert response.status_code == 200
assert response.json()["config_version"] == 2
assert json.loads(response.json()["config_json"])["script"] == "新文案"
```

Also add assertions for a stale `config_version` returning 409, a nonexistent project returning 404, and another user's project returning 404.

- [ ] **Step 2: Run the focused tests and verify failure.**

Run:

```powershell
python -m pytest backend/tests/test_projects.py -k "update or config_version" -q
```

Expected: FAIL because `PATCH /projects/{id}` is not registered.

- [ ] **Step 3: Add `ProjectUpdateRequest` and the PATCH route.**

In `backend/app/schemas/project.py`, add:

```python
class ProjectUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    config_json: str | None = None
    config_version: int = Field(ge=1)

    @field_validator("config_json")
    @classmethod
    def validate_config_json(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parsed = json.loads(value)
        if not isinstance(parsed, dict):
            raise ValueError("config_json must be a JSON object")
        return value
```

In `backend/app/api/projects.py`, use `get_user_project`, compare `project.config_version` with the request version, update only provided fields, increment the version once, commit, refresh, and return `ProjectResponse`. Raise HTTP 409 on version mismatch. When `config_json` contains `avatar_asset_id`, `voice_asset_id`, or `source_audio_asset_id`, query active assets owned by `current_user.id`; reject missing or foreign IDs with 404.

- [ ] **Step 4: Run the focused tests and verify pass.**

Run:

```powershell
python -m pytest backend/tests/test_projects.py -k "update or config_version" -q
```

Expected: all selected tests PASS.

- [ ] **Step 5: Commit the backend project contract.**

```powershell
git add backend/app/schemas/project.py backend/app/api/projects.py backend/tests/test_projects.py
git commit -m "feat(api): add versioned project updates"
```

## Task 2: Expose AI rewrite through the existing task dispatcher

**Files:**
- Modify: `backend/app/api/projects.py`
- Create: `backend/tests/projects/test_rewrite_route.py`

- [ ] **Step 1: Write the failing rewrite route tests.**

Test `POST /projects/{id}/rewrite` with an owned project and assert a 202 response containing an integer `task_id`; assert a foreign project returns 404 and no task is created. Patch the dispatcher or `CopyService` in the test so no GPU work is required.

- [ ] **Step 2: Run the focused tests and verify failure.**

```powershell
python -m pytest backend/tests/projects/test_rewrite_route.py -q
```

Expected: FAIL with 404 because the public route does not exist.

- [ ] **Step 3: Add the route using `CopyService`.**

Resolve the owned project first, instantiate the existing task dispatcher with the authenticated user and database session, call `CopyService(task_dispatcher).rewrite_project(project_id)`, and return the existing `TaskResponse` model with HTTP 202. Do not accept remote URLs or arbitrary owner IDs from the client.

- [ ] **Step 4: Run rewrite and backend regression tests.**

```powershell
python -m pytest backend/tests/projects/test_rewrite_route.py backend/tests/projects/test_task_dispatch.py backend/tests/test_projects.py -q
```

Expected: all selected tests PASS.

- [ ] **Step 5: Commit the rewrite route.**

```powershell
git add backend/app/api/projects.py backend/tests/projects/test_rewrite_route.py
git commit -m "feat(api): expose project rewrite task"
```

## Task 3: Normalize Flutter API configuration and authentication

**Files:**
- Modify: `mobile/lib/core/api/api_client.dart`
- Modify: `mobile/lib/core/auth/session_store.dart`
- Modify: `mobile/lib/main.dart`
- Modify: `mobile/lib/app.dart`
- Modify: `mobile/lib/features/auth/auth_service.dart`
- Test: `mobile/test/core/api_client_test.dart`
- Test: `mobile/test/auth/auth_service_test.dart`

- [ ] **Step 1: Add failing tests for the production default, override, and token-only response.**

Assert `defaultApiBaseUrl` is `https://api.huameiwenhua.cn`, a test constructor accepts `https://candidate.example`, auth calls use `/auth/login` and `/auth/register`, and a backend `TokenResponse` containing only `access_token`, `refresh_token`, and `token_type` parses successfully.

- [ ] **Step 2: Run the focused Flutter tests and verify failure.**

```powershell
cd mobile
flutter test test/core/api_client_test.dart test/auth/auth_service_test.dart
```

Expected: FAIL on the old host, `/api` paths, and required `user_id/email` fields.

- [ ] **Step 3: Implement the smallest configuration and auth changes.**

Define:

```dart
const defaultApiBaseUrl = 'https://api.huameiwenhua.cn';
final configuredApiBaseUrl = const String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: defaultApiBaseUrl,
);
```

Use `configuredApiBaseUrl` in `apiClientProvider`, change refresh/register/login/logout to the backend paths, and make `AuthResponse.userId/email` optional. Preserve the login email locally; derive only the non-sensitive JWT `sub` claim for the local display ID when the backend response omits it. Never log the token.

Initialize `SessionStore` once in `mobile/lib/main.dart`:

```dart
WidgetsFlutterBinding.ensureInitialized();
final prefs = await SharedPreferences.getInstance();
runApp(ProviderScope(
  overrides: [sessionStoreProvider.overrideWithValue(SessionStore(prefs: prefs))],
  child: const KoubooApp(),
));
```

Remove the `UnimplementedError` provider fallback. Keep test construction injectable through provider overrides.

- [ ] **Step 4: Run formatting, focused tests, and static analysis.**

```powershell
cd mobile
dart format --set-exit-if-changed lib test
flutter test test/core/api_client_test.dart test/auth/auth_service_test.dart
flutter analyze
```

Expected: format exits 0, focused tests PASS, analyzer reports no errors.

- [ ] **Step 5: Commit the API/auth bootstrap.**

```powershell
git add mobile/lib/core/api/api_client.dart mobile/lib/core/auth/session_store.dart mobile/lib/main.dart mobile/lib/app.dart mobile/lib/features/auth/auth_service.dart mobile/test/core/api_client_test.dart mobile/test/auth/auth_service_test.dart
git commit -m "feat(mobile): configure production API and auth"
```

## Task 4: Normalize projects, sentences, assets, and uploads

**Files:**
- Modify: `mobile/lib/features/projects/models/project.dart`
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/lib/features/assets/asset_service.dart`
- Modify: `mobile/lib/features/assets/asset_provider.dart`
- Test: `mobile/test/projects/project_service_test.dart`
- Test: `mobile/test/assets/asset_service_test.dart`

- [ ] **Step 1: Write failing contract tests.**

Use Dio adapters with these fixtures:

```json
[{"id": 7, "title": "测试项目", "config_json": "{\"schema_version\":1}", "config_version": 1, "output_asset_id": null, "output_expires_at": null, "created_at": "2026-08-10T00:00:00Z", "updated_at": "2026-08-10T00:00:00Z"}]
```

Assert project IDs remain integers, arrays parse without a wrapper, `PATCH /projects/7` sends `config_version`, sentence updates use `PATCH` and `position`, and asset upload first posts `{filename, asset_type, mime_type, size_bytes}` to `/assets`, then PUTs file bytes to the returned `upload_url`.

- [ ] **Step 2: Run focused tests and verify failure.**

```powershell
cd mobile
flutter test test/projects/project_service_test.dart test/assets/asset_service_test.dart
```

Expected: FAIL on wrapper parsing, string casts, `/api` paths, and nonexistent chunk routes.

- [ ] **Step 3: Implement real response models and service paths.**

Replace the project model fields with `int id`, `String title`, raw `configJson`, `int configVersion`, nullable output asset metadata, and a `ProjectDraftConfig` serializer. Make `getProjects()` parse `List<dynamic>` and return a list, not a pagination wrapper. Add `updateProject(int, {title, configJson, configVersion})`, `rewriteProject(int)`, `generateVideo(int, GenerateRequest)`, and `getTask(int)` using the backend request/response fields.

Replace `AssetService.uploadAsset` with the existing backend contract: create the asset record via `POST /assets`, stream the local file with Dio `PUT` to the returned presigned URL, report progress, and return the integer `asset_id`. Remove calls to `/api/assets/upload/*`; do not add credentials to the presigned request. Keep delete/list/download paths under `/assets`.

- [ ] **Step 4: Run focused tests and static analysis.**

```powershell
cd mobile
dart format --set-exit-if-changed lib test
flutter test test/projects/project_service_test.dart test/assets/asset_service_test.dart
flutter analyze
```

Expected: all selected tests PASS and analyzer has no errors.

- [ ] **Step 5: Commit the contract normalization.**

```powershell
git add mobile/lib/features/projects/models/project.dart mobile/lib/features/projects/project_service.dart mobile/lib/features/assets/asset_service.dart mobile/lib/features/assets/asset_provider.dart mobile/test/projects/project_service_test.dart mobile/test/assets/asset_service_test.dart
git commit -m "feat(mobile): align project and asset contracts"
```

## Task 5: Add the remote coordinator without changing the visual pages

**Files:**
- Create: `mobile/lib/features/prototype/remote_coordinator.dart`
- Modify: `mobile/lib/features/prototype/prototype_state.dart`
- Modify: `mobile/lib/features/prototype/prototype_shell.dart`
- Modify: `mobile/lib/app.dart`
- Test: `mobile/test/prototype/remote_coordinator_test.dart`
- Test: `mobile/test/prototype/prototype_shell_test.dart`

- [ ] **Step 1: Write failing coordinator tests.**

Cover:

1. no session → `localTrial` and fixture state unchanged;
2. successful project/assets load → remote IDs and draft fields map into `PrototypeState`;
3. save failure → `sync == failed` while `draft.script` and scene values remain unchanged;
4. version conflict → no automatic overwrite;
5. task status mapping for pending, processing, completed, failed, and timeout.

- [ ] **Step 2: Run the focused tests and verify failure.**

```powershell
cd mobile
flutter test test/prototype/remote_coordinator_test.dart
```

Expected: FAIL because `RemoteCoordinator` and remote metadata do not exist.

- [ ] **Step 3: Implement `RemoteCoordinator` and explicit state metadata.**

Add only these state fields: `mode`, `remoteProjectId`, `configVersion`, `syncStatus`, and `syncError`. Serialize all approved visual fields under `schema_version: 1`; deserialize unknown optional fields without replacing local defaults. Expose methods `initialize()`, `saveDraft()`, `rewriteDraft()`, `generate()`, `refreshTask()`, and `retrySync()`.

`initialize()` must call the services only after a valid Session; catch connection errors into local-trial/offline state; never replace a non-empty local draft with an error result. `generate()` must refuse to submit until the four required asset/input IDs are present.

- [ ] **Step 4: Wire the coordinator into the existing shell.**

Create it through Riverpod providers and invoke `initialize()` from the existing app/shell lifecycle. Keep all existing page constructors, callbacks, tab destinations, and fixture defaults. Add only small status/retry affordances where the current page already exposes generation or save feedback.

- [ ] **Step 5: Run widget and coordinator tests.**

```powershell
cd mobile
flutter test test/prototype/remote_coordinator_test.dart test/prototype/prototype_shell_test.dart test/prototype/prototype_generation_test.dart
```

Expected: all selected tests PASS and existing visual assertions remain unchanged.

- [ ] **Step 6: Commit the coordinator integration.**

```powershell
git add mobile/lib/features/prototype/remote_coordinator.dart mobile/lib/features/prototype/prototype_state.dart mobile/lib/features/prototype/prototype_shell.dart mobile/lib/app.dart mobile/test/prototype/remote_coordinator_test.dart mobile/test/prototype/prototype_shell_test.dart
git commit -m "feat(mobile): connect prototype state to remote backend"
```

## Task 6: Run G0–G2 full verification

**Files:**
- No new production files.
- Test evidence: `backend/` and `mobile/` command logs.

- [ ] **Step 1: Run the backend complete suite.**

```powershell
python -m pytest backend/tests -q
```

Expected: exit 0 with all backend tests passing.

- [ ] **Step 2: Run the Flutter complete suite.**

```powershell
cd mobile
dart format --set-exit-if-changed lib test
flutter analyze
flutter test
```

Expected: all commands exit 0; analyzer has no errors or warnings introduced by this plan.

- [ ] **Step 3: Verify working tree boundaries.**

```powershell
git status --short --branch
git diff --check HEAD~4..HEAD
```

Expected: only the committed backend/mobile integration files are changed; `.tmp-android-sdk/`, `gpu_worker_deployment_status.md`, and `ssh_config_temp` remain untouched and untracked.

## Task 7: Run G3 real API E2E against the candidate environment

**Files:**
- Create: `docs/reports/2026-08-10-mobile-backend-e2e.md`
- Do not store credentials in the report.

- [ ] **Step 1: Build a candidate APK with an explicit base URL.**

```powershell
cd mobile
flutter build apk --release --dart-define=API_BASE_URL=https://api.huameiwenhua.cn
```

Expected: release APK exists under `mobile/build/app/outputs/flutter-apk/`.

- [ ] **Step 2: Run the API E2E flow with a disposable test account and known safe assets.**

Record only timestamps, endpoint status codes, task IDs, project IDs, output asset IDs, and file probes. Execute registration/login, project creation, asset upload, config save, generation, task polling, download URL retrieval, and FFmpeg probe. Run the same read/download checks with a second user and record 404/403 isolation results.

- [ ] **Step 3: Write the evidence report.**

The report must include commit, APK path, API base URL, exact commands, pass/fail per G3 criterion, task terminal status, downloaded file size, and `ffprobe` output summary. Redact email addresses, tokens, signed URLs, and source file names if they reveal private data.

- [ ] **Step 4: Commit only the redacted report.**

```powershell
git add docs/reports/2026-08-10-mobile-backend-e2e.md
git commit -m "test(mobile): record candidate backend e2e"
```

## Task 8: Run G4 APK install and final acceptance

**Files:**
- Create: `docs/reports/2026-08-10-mobile-backend-acceptance.md`

- [ ] **Step 1: Install the release APK on the approved Android emulator.**

```powershell
adb install -r mobile/build/app/outputs/flutter-apk/app-release.apk
```

Expected: `Success`.

- [ ] **Step 2: Run the mobile smoke path.**

Verify launch, local fixture mode, login, remote project load, full-script edit, save/retry, offline preservation, generation progress, failure display, completed download entry, and return to the home modules. Capture screenshots or logcat only when needed to explain a failure.

- [ ] **Step 3: Record the final acceptance evidence.**

Include APK absolute path, Git commit, `flutter analyze` result, `flutter test` count, backend test result, G0–G4 status, known limitations (single presigned upload, no formal iOS/Harmony build in this Windows session), and release blockers.

- [ ] **Step 4: Verify final status before claiming completion.**

```powershell
git status --short --branch
git log -6 --oneline
```

Expected: no accidental edits to user files and all required commits/reports present.
