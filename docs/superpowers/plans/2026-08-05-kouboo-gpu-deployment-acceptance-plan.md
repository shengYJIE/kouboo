# Kouboo GPU Deployment and Acceptance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy a reversible RTX 5090 Worker plus loopback-only acceptance control plane, prove the G5 task lifecycle and fault-recovery behavior, and hand off to the ECS deployment acceptance plan. Cross-host end-to-end, Douyin canary, performance, and final-report evidence are G7 and are governed by the master plan.

**Architecture:** Package the candidate commit as a versioned release under `/opt/kouboo-remediation/releases/<commit>`. Run `kouboo-acceptance` for PostgreSQL, Redis, MinIO, and FastAPI and `kouboo-gpu` for the Worker; expose acceptance services only on loopback and preserve the previous Compose/image revision for rollback. This plan ends at G5; G6 ECS deployment is defined in `2026-08-06-kouboo-ecs-deployment-acceptance-plan.md`.

**Tech Stack:** Docker Compose, NVIDIA Container Toolkit, FastAPI, PostgreSQL, Redis, MinIO, RTX 5090, SSH/SCP, FFmpeg/ffprobe, pytest, yt-dlp.

---

### Task 1: Define the isolated acceptance Compose stack

**Files:**
- Create: `infra/gpu/docker-compose.acceptance.yml`
- Create: `infra/gpu/env.acceptance.example`
- Create: `infra/gpu/acceptance-health.ps1`
- Modify: `infra/gpu/docker-compose.gpu.yml`
- Modify: `infra/gpu/env.example`
- Create: `tests/deployment/test_gpu_compose.py`

- [ ] **Step 1: Write failing Compose contract tests**

Parse both Compose files and assert loopback bindings, project separation, healthchecks, read-only model mount, no inline secrets, and matching network/API names:

```python
assert acceptance["services"]["backend"]["ports"] == ["127.0.0.1:18000:8000"]
assert gpu["services"]["gpu-worker"]["volumes"][0].endswith(":/models:ro")
assert "WORKER_TOKEN" not in json.dumps(gpu["services"]["gpu-worker"]).replace("${WORKER_TOKEN:?WORKER_TOKEN required}", "")
```

Run:

```powershell
python -m pytest tests/deployment/test_gpu_compose.py -q
```

Expected: FAIL because the acceptance file is absent and current environment names/health command are inconsistent.

- [ ] **Step 2: Define the acceptance services**

`docker-compose.acceptance.yml` contains `postgres`, `redis`, `minio`, `minio-init`, and `backend`. Use named volumes prefixed by the Compose project, bind backend/MinIO console only to `127.0.0.1`, and put both stacks on an external network named `kouboo-acceptance-net` created explicitly during deployment.

- [ ] **Step 3: Make the Worker Compose use the stabilized contract**

Set `KOUBOO_API_URL=http://backend:8000`, `WORKSPACE=/workspace`, explicit model paths below `/models`, and a loopback health port. Use `${NAME:?message}` substitutions for secrets and host paths; keep model mount read-only and output/cache volumes writable.

- [ ] **Step 4: Validate configurations with non-secret test values**

Run:

```powershell
$env:WORKER_TOKEN='test-token-not-for-production'
$env:HOST_MODELS_DIR='D:/kouboo/model_licenses'
$env:S3_ENDPOINT='http://minio:9000'
$env:S3_ACCESS_KEY='test-access'
$env:S3_SECRET_KEY='test-secret'
$env:S3_BUCKET='kouboo-acceptance'
docker compose -f infra/gpu/docker-compose.acceptance.yml config -q
docker compose -f infra/gpu/docker-compose.gpu.yml config -q
python -m pytest tests/deployment/test_gpu_compose.py -q
```

Expected: all commands exit 0; rendered Compose does not get committed.

- [ ] **Step 5: Commit acceptance topology**

Run:

```powershell
git add infra/gpu tests/deployment/test_gpu_compose.py
git commit -m "infra: define isolated GPU acceptance stack"
```

### Task 2: Add non-destructive versioned deployment tooling

**Files:**
- Create: `scripts/deploy-gpu-release.ps1`
- Create: `scripts/verify-gpu-release.sh`
- Create: `tests/deployment/test_deploy_script.py`
- Modify: `scripts/README.md`

- [ ] **Step 1: Write failing deployment safety tests**

Test script parsing and dry-run output. Require an absolute target below `/opt/kouboo-remediation/releases`, a 40-character commit, no recursive deletion, no Docker volume removal, and no secret echo.

```python
assert "rm -rf" not in script
assert "docker compose down -v" not in script
assert "/opt/kouboo-remediation/releases" in script
assert "--dry-run" in script
```

- [ ] **Step 2: Run safety tests and verify failure**

Run:

```powershell
python -m pytest tests/deployment/test_deploy_script.py -q
```

Expected: FAIL because deployment tooling is absent.

- [ ] **Step 3: Implement dry-run-first release upload**

The PowerShell script must:

```text
1. resolve candidate root and exact git commit
2. refuse a dirty tracked worktree
3. print target /opt/kouboo-remediation/releases/<commit>
4. archive only git-tracked files with git archive
5. upload to a new release directory without overwriting an existing release
6. upload a local secret env file with mode 600 without printing its content
7. invoke verify-gpu-release.sh --dry-run or --apply
```

Do not delete older releases, images, volumes, or model paths.

- [ ] **Step 4: Implement remote verification/apply**

The shell script verifies resolved target prefixes, NVIDIA runtime, GPU identity, disk space, model paths, weight hashes, Compose config, current containers, and rollback metadata. `--apply` builds tagged images, runs migrations on the isolated database, starts acceptance services, then starts the Worker only after backend readiness.

- [ ] **Step 5: Run dry-run locally and remotely**

Run:

```powershell
./scripts/deploy-gpu-release.ps1 -Host 'root@connect.westd.seetacloud.com' -Port 25428 -EnvFile '<local-secret-env-path>' -DryRun
```

Expected: exit 0; exact remote paths and changes shown; no remote file/container mutation.

- [ ] **Step 6: Commit deployment tooling**

Run:

```powershell
git add scripts/deploy-gpu-release.ps1 scripts/verify-gpu-release.sh scripts/README.md tests/deployment/test_deploy_script.py
git commit -m "infra: deploy versioned GPU releases safely"
```

### Task 3: Deploy the candidate to the RTX 5090 server

**Files:**
- Create on GPU host: `/opt/kouboo-remediation/releases/<candidate-commit>/`
- Create on GPU host: `/opt/kouboo-remediation/shared/`
- Generate on GPU host: `/opt/kouboo-remediation/deployments/<candidate-commit>.json`
- Modify in Git: none.

- [ ] **Step 1: Reconfirm the exact target and existing state**

Resolve `/opt/kouboo-remediation` and enumerate only that target, Docker projects, available disk, and model locations. Record current state as rollback evidence. Do not stop or modify unrelated containers.

- [ ] **Step 2: Apply the versioned deployment**

Run the deployment script without `-DryRun` using the reviewed secret environment file.

Expected: release directory is new; acceptance and Worker images are tagged with the candidate commit; named volumes are isolated by Compose project.

- [ ] **Step 3: Verify health and model readiness**

Run over SSH:

```bash
curl --fail http://127.0.0.1:18000/health/live
curl --fail http://127.0.0.1:18000/health/ready
curl --fail http://127.0.0.1:18001/health
docker compose -p kouboo-acceptance ps
docker compose -p kouboo-gpu ps
nvidia-smi --query-compute-apps=pid,used_memory --format=csv
```

Expected: all Kouboo services healthy; Worker health lists real loaded capabilities and model versions.

- [ ] **Step 4: Exercise rollback without data deletion**

Stop the candidate Worker, start the previously recorded image/Compose revision, verify health, then start the candidate again. Do not remove volumes or release directories.

Expected: both transitions are successful and captured in the deployment JSON.

### Task 4: Add and run real Worker lifecycle and generation smoke acceptance

**Files:**
- Create: `tests/e2e/test_real_generation.py`
- Create: `tests/e2e/run_generation.py`
- Create: `tests/e2e/fixtures/README.md`
- Generate on GPU host: `/opt/kouboo-remediation/evidence/e2e/`

This task proves on the isolated GPU-host stack that the Worker can register, claim, heartbeat, cancel, and complete a real generation task (G5). The same `tests/e2e/` harness is re-run against the ECS control plane during G7.

- [ ] **Step 1: Write the end-to-end test against the real API**

The test reads API URL, credentials, source video, reference voice WAV/transcript, and optional Douyin URL from environment variables. It registers/logs in, uploads assets, creates a project and sentences, starts generation, polls the task, downloads the final output, and asserts:

```python
assert task["status"] == "completed"
assert task["progress"] == 100
assert output_path.stat().st_size > 0
assert {s["codec_type"] for s in ffprobe(output_path)["streams"]} == {"video", "audio"}
assert abs(output_duration - expected_audio_duration) <= 0.08
```

- [ ] **Step 2: Run it first and preserve the real failure**

Run on the GPU host:

```bash
python -m pytest tests/e2e/test_real_generation.py -m real_model -q -s
```

Expected before final corrections: any failure is saved with request ID, task ID, Worker stage, and container log timestamps.

- [ ] **Step 3: Fix only the root cause in the owning sub-plan**

If the failure is backend contract, return to G2; model/media, return to G3; Flutter does not block this API test. Add a regression test in that domain, verify red/green, redeploy the new candidate commit, and rerun from asset upload.

- [ ] **Step 4: Preserve successful artifacts**

Copy final MP4, cover, subtitles, structured task JSON, redacted logs, ffprobe JSON, and SHA-256 into `/opt/kouboo-remediation/evidence/e2e/<task-id>/`.

Expected: test exits 0 and every artifact hash is recorded.

- [ ] **Step 5: Commit reusable E2E tooling**

Run:

```powershell
git add tests/e2e
git commit -m "test: add real digital-human generation acceptance"
```

### Task 5: Run reliability and cleanup acceptance

**Files:**
- Create: `tests/fault_injection/test_live_worker.py`
- Modify: `docs/reports/reliability-acceptance.md`

- [ ] **Step 1: Test Worker restart during a leased task**

Start a generation, wait for processing, restart only `kouboo-gpu` Worker, and assert the expired lease is reclaimed once and at most one final object key exists.

- [ ] **Step 2: Test cancellation and duplicate submission**

Submit one idempotency key twice and assert the same task ID. Cancel during TTS or lipsync, assert terminal `cancelled`, and assert no final output object exists.

- [ ] **Step 3: Test storage and transient network failure**

Pause the acceptance MinIO container or block only the Worker-to-MinIO network for one bounded interval, restore it, and assert retryable failure semantics without an incorrect completed state.

- [ ] **Step 4: Test expired output cleanup**

In the isolated database only, set one generated output expiry into the past, run the maintenance command, and assert the generated object is removed while avatar, voice, and material objects remain.

- [ ] **Step 5: Record exact results**

Update `docs/reports/reliability-acceptance.md` with task IDs, commands, state transitions, retry counts, object keys, and recovery times.

Expected: every scenario has a real assertion and fresh timestamp; no production database or unrelated container is touched.

### Task 6: Close G5 and hand off to ECS

**Files:**
- Create: `docs/reports/gpu-deployment-acceptance.md`
- Modify: `docs/reports/security-acceptance.md`
- Modify: `docs/reports/reliability-acceptance.md`

- [ ] **Step 1: Run the G5 verification matrix fresh**

Run:

```powershell
python -m pytest tests/deployment -q
python -m pytest tests/e2e/test_real_generation.py -m real_model -q -s
python -m pytest tests/fault_injection/test_live_worker.py -q
docker compose -f infra/gpu/docker-compose.acceptance.yml config -q
docker compose -f infra/gpu/docker-compose.gpu.yml config -q
git diff --check
git status --short
```

Expected: every command exits 0; Compose projects `kouboo-acceptance` and `kouboo-gpu` are healthy with candidate-commit image tags.

- [ ] **Step 2: Record the G5 evidence summary**

Write `docs/reports/gpu-deployment-acceptance.md` with the exact candidate commit, release directory, image tags, health outputs, model versions and hashes, task lifecycle evidence (register/claim/heartbeat/cancel/complete), reliability scenario results, and both rollback transitions from the deployment JSON.

Expected: every claim links to a command, artifact, or host-side evidence path; no credential values appear.

- [ ] **Step 3: Independently verify G5**

A verifier reads the deployment JSON, inspects running Compose projects and image tags, re-hashes the smoke MP4, samples logs for secrets, and verifies the rollback revision exists and was exercised without volume or release deletion.

Expected: `G5 APPROVED`; otherwise remain at G5.

- [ ] **Step 4: Commit G5 evidence and hand off to ECS**

Run:

```powershell
git add docs/reports/gpu-deployment-acceptance.md docs/reports/security-acceptance.md docs/reports/reliability-acceptance.md
git commit -m "docs: record Kouboo G5 GPU deployment evidence"
```

Hand off explicitly:

```text
G5 is approved; the RTX 5090 Worker and isolated acceptance stack stay deployed.
Next sub-plan: 2026-08-06-kouboo-ecs-deployment-acceptance-plan.md (G6).
Cross-host E2E, Douyin canary, performance benchmarks, task 0-28
reclassification, and the final acceptance reports are G7 and are executed
through the ECS control plane per master plan Task 4.
```

Expected: do not push or merge; G6 begins only after `G5 APPROVED` is recorded.
