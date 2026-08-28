# Douyin Import Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make server-accessible public Douyin short and long URLs reliably create a project and dispatch ASR without decompression or title-length failures.

**Architecture:** Keep the existing synchronous import pipeline, primary parser, yt-dlp fallback, and redirect-by-redirect SSRF guard. Add identity encoding to short-link expansion, fit only the display title to the existing database constraint while preserving full source metadata in `config_json`, and map persistence failures to a structured API response.

**Tech Stack:** Python 3.12, FastAPI, HTTPX, SQLAlchemy 2, PostgreSQL, pytest/pytest-asyncio, Flutter/Dio

---

## File map

- Modify `backend/app/imports/douyin/service.py`: send safe, uncompressed request headers while expanding short links.
- Modify `backend/app/imports/media.py`: constrain the display title and retain full Douyin source metadata.
- Modify `backend/app/imports/routes.py`: convert SQLAlchemy persistence failures into a stable structured response.
- Modify `backend/app/services/task_dispatcher.py`: avoid a fallible refresh after a successful task commit.
- Modify `backend/tests/imports/test_channel_fallback.py`: regress short-link request headers and final URL handling.
- Modify `backend/tests/imports/test_prepare_route.py`: regress long metadata persistence and database error mapping.
- Modify `mobile/lib/features/prototype/prototype_state.dart`: preserve unknown imported configuration fields when saving a draft.
- Modify `mobile/test/prototype/prototype_remote_coordinator_test.dart`: regress import-to-save preservation of Douyin source metadata.
- Verify `mobile/lib/features/imports/import_service.dart` and its existing tests: confirm `detail.message` is already surfaced.

### Task 1: Make short-link expansion avoid compressed response decoding

**Files:**
- Modify: `backend/app/imports/douyin/service.py:84-105`
- Test: `backend/tests/imports/test_channel_fallback.py`

- [ ] **Step 1: Write the failing short-link header test**

Add this test to `TestChannelFallback`:

```python
@pytest.mark.asyncio
async def test_expand_short_url_requests_identity_encoding(self, import_service):
    with patch(
        "app.imports.douyin.service.ssrf_guard.fetch_url",
        new_callable=AsyncMock,
    ) as mock_fetch:
        mock_fetch.return_value = MagicMock(
            url="https://www.douyin.com/video/7672355797250344649"
        )

        expanded = await import_service._expand_short_url(
            "https://v.douyin.com/R9uHcbwdh_0/"
        )

    assert expanded == "https://www.douyin.com/video/7672355797250344649"
    assert mock_fetch.await_args.kwargs["headers"] == {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile)",
        "Accept-Encoding": "identity",
    }
```

- [ ] **Step 2: Run the test and verify the current code fails**

Run from `backend`:

```powershell
python -m pytest tests/imports/test_channel_fallback.py::TestChannelFallback::test_expand_short_url_requests_identity_encoding -q
```

Expected: FAIL because `fetch_url()` receives no `headers` keyword.

- [ ] **Step 3: Add the minimum request headers**

Change the `fetch_url()` call in `_expand_short_url()` to:

```python
response = await ssrf_guard.fetch_url(
    client,
    short_url,
    max_redirects=self.max_redirects,
    headers={
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile)",
        "Accept-Encoding": "identity",
    },
)
```

Do not replace `ssrf_guard.fetch_url()` with `follow_redirects=True`.

- [ ] **Step 4: Run short-link and SSRF regression tests**

```powershell
python -m pytest tests/imports/test_channel_fallback.py tests/imports/test_url_policy.py tests/test_ssrf_guard.py tests/security/test_ssrf_protection.py -q
```

Expected: all collected tests PASS.

- [ ] **Step 5: Commit the short-link fix**

```powershell
git add backend/app/imports/douyin/service.py backend/tests/imports/test_channel_fallback.py
git commit -m "fix(import): stabilize Douyin short links"
```

### Task 2: Persist long Douyin metadata without exceeding the project title constraint

**Files:**
- Modify: `backend/app/imports/media.py:104-127`
- Test: `backend/tests/imports/test_prepare_route.py`

- [ ] **Step 1: Write the failing long-title persistence test**

Extend `test_prepare_douyin_import_creates_private_assets_project_and_asr` by replacing its direct `parsed_result()` argument with a result whose title is 300 Chinese characters, then assert the stored project data:

```python
result = parsed_result()
result.title = "长" * 300
result.description = "完整作品描述"
result.author = "测试作者"

prepared = await prepare_douyin_import(
    result=result,
    owner_user_id=test_user.id,
    db=db_session,
    storage=Storage(),
    downloader=download,
    extractor=extract,
)

project = await db_session.get(Project, prepared.project_id)
config = json.loads(project.config_json)
assert project.title == "长" * 255
assert config["source"] == {
    "platform": "douyin",
    "video_id": result.video_id,
    "title": "长" * 300,
    "description": "完整作品描述",
    "author": "测试作者",
}
```

Add `import json` at the top of the test file. Use a separate test if changing the existing success test would obscure its current assertions.

- [ ] **Step 2: Run the test and verify it fails**

```powershell
python -m pytest tests/imports/test_prepare_route.py -k "creates_private_assets_project_and_asr" -q
```

Expected: FAIL because the title is not constrained and `config_json` has no `source` metadata.

- [ ] **Step 3: Apply the existing database limit at the persistence boundary**

Change project construction in `prepare_douyin_import()` to:

```python
full_title = result.title or "抖音口播项目"
project = Project(
    owner_user_id=owner_user_id,
    title=full_title[:255],
    config_json=json.dumps(
        {
            "schema_version": 1,
            "script": "",
            "source_video_asset_id": video.id,
            "source_audio_asset_id": audio.id,
            "source": {
                "platform": "douyin",
                "video_id": result.video_id,
                "title": full_title,
                "description": result.description,
                "author": result.author,
            },
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ),
)
```

Keep the API response unchanged so it returns the full parsed title and description.

- [ ] **Step 4: Run media preparation tests**

```powershell
python -m pytest tests/imports/test_prepare_route.py -q
```

Expected: all tests PASS, including OSS cleanup tests.

- [ ] **Step 5: Commit metadata persistence**

```powershell
git add backend/app/imports/media.py backend/tests/imports/test_prepare_route.py
git commit -m "fix(import): retain long Douyin metadata"
```

### Task 3: Return a structured error if persistence still fails

**Files:**
- Modify: `backend/app/imports/routes.py:1-160`
- Test: `backend/tests/imports/test_prepare_route.py`

- [ ] **Step 1: Write the failing route error-mapping test**

Import `SQLAlchemyError` and add this dedicated route test:

```python
from sqlalchemy.exc import SQLAlchemyError

@pytest.mark.asyncio
async def test_douyin_route_maps_persistence_failure(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        raise SQLAlchemyError("database write failed")

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare)
    response = await client.post(
        "/imports/douyin",
        json={"share_text": "https://www.douyin.com/video/7672355797250344649"},
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 502
    assert response.json()["detail"] == {
        "code": "IMPORT_PERSIST_FAILED",
        "message": "抖音素材已解析，但项目保存失败，请重试",
        "retryable": False,
    }
```

- [ ] **Step 2: Run the route test and verify it fails with an unhandled exception**

```powershell
python -m pytest tests/imports/test_prepare_route.py::test_douyin_route_maps_persistence_failure -q
```

Expected: the SQLAlchemy case FAILS because the route does not catch it.

- [ ] **Step 3: Map SQLAlchemy failures without leaking database details**

Add imports and a module logger:

```python
import logging
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)
```

Add this handler before the generic media-preparation handler:

```python
except SQLAlchemyError as error:
    logger.error("Douyin import persistence failed: %s", type(error).__name__)
    raise HTTPException(
        status_code=502,
        detail={
            "code": "IMPORT_PERSIST_FAILED",
            "message": "抖音素材已解析，但项目保存失败，请重试",
            "retryable": False,
        },
    ) from None
```

- [ ] **Step 4: Run route and Flutter error-display tests**

```powershell
python -m pytest tests/imports/test_prepare_route.py -q
Set-Location ..\mobile
flutter test test/imports/import_service_test.dart test/prototype/prototype_module_pages_test.dart
```

Expected: all tests PASS. `ImportService._message()` already returns `detail.message`; no Flutter production change is expected.

- [ ] **Step 5: Commit structured error handling**

```powershell
git add backend/app/imports/routes.py backend/tests/imports/test_prepare_route.py
git commit -m "fix(import): expose Douyin persistence errors"
```

### Task 4: Run release-candidate verification

**Files:**
- No source changes expected.

- [ ] **Step 1: Run focused backend verification**

From `backend`:

```powershell
python -m pytest tests/imports -q
```

Expected: all import tests PASS.

- [ ] **Step 2: Run the complete backend suite**

```powershell
python -m pytest -q
```

Expected: all tests PASS with no failures or errors.

- [ ] **Step 3: Run static checks configured by the project**

```powershell
python -m mypy app
```

Expected: exit code 0. If the repository has pre-existing mypy failures, record the exact baseline and confirm no changed file introduces a new error.

- [ ] **Step 4: Verify the candidate diff and worktree**

```powershell
git diff --check HEAD~3..HEAD
git status --short
git log -4 --oneline
```

Expected: no whitespace errors; clean worktree; three focused implementation commits after the specification and plan commits.

### Task 5: Build and deploy only after the production approval gate

**Files:**
- Deployment artifacts only; no source changes expected.

- [ ] **Step 1: Build the existing backend production image as a candidate**

Run from the repository root:

```powershell
$candidateCommit = (git rev-parse HEAD).Trim()
docker build -f infra/ecs/Dockerfile.backend -t "kouboo-acceptance-backend:$candidateCommit" backend
docker image inspect --format '{{index .RepoTags 0}} {{.Id}}' "kouboo-acceptance-backend:$candidateCommit"
./scripts/deploy-ecs-acceptance.ps1 -Commit $candidateCommit
```

Expected: image build succeeds, the immutable image ID is recorded, and the ECS deployment script reports `Dry-run passed` without changing remote state.

- [ ] **Step 2: Report candidate commits, test evidence, image digest, and rollback target**

Do not alter ECS at this step. Obtain explicit user approval for production deployment, as required by `AGENTS.md`.

- [ ] **Step 3: After approval, deploy the immutable candidate to ECS**

Use the repository's isolated ECS deployment script with the existing protected environment file:

```powershell
$candidateCommit = (git rev-parse HEAD).Trim()
./scripts/deploy-ecs-acceptance.ps1 `
  -Commit $candidateCommit `
  -EnvFile 'D:\AI-Agent-Workspaces\kouboo\secrets\env.acceptance' `
  -Apply
```

Expected: a new versioned release appears only below `/opt/kouboo-acceptance/releases/$candidateCommit`; the isolated backend health check succeeds and logs show no startup or migration error. No database migration is required by this change.

- [ ] **Step 4: Run production E2E with both reported URLs**

Test:

```text
https://v.douyin.com/R9uHcbwdh_0/
https://www.douyin.com/video/7672355797250344649
```

Expected for each: authenticated `POST /imports/douyin` returns 202; response contains project, video asset, audio asset, and transcription task IDs; the ASR task completes; the mobile app displays non-placeholder transcription text.

- [ ] **Step 5: Record the result or roll back**

If either URL triggers a regression caused by this candidate, restore the recorded previous backend image and capture sanitized logs. Platform-denied content must return a structured platform-access error rather than a server 500.
