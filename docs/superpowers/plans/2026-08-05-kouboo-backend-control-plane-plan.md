# Kouboo Backend Control Plane Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement capability-aware task scheduling, persisted project/sentence versioning, dependency invalidation, and seven-day output cleanup with truthful security and fault tests.

**Architecture:** Extend the existing SQLAlchemy models and polling Worker API instead of introducing a second queue. Backend services enqueue typed tasks; workers claim only tasks matching their registered capabilities and lease token; project edits increment explicit dependency versions; cleanup deletes expired generated outputs while preserving source assets.

**Tech Stack:** Python 3.11, FastAPI, Pydantic 2, SQLAlchemy 2 async, Alembic, PostgreSQL/SQLite tests, Redis, pytest/httpx.

---

### Task 1: Restore a clean backend collection baseline

**Files:**
- Modify: `backend/tests/conftest.py`
- Modify: `backend/tests/security/test_ssrf_protection.py`
- Modify: `backend/tests/security/test_fault_injection.py`
- Modify: `backend/tests/security/test_logging_security.py`
- Modify: `backend/tests/security/test_tenant_isolation.py`
- Modify: `backend/app/services/ssrf_guard.py`
- Modify: `backend/app/imports/douyin/service.py`

- [ ] **Step 1: Reproduce complete collection errors**

Run:

```powershell
python -m pytest backend/tests --collect-only -q
```

Expected before fixes: non-zero exit if collection errors remain; copy exact tracebacks into the G0 evidence log.

- [ ] **Step 2: Replace empty acceptance bodies with deterministic failing assertions**

For every security/fault test whose body is only `pass`, write a boundary-focused assertion. Example for DNS rebinding:

```python
@pytest.mark.asyncio
async def test_ssrf_blocks_dns_rebinding(monkeypatch):
    answers = iter([["93.184.216.34"], ["127.0.0.1"]])
    monkeypatch.setattr(ssrf_guard, "resolve_host", lambda _host: next(answers))
    await ssrf_guard.validate_initial_url("https://example.com/video")
    with pytest.raises(UnsafeURL, match="private or reserved"):
        await ssrf_guard.validate_connected_peer("example.com")
```

Expected: each new test fails for one concrete missing behavior; no empty test remains in `backend/tests/security`.

- [ ] **Step 3: Make fixtures use the same application and database lifecycle**

Keep one async engine/session factory in `backend/tests/conftest.py`; override `get_db`, disable production Redis startup for unit tests, and construct tokens through `create_access_token`.

- [ ] **Step 4: Verify collection**

Run:

```powershell
python -m pytest backend/tests --collect-only -q
```

Expected: exit 0 and a non-zero collected test count.

- [ ] **Step 5: Implement redirect and connected-peer SSRF validation**

Resolve all A/AAAA addresses with `socket.getaddrinfo`, reject any private, loopback, link-local, multicast, reserved, unspecified, or metadata address, disable automatic redirects, validate every redirect target, and validate the connected peer address before accepting response bytes. Keep the existing public URL contract and use one shared guard from the Douyin primary and fallback download paths.

- [ ] **Step 6: Run SSRF tests**

Run:

```powershell
python -m pytest backend/tests/test_ssrf_guard.py backend/tests/security/test_ssrf_protection.py backend/tests/imports -q
```

Expected: exit 0; redirect-to-private and DNS-change cases have executed assertions.

- [ ] **Step 7: Commit collection and SSRF repairs**

Run:

```powershell
git add backend/tests backend/app/services/ssrf_guard.py backend/app/imports/douyin/service.py
git commit -m "fix: make backend acceptance and SSRF checks real"
```

### Task 2: Add projects, sentences, versions, and dependency invalidation

**Files:**
- Create: `backend/app/models/project.py`
- Create: `backend/app/schemas/project.py`
- Create: `backend/app/api/projects.py`
- Create: `backend/tests/test_projects.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/main.py`
- Create: `backend/migrations/versions/f9a5b6c7d890_add_projects_sentences_and_versions.py`

- [ ] **Step 1: Write failing persistence and isolation tests**

Cover create/list/get, sentence ordering, cross-user 404, text version activation, emotion override, and dependency invalidation. The core invalidation assertion is:

```python
sentence.activate_text("新文案", emotion="happy")
assert sentence.text_version == old_text_version + 1
assert sentence.audio_version == 0
assert sentence.lipsync_version == 0
assert sentence.render_version == 0
```

Run:

```powershell
python -m pytest backend/tests/test_projects.py -q
```

Expected: FAIL because project models and routes do not exist.

- [ ] **Step 2: Implement the minimum persisted model**

Use these stable fields and relationships:

```python
class Project(Base, TimestampMixin):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    config_version: Mapped[int] = mapped_column(default=1)
    output_asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"))
    output_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

class Sentence(Base, TimestampMixin):
    __tablename__ = "sentences"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column()
    text: Mapped[str] = mapped_column(Text)
    emotion: Mapped[str] = mapped_column(String(32), default="neutral")
    text_version: Mapped[int] = mapped_column(default=1)
    audio_version: Mapped[int] = mapped_column(default=0)
    lipsync_version: Mapped[int] = mapped_column(default=0)
    render_version: Mapped[int] = mapped_column(default=0)

class SentenceVersion(Base, TimestampMixin):
    __tablename__ = "sentence_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    sentence_id: Mapped[int] = mapped_column(ForeignKey("sentences.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column()
    text: Mapped[str] = mapped_column(Text)
    emotion: Mapped[str] = mapped_column(String(32))
```

Add unique constraints for `(project_id, position)` and `(sentence_id, version)`.

- [ ] **Step 3: Implement owner-scoped project routes**

Expose `/projects`, `/projects/{id}`, `/projects/{id}/sentences`, and `/projects/{id}/sentences/{sentence_id}`. Every query must include `Project.owner_user_id == current_user.id`; sentence access must join through that owner-scoped project.

- [ ] **Step 4: Add and test the Alembic migration**

Run against an isolated database:

```powershell
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini downgrade e8f3g4h9c567
alembic -c backend/alembic.ini upgrade head
```

Expected: all commands exit 0; source asset tables remain intact.

- [ ] **Step 5: Run project and tenant tests**

Run:

```powershell
python -m pytest backend/tests/test_projects.py backend/tests/security/test_tenant_isolation.py -q
```

Expected: exit 0.

- [ ] **Step 6: Commit project domain changes**

Run:

```powershell
git add backend/app/models backend/app/schemas/project.py backend/app/api/projects.py backend/app/main.py backend/migrations backend/tests/test_projects.py backend/tests/security/test_tenant_isolation.py
git commit -m "feat: persist projects and sentence versions"
```

### Task 3: Add Worker registration and capability-aware claims

**Files:**
- Create: `backend/app/models/worker.py`
- Create: `backend/app/schemas/worker.py`
- Create: `backend/app/services/task_dispatcher.py`
- Create: `backend/tests/test_scheduler.py`
- Modify: `backend/app/models/task.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/schemas/task.py`
- Modify: `backend/app/api/tasks.py`
- Modify: `backend/app/api/worker.py`
- Modify: `backend/tests/test_tasks.py`
- Modify: `backend/tests/test_worker.py`
- Create: `backend/migrations/versions/a0b6c7d8e901_add_worker_capabilities_and_task_contract.py`

- [ ] **Step 1: Write failing scheduler tests**

Cover registration, disabled workers, missing capability, insufficient free VRAM, concurrency limit, expired lease reclaim, cancellation, lease-token mismatch, and idempotent submission. The matching contract is:

```python
assert scheduler.matches(
    task=Task(required_capability="tts", required_vram_mib=6000),
    worker=Worker(capabilities_json='["tts"]', available_vram_mib=12000, active_tasks=0, max_concurrency=1),
)
assert not scheduler.matches(task=lipsync_task, worker=tts_only_worker)
```

Run:

```powershell
python -m pytest backend/tests/test_scheduler.py backend/tests/test_worker.py -q
```

Expected: FAIL for absent worker registry and claim filters.

- [ ] **Step 2: Extend the task state contract**

Add `cancelled` to `TaskStatus`; add `required_capability`, `required_vram_mib`, `idempotency_key`, `cancel_requested`, and `lease_token` fields. Enforce a unique constraint on `(owner_user_id, idempotency_key)` when the key is present.

- [ ] **Step 3: Persist worker state**

Implement:

```python
class Worker(Base, TimestampMixin):
    __tablename__ = "workers"
    worker_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    capabilities_json: Mapped[str] = mapped_column(Text)
    model_versions_json: Mapped[str] = mapped_column(Text, default="{}")
    available_vram_mib: Mapped[int] = mapped_column(default=0)
    max_concurrency: Mapped[int] = mapped_column(default=1)
    active_tasks: Mapped[int] = mapped_column(default=0)
    enabled: Mapped[bool] = mapped_column(default=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
```

- [ ] **Step 4: Make claim atomic and capability-aware**

`POST /worker/register` upserts worker metadata. `POST /worker/claim` locks the oldest compatible pending or expired task using `FOR UPDATE SKIP LOCKED`, assigns a random lease token, increments active count, and returns the token. Heartbeat/complete/fail must require both worker ID and lease token.

- [ ] **Step 5: Add user cancellation and idempotency**

`POST /tasks/{id}/cancel` marks pending tasks cancelled immediately and processing tasks `cancel_requested=true`. Repeating `POST /tasks` with the same owner/idempotency key returns the original task without creating a row.

- [ ] **Step 6: Run scheduler, task, worker, and fault tests**

Run:

```powershell
python -m pytest backend/tests/test_scheduler.py backend/tests/test_tasks.py backend/tests/test_worker.py backend/tests/security/test_fault_injection.py -q
```

Expected: exit 0; duplicate and cancellation tests contain real state assertions.

- [ ] **Step 7: Commit scheduler changes**

Run:

```powershell
git add backend/app/models backend/app/schemas backend/app/api backend/app/services/task_dispatcher.py backend/migrations backend/tests
git commit -m "feat: schedule tasks by GPU capability"
```

### Task 4: Replace backend-to-Worker placeholders with typed task dispatch

**Files:**
- Modify: `backend/app/projects/transcription_service.py`
- Modify: `backend/app/projects/copy_service.py`
- Modify: `backend/app/projects/tts_service.py`
- Modify: `backend/app/projects/lipsync_service.py`
- Modify: `backend/app/assets/avatar_service.py`
- Create: `backend/tests/projects/test_task_dispatch.py`

- [ ] **Step 1: Write failing dispatch tests**

Inject `TaskDispatcher` and assert exact capability and payload, for example:

```python
task = await transcription_service.transcribe_asset(asset_id=17, project_id=4)
assert task.required_capability == "asr"
assert json.loads(task.input_data) == {"asset_id": 17, "project_id": 4}
```

Cover `asr`, `rewrite`, `tts`, `avatar`, `lipsync`, and `render`.

- [ ] **Step 2: Run dispatch tests and verify failure**

Run:

```powershell
python -m pytest backend/tests/projects/test_task_dispatch.py -q
```

Expected: FAIL because current remote branches raise placeholder exceptions.

- [ ] **Step 3: Route remote work through TaskDispatcher**

Remove backend imports of `worker.*` from production paths. Each service validates owner-scoped asset/project IDs, creates one typed task, and returns its `TaskResponse`. Local direct-model helpers may remain only in GPU-owned tests, not in FastAPI production flow.

- [ ] **Step 4: Verify no production placeholder remains**

Run:

```powershell
rg -n "NotImplementedError|远程.*未实现" backend/app
```

Expected: no matches in a reachable production service.

- [ ] **Step 5: Run service and API tests**

Run:

```powershell
python -m pytest backend/tests/projects backend/tests/test_tasks.py backend/tests/test_assets.py -q
```

Expected: exit 0.

- [ ] **Step 6: Commit dispatch integration**

Run:

```powershell
git add backend/app/projects backend/app/assets/avatar_service.py backend/tests/projects
git commit -m "feat: dispatch AI work through typed tasks"
```

### Task 5: Implement seven-day generated-output cleanup

**Files:**
- Create: `backend/app/services/output_cleanup.py`
- Create: `backend/app/maintenance.py`
- Create: `backend/tests/test_output_cleanup.py`
- Modify: `backend/app/models/project.py`
- Modify: `backend/app/services/storage.py`

- [ ] **Step 1: Write failing cleanup tests**

Create expired and unexpired projects plus long-lived avatar, voice, and material assets. Assert:

```python
result = await cleanup_expired_outputs(now=fixed_now, batch_size=100)
assert result.deleted_output_keys == ["outputs/project-1/final.mp4"]
assert result.failed_output_keys == ["outputs/project-2/final.mp4"]
assert avatar.storage_key in storage.keys
assert voice.storage_key in storage.keys
assert material.storage_key in storage.keys
```

Also assert a failed storage delete leaves metadata retryable and does not delete the project row.

- [ ] **Step 2: Run cleanup tests and verify failure**

Run:

```powershell
python -m pytest backend/tests/test_output_cleanup.py -q
```

Expected: FAIL because cleanup service is absent.

- [ ] **Step 3: Implement bounded cleanup**

Select only generated output records whose `output_expires_at <= now`, use a bounded batch, delete the object first, then clear output metadata in the same database transaction. Persist `cleanup_attempts`, `cleanup_last_error`, and `cleanup_retry_at` for failures with capped exponential backoff.

- [ ] **Step 4: Add a one-shot maintenance entrypoint**

Run contract:

```powershell
python -m app.maintenance cleanup-expired-outputs --batch-size 100
```

Expected: JSON summary with selected, deleted, failed, and next-retry counts; non-zero exit only for process-level failure.

- [ ] **Step 5: Run cleanup and storage tests**

Run:

```powershell
python -m pytest backend/tests/test_output_cleanup.py backend/tests/test_assets.py -q
```

Expected: exit 0.

- [ ] **Step 6: Commit cleanup**

Run:

```powershell
git add backend/app/services/output_cleanup.py backend/app/maintenance.py backend/app/models/project.py backend/app/services/storage.py backend/tests/test_output_cleanup.py backend/migrations
git commit -m "feat: clean expired generated outputs safely"
```

### Task 6: Close remaining security and fault-injection contracts

**Files:**
- Create: `backend/app/services/rate_limit.py`
- Create: `backend/app/services/audit_log.py`
- Modify: `backend/app/main.py`
- Modify: `backend/app/services/storage.py`
- Modify: `backend/tests/security/test_fault_injection.py`
- Modify: `backend/tests/security/test_logging_security.py`

- [ ] **Step 1: Run the security/fault suites and group failures by root cause**

Run:

```powershell
python -m pytest backend/tests/security -q
```

Expected before fixes: every failure maps to one of rate limiting, log redaction/audit fields, transaction rollback, storage retry, scheduler recovery, cancellation, or cleanup retry.

- [ ] **Step 2: Implement a Redis fixed-window rate limit**

Use one atomic increment with expiry per actor/route/window. The service returns remaining count and retry-after; when Redis is unavailable it logs a redacted warning and preserves authenticated core API availability rather than accepting unbounded login attempts.

```python
count = await redis.incr(key)
if count == 1:
    await redis.expire(key, window_seconds)
if count > limit:
    raise RateLimitExceeded(retry_after=await redis.ttl(key))
```

- [ ] **Step 3: Add structured redacted audit events**

Emit event name, request ID, actor ID, resource type/ID, outcome, and timestamp. Pass values through one redactor that masks Authorization, passwords, tokens, signing credentials, query signatures, and user email local parts before serialization.

- [ ] **Step 4: Make retry and rollback behavior observable**

Storage operations retry only transient timeout/5xx errors with a bounded attempt count. Database writes use the existing async transaction and rollback on exception. Scheduler, cancellation, and cleanup cases reuse the implementations from Tasks 3 and 5 rather than adding test-only branches.

- [ ] **Step 5: Run all security/fault tests**

Run:

```powershell
python -m pytest backend/tests/security -q
```

Expected: exit 0; no test body is empty and no log capture contains a raw secret fixture.

- [ ] **Step 6: Commit security completion**

Run:

```powershell
git add backend/app/services backend/app/main.py backend/tests/security
git commit -m "fix: enforce backend security and failure contracts"
```

### Task 7: Close G2 with full backend verification

**Files:**
- Modify: `docs/reports/reliability-acceptance.md`
- Modify: `docs/reports/security-acceptance.md`

- [ ] **Step 1: Run the full backend suite**

Run:

```powershell
python -m pytest backend/tests -q -ra
```

Expected: exit 0; zero failed, zero errors, zero collection errors. Every skip is named in the reports with an external reason.

- [ ] **Step 2: Run static and migration checks**

Run the project-configured type checker if present, then:

```powershell
alembic -c backend/alembic.ini heads
git diff --check
git status --short
```

Expected: one Alembic head; no whitespace error; no uncommitted implementation files.

- [ ] **Step 3: Correct acceptance reports from fresh evidence**

Replace unsupported ratings and counts with exact commands, timestamps, pass/skip totals, and remaining exclusions.

- [ ] **Step 4: Independent G2 review**

Reviewer checks all backend commits, reruns the full suite, and traces every user-owned query plus every worker state transition.

Expected: `G2 APPROVED`; otherwise remain at G2.
