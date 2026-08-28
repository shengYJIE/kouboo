# Kouboo Backend-First Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. This plan is executed only by the current local Codex; do not dispatch subagents or external Agent CLIs.

**Goal:** Produce one traceable release candidate whose backend task contracts, RTX Worker, Qwen/LstmSync runtime, isolated ECS control plane, real end-to-end generation, backup, and rollback all pass before any frontend work continues.

**Architecture:** Merge the already-reviewed backend/GPU, Qwen, Flutter-static-fix, ECS-plan, and approved design branches into one isolated candidate branch. Close the backend-to-Worker trust and payload boundary before deployment, keep models resident in one RTX Worker process, run that Worker without Docker, and deploy the same commit to a loopback-only ECS acceptance Compose project. Preserve all existing services and require a second approval for public cutover.

**Tech Stack:** Python 3.11, FastAPI, Pydantic 2, SQLAlchemy 2, PostgreSQL 16, Redis 7, MinIO/S3, PyTorch, ONNX Runtime, FFmpeg, PowerShell, Bash, Docker Compose on ECS, non-Docker process control on AutoDL RTX 5090, pytest, Flutter static tests deferred until backend closure.

---

## Fixed scope and success criteria

- Frontend feature development is out of scope. The existing Flutter candidate is preserved in the unified branch but no UI, Android/iOS/HarmonyOS platform project, or signing work is added.
- No command may modify `bootstrap`, the two user untracked files, `digital-human-ecs`, ECS port 8000, ECS 80/443, existing production databases, or existing Docker volumes.
- The candidate may create only versioned release paths under `/root/autodl-tmp/kouboo/` on RTX and `/opt/kouboo-acceptance/` on ECS.
- Public cutover is not part of this plan.
- G1-G4 short gates run during iteration; the 3/5/10-minute matrix runs once after the candidate is frozen.

## File map

### Local configuration

- Modify: `C:\Users\syj\.codex\config.toml` — remove one unsupported field only.

### Backend and shared task contract

- Create: `backend/app/services/task_payloads.py` — allowed capabilities, recursive asset-ID extraction, public payload URL rejection.
- Modify: `backend/app/schemas/task.py` — validate public capability and payload shape.
- Modify: `backend/app/api/tasks.py` — validate asset ownership before task creation.
- Modify: `backend/app/api/worker.py` — lease-scoped Worker asset download endpoint.
- Modify: `backend/app/services/task_dispatcher.py` — use the shared capability set and allow `video_generation`.
- Modify: `backend/app/schemas/project.py` — define project-generation request/response contract.
- Modify: `backend/app/api/projects.py` — create one owner-scoped full-generation task.
- Create: `backend/app/projects/generation_service.py` — assemble a normalized `video_generation` payload from project and owned assets.
- Modify/Test: `backend/tests/test_tasks.py`, `backend/tests/test_worker.py`, `backend/tests/projects/test_task_dispatch.py`, `backend/tests/test_projects.py`, `backend/tests/security/test_tenant_isolation.py`.

### GPU Worker and performance

- Modify: `gpu_worker/worker/task_handlers.py` — use asset IDs at the Worker boundary and call the full-generation orchestrator.
- Modify: `gpu_worker/worker/storage.py` — download assets through the lease-scoped Worker API.
- Modify: `gpu_worker/worker/runner.py` — pass worker/lease identity to handlers and keep model instances resident.
- Create: `gpu_worker/worker/generation.py` — compose real adapters and media functions into one short full-generation flow.
- Modify: `gpu_worker/tests/test_runner.py`, `gpu_worker/tests/test_task_handlers.py`.
- Create: `gpu_worker/tests/test_storage.py`, `gpu_worker/tests/integration/test_generation_contract.py`, `gpu_worker/tests/integration/test_real_generation.py`.
- Modify: `moxing/lstmsync_func_onnx.py` — cache ONNX/HuBERT runtime objects per Runner.
- Modify: `gpu_worker/tests/lipsync/test_lstmsync_contract.py` — prove one model load across repeated runs.
- Modify: `gpu_worker/worker/probes/lstmsync_benchmark.py` — label the new warm-model semantics and record before/after evidence.

### RTX non-Docker deployment

- Create: `scripts/start-gpu-worker.sh`, `scripts/stop-gpu-worker.sh`, `scripts/status-gpu-worker.sh`.
- Create: `scripts/deploy-gpu-process.ps1`, `scripts/start-acceptance-tunnel.ps1`, `scripts/stop-acceptance-tunnel.ps1`.
- Create: `tests/deployment/test_gpu_process_scripts.py`, `tests/deployment/test_acceptance_tunnel_scripts.py`.
- Modify: `scripts/README.md`, `infra/gpu/env.example`, `docs/operations/deploy.md`.

### ECS isolated deployment

- Create: `infra/compose/docker-compose.ecs-acceptance.yml`.
- Create: `infra/ecs/Caddyfile.acceptance`, `infra/ecs/env.acceptance.example`.
- Create: `scripts/deploy-ecs-acceptance.ps1`, `scripts/verify-ecs-acceptance.sh`.
- Create: `tests/deployment/test_ecs_acceptance_compose.py`, `tests/deployment/test_deploy_ecs_script.py`.
- Modify: `infra/ecs/Dockerfile.backend` — use the existing `/health/live` route in its healthcheck.
- Create/Modify: `docs/reports/ecs-g6-acceptance.md`, `docs/reports/reliability-acceptance.md`, `docs/reports/performance-5090.md`.

---

### Task 1: Remove the unsupported Codex CLI setting

**Files:**
- Modify outside repository: `C:\Users\syj\.codex\config.toml:4`

- [ ] **Step 1: Capture the strict-config failure**

Run:

```powershell
codex exec --strict-config --sandbox read-only --json "Reply exactly OK"
```

Expected before the fix: exit non-zero with `unknown configuration field disable_response_storage`. Do not print `auth.json` or any provider credential.

- [ ] **Step 2: Remove only the unsupported field**

Use `apply_patch` to remove exactly:

```toml
disable_response_storage = true
```

Do not change any other line.

- [ ] **Step 3: Verify normal and strict configuration**

Run:

```powershell
codex doctor
codex exec --strict-config --sandbox read-only --json "Reply exactly OK"
```

Expected: `codex doctor` reports no failure; strict execution reaches a successful response instead of config parsing failure.

---

### Task 2: Create the single release-candidate worktree

**Files:**
- Create worktree: `D:\AI-Agent-Workspaces\kouboo\worktrees\release-candidate-codex`
- Create branch: `ai/release-candidate/codex`

- [ ] **Step 1: Reconfirm source refs and clean target**

Run from `D:\kouboo`:

```powershell
git rev-parse 2ee7367d8255e0136315c281e9a47f36d252fb11
git rev-parse 2ccc33d5bcfcbc9304813a2f17e6dcc59497a6b9
git rev-parse e9f526283f6d4938a39b7a98702a0f2bb2a31e77
git status --short
Test-Path 'D:\AI-Agent-Workspaces\kouboo\worktrees\release-candidate-codex'
```

Expected: all refs resolve; main status contains only the two preserved user files; target path is absent.

- [ ] **Step 2: Create the candidate from the Qwen/backend/GPU head**

```powershell
git worktree add 'D:\AI-Agent-Workspaces\kouboo\worktrees\release-candidate-codex' `
  -b 'ai/release-candidate/codex' `
  2ee7367d8255e0136315c281e9a47f36d252fb11
```

Expected: linked worktree with different `git-dir` and common repository `D:\kouboo\.git`.

- [ ] **Step 3: Merge the approved disjoint candidates**

Run in the candidate worktree:

```powershell
git merge --no-ff 2ccc33d5bcfcbc9304813a2f17e6dcc59497a6b9 -m "merge: include verified Flutter check repairs"
git merge --no-ff e9f526283f6d4938a39b7a98702a0f2bb2a31e77 -m "merge: include ECS acceptance plan"
git merge --no-ff ai/release-deployment-design/codex -m "merge: include approved backend-first deployment design"
```

Expected: all three merges complete without conflict. This merges only into `ai/release-candidate/codex`, never into `bootstrap`.

- [ ] **Step 4: Verify candidate identity and hygiene**

```powershell
git log --graph --decorate --oneline -12
git status --short
git diff --check 2ee7367d8255e0136315c281e9a47f36d252fb11..HEAD
```

Expected: clean status and diff check exit 0.

---

### Task 3: Lock down the public task payload and Worker asset boundary

**Files:**
- Create: `backend/app/services/task_payloads.py`
- Modify: `backend/app/schemas/task.py`
- Modify: `backend/app/api/tasks.py`
- Modify: `backend/app/api/worker.py`
- Modify: `backend/app/services/task_dispatcher.py`
- Modify: `gpu_worker/worker/storage.py`
- Modify: `gpu_worker/worker/task_handlers.py`
- Modify: `gpu_worker/worker/runner.py`
- Test: `backend/tests/test_tasks.py`, `backend/tests/test_worker.py`, `backend/tests/security/test_tenant_isolation.py`
- Create test: `gpu_worker/tests/test_storage.py`

- [ ] **Step 1: Write failing security and contract tests**

Add tests proving:

```python
def test_public_task_rejects_remote_urls(client, auth_headers):
    response = client.post(
        "/tasks",
        headers=auth_headers,
        json={
            "task_type": "video_generation",
            "required_capability": "asr",
            "input_data": {"audio_url": "http://169.254.169.254/latest/meta-data"},
        },
    )
    assert response.status_code == 422


def test_worker_asset_download_requires_matching_lease(client, worker_headers, task, asset):
    response = client.get(
        f"/worker/tasks/{task.id}/assets/{asset.id}/download",
        headers={
            **worker_headers,
            "X-Worker-ID": "wrong-worker",
            "X-Lease-Token": "wrong-lease",
        },
    )
    assert response.status_code == 403
```

Add a GPU storage test with an injected `httpx.MockTransport` asserting that the Worker requests only `/worker/tasks/{task_id}/assets/{asset_id}/download`, sends Worker/lease headers, and never logs the returned presigned query string.

- [ ] **Step 2: Run RED**

```powershell
python -m pytest backend/tests/test_tasks.py backend/tests/test_worker.py backend/tests/security/test_tenant_isolation.py gpu_worker/tests/test_storage.py -q
```

Expected: fail because public URL payload rejection, lease-scoped asset route, and the new storage method do not exist.

- [ ] **Step 3: Implement the shared payload rules**

Create `backend/app/services/task_payloads.py` with this public contract:

```python
ALLOWED_CAPABILITIES = frozenset(
    {"asr", "rewrite", "tts", "avatar", "lipsync", "render", "video_generation"}
)


def collect_asset_ids(value: object) -> set[int]:
    found: set[int] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if (key == "asset_id" or key.endswith("_asset_id")) and type(item) is int:
                found.add(item)
            else:
                found.update(collect_asset_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.update(collect_asset_ids(item))
    return found


def reject_remote_urls(value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "url" or key.endswith("_url"):
                raise ValueError("task payload must use owned asset IDs, not URLs")
            reject_remote_urls(item)
    elif isinstance(value, list):
        for item in value:
            reject_remote_urls(item)
```

Use a Pydantic `model_validator(mode="after")` on `TaskCreateRequest` to enforce the capability set and `reject_remote_urls`. In `create_task`, query every collected asset ID with both `owner_user_id` and `is_deleted=False`; return 404 without revealing whether another user's ID exists.

- [ ] **Step 4: Implement the lease-scoped asset route**

Add:

```python
@router.get("/tasks/{task_id}/assets/{asset_id}/download")
async def worker_asset_download(
    task_id: int,
    asset_id: int,
    x_worker_id: str = Header(...),
    x_lease_token: str = Header(...),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_worker_token),
):
    # Query one processing Task matching task_id, worker_id and lease token.
    # Require asset_id in collect_asset_ids(json.loads(task.input_data)).
    # Query an active Asset owned by task.owner_user_id.
    # Return AssetDownloadResponse from StorageService without logging its URL.
```

Return 403 for wrong lease/worker and 404 for an asset outside the claimed payload.

- [ ] **Step 5: Align the Worker storage call**

Change `StorageClient.download_asset` to accept `task_id`, `worker_id`, and `lease_token`, call the new Worker route, and merge request headers with the client's existing `X-Worker-Token`. Add `worker_id` and `lease_token` to `HandlerContext`; pass them from `WorkerRunner._execute_task`.

Update ASR, avatar, lipsync, TTS, and render paths so backend-originated payloads use owned asset IDs. No public task handler may fetch a user-supplied URL.

- [ ] **Step 6: Run GREEN and regressions**

```powershell
python -m pytest backend/tests/test_tasks.py backend/tests/test_worker.py backend/tests/security/test_tenant_isolation.py gpu_worker/tests/test_storage.py gpu_worker/tests/test_task_handlers.py gpu_worker/tests/test_runner.py -q
```

Expected: all pass, no warning containing a presigned query or Worker token.

- [ ] **Step 7: Commit**

```powershell
git add backend/app/services/task_payloads.py backend/app/schemas/task.py backend/app/api/tasks.py backend/app/api/worker.py backend/app/services/task_dispatcher.py backend/tests gpu_worker/worker/storage.py gpu_worker/worker/task_handlers.py gpu_worker/worker/runner.py gpu_worker/tests
git commit -m "fix: secure backend worker task payloads"
```

---

### Task 4: Add one owner-scoped full-generation backend operation

**Files:**
- Create: `backend/app/projects/generation_service.py`
- Modify: `backend/app/schemas/project.py`
- Modify: `backend/app/api/projects.py`
- Modify: `backend/app/services/task_dispatcher.py`
- Create: `gpu_worker/worker/generation.py`
- Modify: `gpu_worker/worker/task_handlers.py`
- Test: `backend/tests/test_projects.py`, `backend/tests/projects/test_task_dispatch.py`
- Create: `gpu_worker/tests/integration/test_generation_contract.py`

- [ ] **Step 1: Write failing backend operation tests**

Define the request entirely with owned IDs:

```python
payload = {
    "source_audio_asset_id": source_audio.id,
    "voice_asset_id": voice.id,
    "voice_reference_text": "这是参考声音。",
    "avatar_asset_id": avatar.id,
    "style_prompt": "自然口语",
}
response = client.post(f"/projects/{project.id}/generate", headers=headers, json=payload)
assert response.status_code == 202
assert response.json()["required_capability"] == "video_generation"
```

Also prove another user's project or any asset ID returns 404 and creates no Task.

- [ ] **Step 2: Write a failing fake-model generation contract**

The GPU test injects fake ASR, Qwen, TTS, LstmSync, and render adapters into `run_generation` and asserts exact order:

```python
assert stages == ["asr", "rewrite", "tts", "lipsync", "render"]
assert result["final_video_url"].startswith("https://example.invalid/")
assert result["sentences"] == ["改写句子"]
```

The fixture uses real tiny WAV/MP4 files for FFmpeg boundaries but no real model weights.

- [ ] **Step 3: Run RED**

```powershell
python -m pytest backend/tests/test_projects.py backend/tests/projects/test_task_dispatch.py gpu_worker/tests/integration/test_generation_contract.py -q
```

Expected: fail because the endpoint and orchestrator are absent and `video_generation` currently delegates only to lipsync.

- [ ] **Step 4: Implement the backend request and dispatcher**

Add `ProjectGenerateRequest` with positive integer asset IDs, non-empty `voice_reference_text`, optional `style_prompt`, and existing render configuration types only. `GenerationService` must:

1. load the project by owner;
2. validate source audio, reference voice, and avatar assets by owner/type/not-deleted;
3. call `TaskDispatcher.dispatch(capability="video_generation", payload=request.model_dump(), project_id=..., asset_ids=(...))`;
4. return the created Task without committing a second time.

- [ ] **Step 5: Implement the minimal full-generation orchestrator**

Create `run_generation(ctx, input_data)` that uses the existing adapters and media functions in this order:

1. lease-scoped download of source audio, voice reference, and avatar;
2. Whisper transcription and Chinese sentence extraction;
3. Qwen rewrite with exactly one output per input sentence;
4. CosyVoice synthesis per sentence;
5. existing audio concatenation and sentence timeline;
6. one persistent LstmSync Runner over the concatenated audio;
7. existing caption/scene/cover/final renderer;
8. upload final MP4 and cover, returning JSON-serializable artifact metadata.

Call `ctx.cancel_check()` before every expensive stage and upload. Do not copy model logic into `generation.py`; call existing adapters/functions. Replace `handle_video_generation` with `return await run_generation(ctx, input_data)`.

- [ ] **Step 6: Run GREEN and full local GPU contracts**

```powershell
python -m pytest backend/tests/test_projects.py backend/tests/projects/test_task_dispatch.py gpu_worker/tests/integration/test_generation_contract.py gpu_worker/tests/test_task_handlers.py -q
```

Expected: all pass; no real-model test runs locally.

- [ ] **Step 7: Commit**

```powershell
git add backend/app/projects/generation_service.py backend/app/schemas/project.py backend/app/api/projects.py backend/app/services/task_dispatcher.py backend/tests gpu_worker/worker/generation.py gpu_worker/worker/task_handlers.py gpu_worker/tests/integration/test_generation_contract.py
git commit -m "feat: orchestrate owner scoped video generation"
```

---

### Task 5: Keep LstmSync ONNX and HuBERT models resident

**Files:**
- Modify: `moxing/lstmsync_func_onnx.py`
- Modify: `gpu_worker/tests/lipsync/test_lstmsync_contract.py`
- Modify: `gpu_worker/worker/probes/lstmsync_benchmark.py`

- [ ] **Step 1: Write a failing model-reuse test**

Use monkeypatches for `ort.InferenceSession`, `Wav2Vec2FeatureExtractor.from_pretrained`, and `HubertModel.from_pretrained`. Construct one Runner, invoke its idempotent private model loader twice, and assert each factory count is one. Also make the first HuBERT load raise and assert a second call retries instead of exposing a half-initialized cache.

```python
runner._load_inference_models()
runner._load_inference_models()
assert calls == {"onnx": 1, "extractor": 1, "hubert": 1}
```

- [ ] **Step 2: Run RED**

```powershell
python -m pytest gpu_worker/tests/lipsync/test_lstmsync_contract.py -q
```

Expected: fail because model loading still occurs inside every `run()`.

- [ ] **Step 3: Implement an atomic resident-model load**

Add `_load_inference_models()` that creates all three objects in local variables first and assigns `_ort_session`, `_input_names`, `_feature_extractor`, and `_hubert_model` only after every load succeeds. Call it from `__init__`; use the cached attributes in `run()`.

Do not change numerical inference, batch size, hidden state initialization, frame processing, encoding, model paths, or output tolerances.

- [ ] **Step 4: Run GREEN and syntax/contracts**

```powershell
python -m pytest gpu_worker/tests/lipsync/test_lstmsync_contract.py gpu_worker/tests/lipsync/test_pipeline.py -q
python -m compileall -q moxing gpu_worker
```

- [ ] **Step 5: Execute short RTX A/B gates**

Upload the candidate snapshot to a new versioned release path without starting the Worker. Run the existing 5.5-second gold fixture, then a generated 30-second fixture. Record wall time, model-load count, frames, duration, blackdetect, GPU peak, RSS, and output SHA-256 in `docs/reports/performance-5090.md`.

Expected: correctness contracts unchanged. Proceed to one-minute cold/hot only after short gates pass. Do not run 3/5/10 minutes yet.

- [ ] **Step 6: Commit**

```powershell
git add moxing/lstmsync_func_onnx.py gpu_worker/tests/lipsync/test_lstmsync_contract.py gpu_worker/worker/probes/lstmsync_benchmark.py docs/reports/performance-5090.md
git commit -m "perf: reuse LstmSync inference models"
```

---

### Task 6: Re-run the real Qwen contract on RTX

**Files:**
- Modify only if the real test fails: `gpu_worker/worker/capabilities/copywriting/qwen_adapter.py`
- Test: `gpu_worker/tests/integration/test_real_asr_rewrite.py`

- [ ] **Step 1: Package the exact unified candidate**

Create a source archive from `git archive HEAD`, record archive SHA-256 and candidate commit, and extract only to `/root/autodl-tmp/kouboo/releases/${candidate_commit}` where `candidate_commit=$(git rev-parse HEAD)`. Do not overwrite `g3-6-ea558a5` or `/opt/kouboo`.

- [ ] **Step 2: Run the real Qwen/Whisper test**

```bash
python -m pytest gpu_worker/tests/integration/test_real_asr_rewrite.py -m real_model -q -ra
```

Expected: one input sentence produces exactly one rewritten sentence and one allowed emotion; Whisper produces non-empty word timestamps.

- [ ] **Step 3: If RED, fix only the observed contract**

Write or tighten a focused failing test first, apply the smallest parser/prompt fix, rerun focused local tests, upload a new candidate commit, then rerun the real test. Do not change sampling or add retry frameworks without evidence.

- [ ] **Step 4: Record evidence**

Append candidate commit, model shard hashes, command, exit code, count, and timestamp to `docs/reports/reliability-acceptance.md`, then commit the evidence.

---

### Task 7: Add tested non-Docker GPU process and tunnel tooling

**Files:**
- Create: `scripts/start-gpu-worker.sh`, `scripts/stop-gpu-worker.sh`, `scripts/status-gpu-worker.sh`
- Create: `scripts/deploy-gpu-process.ps1`
- Create: `scripts/start-acceptance-tunnel.ps1`, `scripts/stop-acceptance-tunnel.ps1`
- Create: `tests/deployment/test_gpu_process_scripts.py`, `tests/deployment/test_acceptance_tunnel_scripts.py`
- Modify: `scripts/README.md`, `infra/gpu/env.example`, `docs/operations/deploy.md`

- [ ] **Step 1: Write failing safety tests**

Tests must assert:

```python
assert "pkill" not in stop_script
assert "killall" not in stop_script
assert "/root/autodl-tmp/kouboo/releases" in start_script
assert "umask 077" in start_script
assert "127.0.0.1" in status_script
assert "-L 28080:127.0.0.1:18080" in tunnel_script
assert "-R 18080:127.0.0.1:28080" in tunnel_script
```

Also simulate stale PID, wrong command line, duplicate start, missing env, non-600 env mode, and dry-run upload using temporary directories.

- [ ] **Step 2: Run RED**

```powershell
python -m pytest tests/deployment/test_gpu_process_scripts.py tests/deployment/test_acceptance_tunnel_scripts.py -q
```

- [ ] **Step 3: Implement minimal process control**

`start-gpu-worker.sh` accepts `--release`, `--env-file`, and optional `--dry-run`; validates resolved paths, mode 600, NVIDIA GPU, model files, free health port, and candidate marker; starts `python -m worker.runner` with `nohup setsid`, writes PID atomically, and polls `/health` until ready.

`stop-gpu-worker.sh` reads the PID, verifies `/proc/${pid}/cwd` is the selected release and cmdline ends in `python -m worker.runner`, sends TERM, waits up to 30 seconds, and removes only its PID file. `status-gpu-worker.sh` returns non-zero unless PID, cmdline, liveness and readiness all agree.

- [ ] **Step 4: Implement the local two-hop loopback tunnel**

`start-acceptance-tunnel.ps1` starts two hidden local SSH processes with explicit PID records:

```text
ssh -N -L 28080:127.0.0.1:18080 aliyun
ssh -N -R 18080:127.0.0.1:28080 -p 25428 root@connect.westd.seetacloud.com
```

It verifies ECS `/health/live` through local 28080 and then verifies the same URL on RTX loopback 18080. The stop script terminates only recorded SSH PIDs after verifying their command lines.

- [ ] **Step 5: Run GREEN, dry-run and commit**

```powershell
python -m pytest tests/deployment/test_gpu_process_scripts.py tests/deployment/test_acceptance_tunnel_scripts.py -q
git diff --check
git add scripts tests/deployment infra/gpu/env.example docs/operations/deploy.md
git commit -m "infra: run GPU worker without Docker"
```

---

### Task 8: Implement the isolated ECS acceptance stack

**Files:**
- Create: `infra/compose/docker-compose.ecs-acceptance.yml`
- Create: `infra/ecs/Caddyfile.acceptance`, `infra/ecs/env.acceptance.example`
- Modify: `infra/ecs/Dockerfile.backend`
- Create: `tests/deployment/test_ecs_acceptance_compose.py`

- [ ] **Step 1: Write failing topology tests**

Use Python stdlib text/regex checks plus `docker compose config` when Docker is available. Require exact loopback mappings:

```python
expected = {
    "127.0.0.1:15432:5432",
    "127.0.0.1:16379:6379",
    "127.0.0.1:18080:8000",
    "127.0.0.1:18081:8080",
    "127.0.0.1:19000:9000",
    "127.0.0.1:19001:9001",
}
assert expected <= set(port_literals)
```

Assert every container, volume and network is acceptance-prefixed, secrets use `${NAME:?message}`, backend readiness is `/health/ready`, liveness is `/health/live`, and no 80/443/8000/5432/6379 host binding exists.

- [ ] **Step 2: Run RED**

```powershell
python -m pytest tests/deployment/test_ecs_acceptance_compose.py -q
```

- [ ] **Step 3: Implement the Compose stack**

Services: PostgreSQL 16, Redis 7, MinIO, one idempotent MinIO bucket initializer, backend, and Caddy. Use database `kouboo_acceptance`; Caddy listens on container 8080 and proxies only to backend. All long-running services have healthchecks. Backend waits for healthy PostgreSQL, Redis, and MinIO initialization.

Change `infra/ecs/Dockerfile.backend` healthcheck from `/health` to `/health/live`; do not alter its runtime user or application command.

- [ ] **Step 4: Run GREEN and ECS Compose config with test secrets**

```powershell
python -m pytest tests/deployment/test_ecs_acceptance_compose.py -q
ssh aliyun "cd /tmp && docker compose -f /opt/kouboo-acceptance-preflight/docker-compose.ecs-acceptance.yml config -q"
```

The remote preflight file is uploaded to a new temporary acceptance-preflight directory and removed only if that exact directory was created by this task. No container starts in this step.

- [ ] **Step 5: Commit**

```powershell
git add infra/compose/docker-compose.ecs-acceptance.yml infra/ecs/Caddyfile.acceptance infra/ecs/env.acceptance.example infra/ecs/Dockerfile.backend tests/deployment/test_ecs_acceptance_compose.py
git commit -m "infra: isolate ECS acceptance stack"
```

---

### Task 9: Add dry-run-first ECS deployment tooling

**Files:**
- Create: `scripts/deploy-ecs-acceptance.ps1`, `scripts/verify-ecs-acceptance.sh`
- Create: `tests/deployment/test_deploy_ecs_script.py`
- Modify: `scripts/README.md`

- [ ] **Step 1: Write failing path and destructive-command tests**

Require a 40-character commit, an absolute release below `/opt/kouboo-acceptance/releases`, default dry-run, mode-600 env upload, SHA-256 verification, preserved releases/volumes, and rejection of `down -v`, `docker volume rm`, broad `rm`, `git clean`, or secret printing.

- [ ] **Step 2: Run RED**

```powershell
python -m pytest tests/deployment/test_deploy_ecs_script.py -q
```

- [ ] **Step 3: Implement deployment and verification scripts**

The PowerShell script creates a `git archive` for `HEAD`, writes a `SNAPSHOT_COMMIT`, computes SHA-256, uploads to a new release path, and invokes remote verification. `-Apply` is required to build/start.

The shell verifier checks Docker/Compose, disk, free acceptance ports, exact path prefix, archive hash, Compose config, existing container inventory, and loopback bindings. Apply order is PostgreSQL/Redis/MinIO, migrations, backend, Caddy. It writes `/opt/kouboo-acceptance/deployments/${candidate_commit}.json` before starting services.

- [ ] **Step 4: Run GREEN and local/remote dry-runs**

```powershell
python -m pytest tests/deployment/test_deploy_ecs_script.py -q
./scripts/deploy-ecs-acceptance.ps1 -Commit (git rev-parse HEAD) -DryRun
```

Expected: no remote directory, image, container, volume or database change in dry-run.

- [ ] **Step 5: Commit**

```powershell
git add scripts/deploy-ecs-acceptance.ps1 scripts/verify-ecs-acceptance.sh scripts/README.md tests/deployment/test_deploy_ecs_script.py
git commit -m "infra: deploy ECS acceptance releases safely"
```

---

### Task 10: Run the complete local backend release gate

**Files:**
- Modify only for observed failures in their owning modules.

- [ ] **Step 1: Backend and GPU tests**

```powershell
python -m pytest backend/tests gpu_worker/tests tests/deployment -q -ra
python -m compileall -q backend gpu_worker moxing scripts
git diff --check
git status --short
```

Expected: all non-real-model tests pass; only explicitly marked hardware tests may skip. Worktree clean after evidence commits.

- [ ] **Step 2: Static and migration checks**

```powershell
python -m mypy backend/app gpu_worker/worker
Push-Location backend
python -m alembic upgrade head
python -m alembic downgrade base
python -m alembic upgrade head
Pop-Location
```

Run migration roundtrip only against the test database configured by the repository test environment, never ECS production or acceptance before Task 11.

- [ ] **Step 3: Freeze the candidate commit**

Record `git rev-parse HEAD`, test counts, skip reasons, archive SHA-256, and changed-file list. Any subsequent fix produces a new candidate commit and invalidates only deployment evidence after this point, not prior short-model baselines whose source hash still matches.

---

### Task 11: Apply the isolated ECS deployment

**Files/targets:**
- Create on ECS only: `/opt/kouboo-acceptance/releases/${candidate_commit}`, `shared`, `deployments`, `backups`
- Modify: `docs/reports/ecs-g6-acceptance.md`

- [ ] **Step 1: Generate isolated secrets without printing them**

Create `D:\AI-Agent-Workspaces\kouboo\secrets\env.acceptance` outside Git with random 64+ character JWT secret and Worker token plus random PostgreSQL, Redis and MinIO credentials. Set local ACL to the current user only; upload to `/opt/kouboo-acceptance/shared/env.acceptance` and verify remote mode `600`. Do not reuse or read existing `.env` files.

- [ ] **Step 2: Reconfirm baseline**

Record `docker ps -a`, relevant ports, `/opt/kouboo-acceptance` state, disk, and hashes of any pre-existing state. Assert 80/443/8000 and every `digital-human-ecs-*` container remain outside the apply set.

- [ ] **Step 3: Apply the exact frozen commit**

```powershell
./scripts/deploy-ecs-acceptance.ps1 -Commit (git rev-parse HEAD) -EnvFile 'D:\AI-Agent-Workspaces\kouboo\secrets\env.acceptance' -Apply
```

Expected: only the `kouboo-ecs-acceptance` project starts; migration applies only to `kouboo_acceptance`.

- [ ] **Step 4: Verify health and bindings**

```bash
curl --fail http://127.0.0.1:18080/health/live
curl --fail http://127.0.0.1:18080/health/ready
curl --fail http://127.0.0.1:18081/health/ready
```

Verify all six acceptance ports bind only `127.0.0.1`, candidate image labels match the frozen commit, and existing services match the baseline.

- [ ] **Step 5: Record evidence and commit**

Write only redacted commands, statuses, image tags, hashes and timestamps to `docs/reports/ecs-g6-acceptance.md`; commit the report.

---

### Task 12: Deploy the RTX Worker and run real end-to-end generation

**Files/targets:**
- Create on RTX: `/root/autodl-tmp/kouboo/releases/${candidate_commit}`, `shared/env.worker`, `runtime`, `logs`
- Modify: `gpu_worker/tests/integration/test_real_generation.py`
- Modify: `docs/reports/ecs-g6-acceptance.md`, `docs/reports/reliability-acceptance.md`

- [ ] **Step 1: Start the loopback bridge**

Run `scripts/start-acceptance-tunnel.ps1`; prove local 28080 and RTX 18080 both reach ECS `/health/live`. No ECS public binding or GPU-side private key is created.

- [ ] **Step 2: Deploy and start the exact candidate Worker**

Upload the same archive hash used by ECS, write an RTX-only mode-600 env file with the matching Worker token and MinIO/S3 credentials, run the GPU deploy dry-run, then apply `start-gpu-worker.sh`.

Expected: `/health` is reachable only on RTX loopback, real capabilities/model versions are ready, and ECS shows the registered Worker with RTX 5090 VRAM.

- [ ] **Step 3: Execute the real short generation**

The E2E test registers a user, uploads tiny owned source/voice/avatar assets to acceptance MinIO, creates a project, calls `/projects/{project_id}/generate`, polls the task, and downloads the final artifact. Assert:

```python
assert task["status"] == "completed"
assert ffprobe_stream_types(final_mp4) == {"video", "audio"}
assert abs(video_duration - audio_duration) <= 0.12
assert black_frame_duration == 0
```

Also record final MP4 SHA-256, sentence count, task/Worker IDs, each stage duration and peak VRAM.

- [ ] **Step 4: Exercise cancellation and lease recovery**

Run one task cancelled during an expensive stage and one task where only the candidate Worker process is stopped, lease expires, Worker restarts, and the task is reclaimed without duplicate logical output.

- [ ] **Step 5: Record evidence and commit**

No model path containing credentials or presigned URL query is included. If any stage fails, add a focused red test in its owning module, create a new candidate commit, redeploy both sides from that commit, and rerun from asset upload.

---

### Task 13: Prove backup, scratch restore, and reversible rollback

**Files:**
- Modify: `docs/reports/ecs-g6-acceptance.md`, `docs/reports/reliability-acceptance.md`

- [ ] **Step 1: Back up acceptance PostgreSQL and Redis**

Store artifacts only under `/opt/kouboo-acceptance/backups/${candidate_commit}` and record size and SHA-256. Never read or back up the existing unrelated project.

- [ ] **Step 2: Restore PostgreSQL into one scratch database**

Create `kouboo_acceptance_restore_check`, restore the dump, compare Alembic version and row counts, and record evidence. Drop only that exact scratch database after recording; do not drop the acceptance database or any volume.

- [ ] **Step 3: Exercise non-destructive rollback**

Use `docker compose ... stop` for the acceptance project, verify the pre-existing baseline remains healthy, then restart the frozen candidate and recheck health. On RTX stop only the recorded Worker PID, verify it is down, restart the same release and verify registration.

- [ ] **Step 4: Commit evidence**

Update reports with timestamps, commands, exit codes, artifact hashes, and confirmation that no existing service changed.

---

### Task 14: Run the single final long performance gate and backend handoff

**Files:**
- Modify: `docs/reports/performance-5090.md`, `docs/reports/reliability-acceptance.md`
- Create: `docs/reports/backend-acceptance.md`

- [ ] **Step 1: Run one 1/3/5/10-minute cold/hot matrix**

Run only after Tasks 1-13 pass on the frozen commit. Record stage durations, total wall time, peak VRAM/RSS/temp disk, frames, duration, black frames and hashes. Compare against the prior 316/304-second one-minute and 2458/2442-second ten-minute baselines; do not claim a speedup unless measured.

- [ ] **Step 2: Run final backend/Worker verification**

```powershell
python -m pytest backend/tests gpu_worker/tests tests/deployment -q -ra
python -m mypy backend/app gpu_worker/worker
git diff --check
git status --short
```

Recheck ECS and RTX health, candidate commit/archive/image identity, backup/restore, rollback, E2E artifact hash and existing-service baseline.

- [ ] **Step 3: Produce the backend acceptance report**

`docs/reports/backend-acceptance.md` lists each hard gate as PASS or FAIL with evidence. Any failed Qwen, E2E, restore, rollback, isolation, security, media, or Worker-recovery gate keeps the backend incomplete.

- [ ] **Step 4: Stop before frontend work**

Report the frozen candidate commits and verification evidence to the user. Do not merge into `bootstrap`, push, cut over 80/443, stop port 8000, or start frontend implementation without a new explicit instruction.
