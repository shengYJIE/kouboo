# RTX Ephemeral Douyin ASR Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the existing Qwen3-4B and Whisper quality while moving Douyin media download and audio extraction from the synchronous ECS request path to an ephemeral RTX task path that leaves no media in OSS or on RTX.

**Architecture:** `POST /imports/douyin` keeps its legacy default but accepts `transcript_only=true`; that mode creates only a project and an asset-free `asr` task. The leased RTX Worker asks ECS for a freshly resolved CDN URL, performs a bounded SSRF-checked streaming download and FFmpeg extraction inside a temporary directory, reuses the preloaded Whisper adapter, and removes all media before task settlement. Flutter opts into the new mode and accepts nullable source asset IDs.

**Tech Stack:** FastAPI, SQLAlchemy 2, PostgreSQL, httpx, Python 3.11 `asyncio`/`ipaddress`/`tempfile`, FFmpeg, Whisper, Flutter/Dart, Dio, pytest, flutter_test.

---

## Scope, dependency graph, and conflict boundaries

This is a large cross-runtime change, executed inline in hard-gate order:

```text
Backend fast-import contract
  -> leased remote-source endpoint
    -> Worker secure streaming downloader
      -> Worker remote ASR + cleanup
        -> Flutter opt-in + nullable IDs
          -> full local verification + signed candidate APK
            -> separately approved isolated ECS/RTX E2E deployment
```

- Backend ownership: `backend/app/imports/*`, `backend/app/api/worker.py`, and their focused tests.
- Worker ownership: new `gpu_worker/worker/remote_media.py`, `task_handlers.py`, and focused tests. Existing `StorageClient.download_from_url` remains unchanged for OSS assets.
- Flutter ownership: import/rewrite service contracts and remote coordinator tests. Visual layout and generation workflow remain unchanged.
- No schema migration, new queue capability, new Python/Dart dependency, Qwen configuration change, historical OSS cleanup, production switch, or generated Windows plugin-file edit.
- Preserve the user's existing uncommitted changes in `mobile/windows/flutter/generated_plugin_registrant.cc` and `mobile/windows/flutter/generated_plugins.cmake`; never stage them.

## Hard gate 1: Backend transcript-only import contract

### Task 1: Add the fast import persistence path without changing legacy behavior

**Files:**
- Modify: `backend/app/imports/routes.py`
- Modify: `backend/app/imports/media.py`
- Modify: `backend/tests/imports/test_prepare_route.py`

- [ ] **Step 1: Add failing route tests for opt-in and backward compatibility**

Add tests that patch the parser and both preparation functions:

```python
@pytest.mark.asyncio
async def test_douyin_transcript_only_returns_null_assets(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare_remote(**kwargs):
        assert kwargs["result"].video_id == parsed_result().video_id
        return PreparedImport(31, None, None, 34)

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_remote_douyin_import", prepare_remote)
    response = await client.post(
        "/imports/douyin",
        json={
            "share_text": "https://www.douyin.com/video/7123456789012345678",
            "transcript_only": True,
        },
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 202
    assert response.json()["video_asset_id"] is None
    assert response.json()["source_audio_asset_id"] is None
    assert response.json()["transcription_task_id"] == 34


@pytest.mark.asyncio
async def test_douyin_without_transcript_only_keeps_legacy_assets(
    client, test_user, auth_headers, monkeypatch
):
    import app.imports.routes as routes

    async def parse(_self, _url):
        return parsed_result()

    async def prepare(**_kwargs):
        return PreparedImport(31, 32, 33, 34)

    monkeypatch.setattr(routes.DouyinImportService, "import_from_url", parse)
    monkeypatch.setattr(routes, "prepare_douyin_import", prepare)
    response = await client.post(
        "/imports/douyin",
        json={"share_text": "https://www.douyin.com/video/7123456789012345678"},
        headers=auth_headers(test_user.id),
    )

    assert response.status_code == 202
    assert response.json()["video_asset_id"] == 32
    assert response.json()["source_audio_asset_id"] == 33
```

- [ ] **Step 2: Run the route tests and confirm the intended failures**

Run:

```powershell
Set-Location backend
python -m pytest tests/imports/test_prepare_route.py -k "transcript_only or without_transcript_only" -v
```

Expected: failure because `transcript_only`, nullable response fields, or `prepare_remote_douyin_import` does not exist.

- [ ] **Step 3: Add a failing persistence test proving no Asset or OSS work occurs**

```python
@pytest.mark.asyncio
async def test_prepare_remote_douyin_import_creates_asset_free_asr_task(
    db_session, test_user
):
    from app.imports.media import prepare_remote_douyin_import

    result = parsed_result()
    prepared = await prepare_remote_douyin_import(
        result=result,
        owner_user_id=test_user.id,
        db=db_session,
    )

    project = await db_session.get(Project, prepared.project_id)
    task = await db_session.get(Task, prepared.transcription_task_id)
    config = json.loads(project.config_json)
    payload = json.loads(task.input_data)

    assert prepared.video_asset_id is None
    assert prepared.source_audio_asset_id is None
    assert await db_session.scalar(select(func.count(Asset.id))) == 0
    assert "source_video_asset_id" not in config
    assert "source_audio_asset_id" not in config
    assert result.video_url not in project.config_json
    assert payload == {
        "project_id": project.id,
        "language": "zh",
        "remote_douyin": {
            "canonical_url": f"https://www.douyin.com/video/{result.video_id}",
            "video_id": result.video_id,
        },
    }
```

- [ ] **Step 4: Run the persistence test and confirm it fails**

Run:

```powershell
Set-Location backend
python -m pytest tests/imports/test_prepare_route.py::test_prepare_remote_douyin_import_creates_asset_free_asr_task -v
```

Expected: import failure for the new preparation function.

- [ ] **Step 5: Implement the minimum transcript-only contract and persistence function**

In `media.py`, make only the returned asset IDs nullable and add a project/task-only function:

```python
@dataclass(frozen=True)
class PreparedImport:
    project_id: int
    video_asset_id: int | None
    source_audio_asset_id: int | None
    transcription_task_id: int


async def prepare_remote_douyin_import(
    *, result: ImportResult, owner_user_id: int, db: AsyncSession
) -> PreparedImport:
    canonical_url = f"https://www.douyin.com/video/{result.video_id}"
    full_title = result.title or "抖音口播项目"
    project = Project(
        owner_user_id=owner_user_id,
        title=full_title[:255],
        config_json=json.dumps(
            {
                "schema_version": 1,
                "script": "",
                "source": {
                    "platform": "douyin",
                    "video_id": result.video_id,
                    "canonical_url": canonical_url,
                    "title": full_title,
                    "description": result.description,
                    "author": result.author,
                },
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    )
    try:
        db.add(project)
        await db.flush()
        task = await TaskDispatcher(db, owner_user_id).dispatch(
            capability="asr",
            payload={
                "project_id": project.id,
                "language": "zh",
                "remote_douyin": {
                    "canonical_url": canonical_url,
                    "video_id": result.video_id,
                },
            },
            project_id=project.id,
            asset_ids=(),
        )
        return PreparedImport(project.id, None, None, task.id)
    except Exception:
        await db.rollback()
        raise
```

In `routes.py`:

```python
class DouyinImportRequest(BaseModel):
    share_text: str = Field(..., description="分享文本或链接")
    transcript_only: bool = False


class DouyinImportResponse(BaseModel):
    # existing metadata fields remain unchanged
    project_id: int
    video_asset_id: int | None
    source_audio_asset_id: int | None
    transcription_task_id: int
```

Select `prepare_remote_douyin_import` only when `request.transcript_only` is true. Keep the old assertion and old preparation function only in the legacy branch. In `prepare_uploaded_source`, assert `prepared.source_audio_asset_id is not None` before constructing its non-null response.

- [ ] **Step 6: Run the complete backend import test file**

Run:

```powershell
Set-Location backend
python -m pytest tests/imports/test_prepare_route.py -v
```

Expected: all tests pass, including legacy media upload cleanup tests.

- [ ] **Step 7: Commit hard gate 1**

```powershell
git add backend/app/imports/routes.py backend/app/imports/media.py backend/tests/imports/test_prepare_route.py
git commit -m "feat: add transcript-only Douyin import"
```

## Hard gate 2: Lease-scoped fresh Douyin source

### Task 2: Add the Worker-only remote-source endpoint and ASR project settlement

**Files:**
- Modify: `backend/app/api/worker.py`
- Modify: `backend/tests/test_worker.py`

- [ ] **Step 1: Add failing endpoint authorization and source-refresh tests**

Create a processing `asr` task with `remote_douyin`, a worker ID, and lease token, then cover these exact outcomes:

```python
@pytest.mark.asyncio
async def test_remote_source_requires_matching_processing_lease(
    client, processing_remote_asr_task, worker_headers
):
    response = await client.get(
        f"/worker/tasks/{processing_remote_asr_task.id}/remote-source",
        headers={**worker_headers, "X-Lease-Token": "wrong"},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_remote_source_reparses_canonical_url(
    client, processing_remote_asr_task, worker_headers, monkeypatch
):
    calls = []

    async def parse(_self, url):
        calls.append(url)
        result = parsed_result()
        result.video_id = "7123456789012345678"
        result.video_url = "https://cdn.example/video.mp4?token=fresh"
        return result

    monkeypatch.setattr(DouyinImportService, "import_from_url", parse)
    response = await client.get(
        f"/worker/tasks/{processing_remote_asr_task.id}/remote-source",
        headers=worker_headers,
    )

    assert response.status_code == 200
    assert calls == ["https://www.douyin.com/video/7123456789012345678"]
    assert response.json() == {
        "video_id": "7123456789012345678",
        "video_url": "https://cdn.example/video.mp4?token=fresh",
    }
```

Add separate assertions for non-processing state, wrong worker ID, an asset-backed ASR task, missing `remote_douyin`, and a reparsed video ID mismatch. Expected statuses are `403` when the processing lease/worker query does not match, `400` for wrong task input, and `502` for parser failure or source mismatch.

- [ ] **Step 2: Run the focused endpoint tests and confirm 404/failed collection**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_worker.py -k "remote_source" -v
```

Expected: failures because the route does not exist.

- [ ] **Step 3: Implement the endpoint by reusing the existing lease query pattern**

Import `BaseModel`, `DouyinImportService`, and the Douyin `ImportError`, then add a small response model and route:

```python
class RemoteSourceResponse(BaseModel):
    video_id: str
    video_url: str


@router.get(
    "/tasks/{task_id}/remote-source",
    response_model=RemoteSourceResponse,
)
async def worker_remote_source(
    task_id: int,
    x_worker_id: str = Header(...),
    x_lease_token: str = Header(...),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token),
):
    task = await db.scalar(
        select(Task).where(
            Task.id == task_id,
            Task.status == TaskStatus.PROCESSING,
            Task.worker_id == x_worker_id,
            Task.lease_token == x_lease_token,
        )
    )
    if task is None:
        raise HTTPException(status_code=403, detail="Worker lease does not match")
    payload = json.loads(task.input_data)
    remote = payload.get("remote_douyin")
    if task.required_capability != "asr" or not isinstance(remote, dict):
        raise HTTPException(status_code=400, detail="Task has no remote Douyin source")
    canonical_url = remote.get("canonical_url")
    expected_video_id = remote.get("video_id")
    if not isinstance(canonical_url, str) or not isinstance(expected_video_id, str):
        raise HTTPException(status_code=400, detail="Invalid remote Douyin source")
    try:
        result = await DouyinImportService().import_from_url(canonical_url)
    except ImportError as error:
        raise HTTPException(status_code=502, detail=error.code) from None
    if result.video_id != expected_video_id:
        raise HTTPException(status_code=502, detail="Douyin source changed")
    return RemoteSourceResponse(video_id=result.video_id, video_url=result.video_url)
```

Do not log `result.video_url`, persist it, or return it from any public user task API.

- [ ] **Step 4: Add a failing ASR settlement test**

```python
@pytest.mark.asyncio
async def test_remote_asr_completion_updates_project_script(
    client, db_session, processing_remote_asr_task, worker_complete_headers
):
    response = await client.post(
        f"/worker/tasks/{processing_remote_asr_task.id}/complete",
        json={
            "worker_id": processing_remote_asr_task.worker_id,
            "lease_token": processing_remote_asr_task.lease_token,
            "output_data": {"text": "真实识别文案", "segments": []},
        },
        headers=worker_complete_headers,
    )
    project = await db_session.get(Project, processing_remote_asr_task.project_id)
    assert response.status_code == 204
    assert json.loads(project.config_json)["script"] == "真实识别文案"
```

- [ ] **Step 5: Settle only remote ASR text into its owner-scoped project**

Add `_settle_remote_asr_output(db, task, output_data)` next to `_settle_generation_output`. It must return unchanged output for non-ASR or asset-backed ASR tasks, require a non-empty string `text`, load the project by both `id` and `owner_user_id`, update only `config["script"]`, serialize with `ensure_ascii=False`, and increment `project.config_version`. Call it after the conditional task update succeeds and before commit.

- [ ] **Step 6: Run Worker API and import regression suites**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_worker.py tests/imports/test_prepare_route.py -v
```

Expected: all tests pass and no token or signed URL appears in captured logs.

- [ ] **Step 7: Commit hard gate 2**

```powershell
git add backend/app/api/worker.py backend/tests/test_worker.py
git commit -m "feat: issue leased Douyin source URLs"
```

## Hard gate 3: RTX secure bounded streaming download

### Task 3: Implement a focused remote-media downloader using existing httpx

**Files:**
- Create: `gpu_worker/worker/remote_media.py`
- Create: `gpu_worker/tests/test_remote_media.py`

- [ ] **Step 1: Add failing tests for streaming, SSRF, limits, redirects, and cleanup**

Use `httpx.MockTransport`, an injected async resolver, and a temporary destination. The tests must assert:

```python
@pytest.mark.asyncio
async def test_download_streams_chunks_without_reading_response_content(tmp_path):
    chunks = [b"a" * 4, b"b" * 4]
    response = httpx.Response(200, content=ChunkStream(chunks))
    client = httpx.AsyncClient(transport=SingleResponseTransport(response))
    destination = tmp_path / "source.mp4"
    try:
        size = await download_remote_media(
            client,
            "https://cdn.example/source.mp4?secret=hidden",
            destination,
            cancel_check=lambda: False,
            resolver=global_resolver,
            peer_ip_getter=lambda _response: "93.184.216.34",
        )
    finally:
        await client.aclose()
    assert size == 8
    assert destination.read_bytes() == b"aaaabbbb"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "blocked_ip",
    ["127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.2", "::1"],
)
async def test_download_rejects_non_global_addresses(tmp_path, blocked_ip):
    async def resolver(_host):
        return {blocked_ip}
    with pytest.raises(RemoteMediaSecurityError):
        await download_remote_media(
            client,
            "https://cdn.example/source.mp4",
            tmp_path / "source.mp4",
            cancel_check=lambda: False,
            resolver=resolver,
        )
```

Also cover HTTP URLs, a redirect to a private address, more than five redirects, a private connected peer despite public DNS, declared and streamed sizes over 500 MiB, elapsed time over 120 seconds, cancellation between chunks, 403/404 status exposure by numeric code only, partial-file removal on every exception, and absence of query parameters in log records.

- [ ] **Step 2: Run the new suite and confirm the module is missing**

Run:

```powershell
Set-Location gpu_worker
python -m pytest tests/test_remote_media.py -v
```

Expected: collection failure because `worker.remote_media` does not exist.

- [ ] **Step 3: Implement the downloader with standard-library validation**

`remote_media.py` exports:

```python
MAX_BYTES = 500 * 1024 * 1024
MAX_REDIRECTS = 5
TOTAL_TIMEOUT_SECONDS = 120
CHUNK_SIZE = 1024 * 1024


class RemoteMediaError(RuntimeError):
    pass


class RemoteMediaSecurityError(RemoteMediaError):
    pass


class RemoteMediaHTTPError(RemoteMediaError):
    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f"Remote media returned HTTP {status_code}")


async def resolve_ips(host: str) -> set[str]:
    records = await asyncio.to_thread(socket.getaddrinfo, host, 443, type=socket.SOCK_STREAM)
    return {record[4][0] for record in records}


def require_global_ip(value: str) -> None:
    if not ipaddress.ip_address(value).is_global:
        raise RemoteMediaSecurityError("Remote media address is not public")
```

`download_remote_media(...)` must use `urlsplit`, allow only `https`, reject credentials and missing hosts, validate every resolved address before each request, set `follow_redirects=False`, validate the actual socket peer via the injected/default `peer_ip_getter`, follow only HTTP 301/302/303/307/308 with `urljoin`, stream through `response.aiter_bytes(CHUNK_SIZE)`, check cancellation before the request and after every chunk, enforce `Content-Length` and accumulated byte limits, wrap the whole redirect/download loop in `asyncio.timeout(TOTAL_TIMEOUT_SECONDS)`, and unlink the partial destination in `except BaseException` before re-raising. Logging may include only `scheme://host/path`.

- [ ] **Step 4: Run remote-media tests, then Worker unit regressions**

Run:

```powershell
Set-Location gpu_worker
python -m pytest tests/test_remote_media.py -v
python -m pytest tests/test_storage.py tests/test_task_handlers.py tests/test_runner.py -v
```

Expected: all tests pass; the old OSS download path remains unchanged.

- [ ] **Step 5: Commit hard gate 3**

```powershell
git add gpu_worker/worker/remote_media.py gpu_worker/tests/test_remote_media.py
git commit -m "feat: stream remote media safely on Worker"
```

## Hard gate 4: Remote ASR and guaranteed ephemeral cleanup

### Task 4: Add the remote branch to the existing ASR handler

**Files:**
- Modify: `gpu_worker/worker/task_handlers.py`
- Modify: `gpu_worker/tests/test_task_handlers.py`
- Modify: `gpu_worker/tests/test_runner.py`

- [ ] **Step 1: Add failing tests for fresh URL retry and preloaded Whisper reuse**

Build a `HandlerContext` with mocked backend client, cancel check, and `models={"asr": adapter}`. Assert the handler:

```python
@pytest.mark.asyncio
async def test_remote_asr_refreshes_403_once_and_reuses_adapter(tmp_path, monkeypatch):
    adapter = Mock()
    adapter.transcribe.return_value = whisper_result("真实文案")
    backend = AsyncMock()
    backend.get.side_effect = [
        httpx.Response(200, json={"video_url": "https://cdn.example/old.mp4"}),
        httpx.Response(200, json={"video_url": "https://cdn.example/new.mp4"}),
    ]
    download = AsyncMock(side_effect=[RemoteMediaHTTPError(403), 100])
    monkeypatch.setattr(task_handlers, "download_remote_media", download)
    monkeypatch.setattr(task_handlers, "_extract_remote_audio", lambda *_args: None)
    ctx = remote_context(tmp_path, backend=backend, adapter=adapter)

    result = await handle_asr(ctx, remote_input())

    assert result["text"] == "真实文案"
    assert backend.get.await_count == 2
    assert download.await_count == 2
    adapter.transcribe.assert_called_once()
```

Add a second test proving non-403/404 failures are not refreshed, and a third proving the second 403/404 ends the task.

- [ ] **Step 2: Add failing cleanup tests for every terminal path**

Parameterize success, downloader failure, FFmpeg failure, Whisper failure, cancellation during download, and lease loss after Whisper. Record the temporary `douyin-*` directory from patched collaborators and assert after the handler returns/raises:

```python
assert not temporary_directory.exists()
assert not (temporary_directory / "source.mp4").exists()
assert not (temporary_directory / "source.wav").exists()
```

In `test_runner.py`, assert `_complete_task` is invoked only after the handler's temporary files and task workspace are absent.

- [ ] **Step 3: Run the focused handler tests and confirm failures**

Run:

```powershell
Set-Location gpu_worker
python -m pytest tests/test_task_handlers.py -k "remote_asr or ephemeral" -v
python -m pytest tests/test_runner.py -k "cleanup" -v
```

Expected: failures because `handle_asr` still requires `asset_id`.

- [ ] **Step 4: Implement the remote branch and retain the legacy branch verbatim**

Add a lease-scoped source fetcher:

```python
async def _fetch_remote_source(ctx: HandlerContext) -> str:
    if ctx.backend_client is None or not ctx.worker_id or not ctx.lease_token:
        raise RuntimeError("remote ASR requires Worker identity")
    response = await ctx.backend_client.get(
        f"/worker/tasks/{ctx.task_id}/remote-source",
        headers={
            "X-Worker-ID": ctx.worker_id,
            "X-Lease-Token": ctx.lease_token,
        },
    )
    response.raise_for_status()
    value = response.json().get("video_url")
    if not isinstance(value, str):
        raise RuntimeError("remote-source response has no video URL")
    return value
```

For `remote_douyin`, require `ctx.models["asr"]`, create `TemporaryDirectory(prefix="douyin-", dir=ctx.workspace)`, use only `source.mp4` and `source.wav`, refresh `remote-source` at most once on `RemoteMediaHTTPError` 403/404, run the existing FFmpeg helper through `asyncio.to_thread` with `-vn -ac 1 -ar 16000 -c:a pcm_s16le`, call the injected adapter, and check `ctx.cancel_check()` before download, between chunks through the downloader callback, after FFmpeg, and after Whisper. Exit the temporary-directory context before serializing/returning the text result. Keep the existing `asset_id` path and its lazy adapter fallback unchanged.

- [ ] **Step 5: Run all Worker unit tests**

Run:

```powershell
Set-Location gpu_worker
python -m pytest tests/test_remote_media.py tests/test_task_handlers.py tests/test_storage.py tests/test_runner.py tests/test_worker_protocol.py -v
```

Expected: all tests pass; no model download or real GPU test is invoked.

- [ ] **Step 6: Commit hard gate 4**

```powershell
git add gpu_worker/worker/task_handlers.py gpu_worker/tests/test_task_handlers.py gpu_worker/tests/test_runner.py
git commit -m "feat: transcribe ephemeral Douyin media"
```

## Hard gate 5: Flutter opt-in and nullable source assets

### Task 5: Make the production App use transcript-only imports

**Files:**
- Modify: `mobile/lib/features/imports/import_service.dart`
- Modify: `mobile/lib/features/projects/project_service.dart`
- Modify: `mobile/test/imports/import_service_test.dart`
- Modify: `mobile/test/projects/project_service_test.dart`
- Modify: `mobile/test/prototype/prototype_remote_coordinator_test.dart`

- [ ] **Step 1: Change import tests first**

Update the mocked request and response:

```dart
when(apiClient.post<Map<String, dynamic>>(
  '/imports/douyin',
  data: {
    'share_text': 'https://v.douyin.com/example/',
    'transcript_only': true,
  },
  options: anyNamed('options'),
)).thenAnswer((_) async => Response<Map<String, dynamic>>(
  requestOptions: RequestOptions(path: '/imports/douyin'),
  statusCode: 202,
  data: {
    'video_id': '7123',
    'title': '公开口播样本',
    'project_id': 31,
    'video_asset_id': null,
    'source_audio_asset_id': null,
    'transcription_task_id': 34,
  },
));

expect(result.videoAssetId, isNull);
expect(result.sourceAudioAssetId, isNull);
```

Add a coordinator assertion that a completed import sets the real script and leaves both draft source asset IDs null, can call remote Qwen rewrite, and saves config without either source asset key.

- [ ] **Step 2: Add polling-default tests without a new Dart dependency**

Keep functional polling tests on the existing injected `Duration.zero`. Add one default-interval smoke test per service: return `processing` once and `completed` next, measure with `Stopwatch`, and assert the elapsed time is at least 900 ms and below 1800 ms. These two one-second tests directly distinguish the new default from the old two-second default without adding `fake_async` or another package.

- [ ] **Step 3: Run focused Flutter tests and confirm type/request failures**

Run:

```powershell
Set-Location mobile
flutter test test/imports/import_service_test.dart test/projects/project_service_test.dart test/prototype/prototype_remote_coordinator_test.dart
```

Expected: failures because the request lacks `transcript_only` and `DouyinImportResult` rejects null IDs.

- [ ] **Step 4: Implement the nullable contract and one-second polling**

```dart
final int? videoAssetId;
final int? sourceAudioAssetId;

videoAssetId: (json['video_asset_id'] as num?)?.toInt(),
sourceAudioAssetId: (json['source_audio_asset_id'] as num?)?.toInt(),
```

Send:

```dart
data: {'share_text': shareText, 'transcript_only': true},
```

Change only the default intervals for `waitForTranscription` and `pollRewriteTask` from `Duration(seconds: 2)` to `Duration(seconds: 1)`. Do not change Qwen request fields, model configuration, timeouts, generation validation, or local upload behavior.

- [ ] **Step 5: Run Flutter tests and static analysis**

Run:

```powershell
Set-Location mobile
flutter test
flutter analyze
```

Expected: all tests pass and analysis reports no issues.

- [ ] **Step 6: Commit hard gate 5**

```powershell
git add mobile/lib/features/imports/import_service.dart mobile/lib/features/projects/project_service.dart mobile/test/imports/import_service_test.dart mobile/test/projects/project_service_test.dart mobile/test/prototype/prototype_remote_coordinator_test.dart
git commit -m "feat: use transcript-only Douyin imports"
```

## Hard gate 6: Unified candidate verification and artifact

### Task 6: Verify the complete code candidate without deploying it

**Files:**
- No source changes expected
- Build output: `mobile/build/app/outputs/flutter-apk/app-release.apk`

- [ ] **Step 1: Verify backend tests and typing**

```powershell
Set-Location backend
python -m pytest -v
python -m mypy app
```

Expected: all backend tests pass and mypy reports no errors.

- [ ] **Step 2: Verify Worker tests without real-model markers**

```powershell
Set-Location gpu_worker
python -m pytest -m "not real_model" -v
```

Expected: all selected Worker tests pass. Qwen3-4B adapter names, preload code, and generation settings have no diff.

- [ ] **Step 3: Verify Flutter and build the signed release candidate**

Use the already approved secure release signing setup; do not print keystore properties or passwords:

```powershell
Set-Location mobile
flutter test
flutter analyze
flutter build apk --release --dart-define=API_BASE_URL=https://huameiwenhua.cn/api/v1
```

Expected: tests and analysis pass; `mobile/build/app/outputs/flutter-apk/app-release.apk` exists and is non-empty.

- [ ] **Step 4: Confirm the diff and protect unrelated generated files**

```powershell
git status --short
git diff --check
git diff 9cc2fd7 -- backend gpu_worker mobile/lib mobile/test docs/superpowers/plans
```

Expected: no whitespace errors, no secret material, no dependency or Qwen configuration changes, and the two pre-existing Windows generated-file changes remain unstaged.

- [ ] **Step 5: Commit only if verification created an intentional tracked metadata change**

The normal expected result is no commit. If Flutter changes only generated Windows plugin files, preserve them unstaged and do not include them.

## Hard gate 7: Separately approved isolated ECS/RTX end-to-end acceptance

This gate changes services on the ECS/RTX hosts and therefore requires fresh explicit deployment approval after hard gate 6 evidence is reported. It must not be inferred from approval of this implementation plan.

Once approved, deploy the exact verified backend/Worker commits to isolated candidate ports/processes, install the exact candidate APK, and run the same production Douyin long link three times. Record only non-secret timings and object/file counts:

```text
API 202 latency
task claim latency
RTX download + FFmpeg + Whisper latency
App editor-visible latency
Qwen3-4B rewrite latency
new media OSS object count
RTX douyin-* file count one second after terminal state
backend/PostgreSQL/Redis/Caddy/Worker health
```

Pass only when the median API response is at most 2 seconds, the 21 MB sample reaches the editor within 35 seconds and no more than 60% of the old median, no media OSS object is created, no temporary media remains one second after every terminal path, Qwen3-4B remains unchanged, and all services are healthy. Stop the candidate and retain the old production path if any threshold fails. Production entry switching remains a separate approval after this acceptance report.
