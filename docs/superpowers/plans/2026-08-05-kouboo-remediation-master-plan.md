# Kouboo Remediation Master Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace unsupported completion claims with a tested backend, real RTX 5090 model pipeline, analyzable Flutter client, isolated GPU deployment, isolated Alibaba Cloud ECS deployment and recovery, and evidence-backed G0–G7 acceptance.

**Architecture:** Keep the existing FastAPI control plane and polling GPU Worker contract, with Alibaba Cloud ECS as the FastAPI/PostgreSQL/Redis/Caddy control plane, the RTX 5090 as a polling GPU Worker, and OSS as object storage. Fill only the missing domain, capability, and deployment paths. Execute six sub-plans in dependency order on one non-main candidate line, with every gate independently verified before the next begins.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, Redis, PyTorch, ONNX Runtime, Whisper, Qwen3-4B, CosyVoice, LstmSync, FFmpeg, Flutter/Dart, Docker Compose, MinIO, Alibaba Cloud OSS, Caddy, SSH.

---

## Plan set and dependency order

1. `2026-08-05-kouboo-g0-g1-baseline-plan.md` — make test collection truthful and prove the RTX 5090 LstmSync baseline.
2. `2026-08-05-kouboo-backend-control-plane-plan.md` — implement tasks 7, 13, and 18 and remove false security/fault acceptance.
3. `2026-08-05-kouboo-gpu-ai-media-plan.md` — connect real Whisper, Qwen3-4B, CosyVoice, avatar validation, LstmSync, and FFmpeg rendering.
4. `2026-08-05-kouboo-flutter-quality-plan.md` — make the existing non-final UI client analyzable and tested against the stable API contract.
5. `2026-08-05-kouboo-gpu-deployment-acceptance-plan.md` — deploy the isolated GPU acceptance stack, produce G5 evidence, and hand off to ECS.
6. `2026-08-06-kouboo-ecs-deployment-acceptance-plan.md` — deploy the isolated ECS acceptance control plane, prove backup/restore and rollback, connect the Worker, and produce G6 evidence.

The execution order is strict except that the Flutter plan may start after the backend API schemas are stable. G7 cross-host end-to-end acceptance (Task 4 below) runs only after G5 and G6 are approved. No phase may mark a gate passed from historical logs or an agent report.

## Fixed scope constraints

- The Alibaba Cloud ECS host is in scope only through the isolated acceptance deployment defined in `2026-08-06-kouboo-ecs-deployment-acceptance-plan.md`.
- Production database deletion, clearing, or migration remains forbidden.
- No DNS cutover, public entry change, or destructive cleanup on any host.
- Do not add a final Flutter visual design or Android/iOS/HarmonyOS package work.
- Classify task 25 as out of scope and task 24 as documentation-only unless a native artifact exists.
- Keep model weights, media outputs, credentials, and local secret environment files outside Git; never create credentials implicitly.

### Task 1: Create the candidate execution worktree

**Files:**
- Do not modify project files in this task.
- Worktree target: `D:/AI-Agent-Workspaces/kouboo-remediation-20260805`
- Candidate branch: `remediation/g0-g7`

- [ ] **Step 1: Verify the source repository state**

Run:

```powershell
git -C D:/kouboo status --short
git -C D:/kouboo branch --show-current
git -C D:/kouboo rev-parse HEAD
```

Expected: branch `bootstrap`; the only pre-existing untracked paths remain `gpu_worker_deployment_status.md` and `ssh_config_temp`.

- [ ] **Step 2: Create the isolated candidate worktree**

Run via `superpowers:using-git-worktrees`:

```powershell
git -C D:/kouboo worktree add -b remediation/g0-g7 D:/AI-Agent-Workspaces/kouboo-remediation-20260805 bootstrap
```

Expected: a new worktree outside `D:/kouboo`; no source-worktree file changes.

- [ ] **Step 3: Record the candidate base**

Run:

```powershell
git -C D:/AI-Agent-Workspaces/kouboo-remediation-20260805 rev-parse HEAD
git -C D:/AI-Agent-Workspaces/kouboo-remediation-20260805 status --short
```

Expected: candidate HEAD equals `git -C D:/kouboo rev-parse bootstrap`; empty status.

### Task 2: Establish execution and review ownership

**Files:**
- Modify: none.

- [ ] **Step 1: Assign conflict-free domains**

Use these exact ownership boundaries:

```text
backend owner: backend/** except generated acceptance reports
gpu owner: gpu_worker/** and infra/gpu/**
flutter owner: mobile/**
root integrator: tests/**, docs/reports/**, Compose acceptance wiring, deployment, final verification
reviewer/verifier: read-only diff and command verification
```

Expected: no two code-writing workers edit the same path; at most two external agents run concurrently; every writer uses a different external worktree.

- [ ] **Step 2: Require evidence with every candidate commit**

Each handoff must contain:

```text
commit SHA
owned files changed
red test command and failure
green test command and pass counts
remaining skips with reasons
git status --short
git diff --check
```

Expected: incomplete handoffs are rejected before integration.

### Task 3: Execute sub-plans and close each gate

**Files:**
- Modify: none; gate evidence is produced inside each sub-plan.

- [ ] **Step 1: Execute G0/G1 plan**

Run every checkbox in `2026-08-05-kouboo-g0-g1-baseline-plan.md`.

Expected: G0 and G1 evidence exists and the 10-minute benchmark has exit code 0 before backend feature work begins.

- [ ] **Step 2: Execute backend plan**

Run every checkbox in `2026-08-05-kouboo-backend-control-plane-plan.md`.

Expected: the complete backend test suite exits 0, with no collection error and no empty acceptance test.

- [ ] **Step 3: Execute GPU AI/media plan**

Run every checkbox in `2026-08-05-kouboo-gpu-ai-media-plan.md`.

Expected: real-model smokes and the P3 render pipeline exit 0 on the RTX 5090.

- [ ] **Step 4: Execute Flutter plan**

Run every checkbox in `2026-08-05-kouboo-flutter-quality-plan.md`.

Expected: `flutter analyze` and `flutter test` both exit 0.

- [ ] **Step 5: Execute GPU deployment plan (G5)**

Run every checkbox in `2026-08-05-kouboo-gpu-deployment-acceptance-plan.md`.

Expected: G5 artifacts exist, the deployed Worker is healthy, the task lifecycle and fault-recovery assertions pass, rollback is demonstrated, and the plan ends with an explicit handoff to ECS.

- [ ] **Step 6: Execute ECS deployment acceptance plan (G6)**

Run every checkbox in `2026-08-06-kouboo-ecs-deployment-acceptance-plan.md`.

Expected: G6 artifacts exist — current-state inventory, isolated versioned deployment, backend/Caddy health, demonstrated backup and restore, Worker registration/claim/heartbeat/cancel/complete through the ECS acceptance backend, rollback metadata, and an independent `G6 APPROVED` review.

### Task 4: Execute G7 cross-host acceptance and final handoff

**Files:**
- Create: `tests/douyin_canary/samples.json`
- Create: `tests/douyin_canary/run_canary.py`
- Create: `tests/douyin_canary/test_canary_contract.py`
- Create: `tests/performance/run_pipeline_benchmark.py`
- Modify: `docs/reports/douyin-import-rate.md`
- Modify: `docs/reports/performance-5090.md`
- Modify: `docs/reports/security-acceptance.md`
- Modify: `docs/reports/reliability-acceptance.md`
- Create: `docs/reports/mvp-acceptance.md`

G7 reuses the cross-host E2E harness committed in `tests/e2e/` by the GPU deployment plan, pointed at the ECS acceptance backend. All G7 traffic flows through the ECS control plane with the RTX 5090 Worker polling it.

- [ ] **Step 1: Run the cross-host real end-to-end acceptance**

Run the `tests/e2e/test_real_generation.py` harness from the GPU deployment plan against the ECS acceptance backend, from asset upload to downloaded final MP4.

Expected: the task reaches `completed` with `progress == 100`; the MP4 passes `ffprobe` stream and duration checks; artifacts and SHA-256 hashes are preserved.

- [ ] **Step 2: Implement and run the Douyin canary**

Create `tests/douyin_canary/` with the immutable sample schema (at least 50 publicly accessible, input-compliant samples), contract tests for exclusion-vs-failure classification, and bounded execution using the primary parser plus yt-dlp fallback. Run it live and update `docs/reports/douyin-import-rate.md`.

Expected: valid-sample success rate is at least 98%; otherwise G7 remains failed and failing categories are fixed/retested without changing the denominator retroactively. Exclusions are classified before rate calculation; no cookies or private links are stored.

- [ ] **Step 3: Run full performance and media-quality acceptance**

Create `tests/performance/run_pipeline_benchmark.py` and run 1/3/5/10-minute cold/hot full-pipeline cases through the ECS control plane. Record ASR, rewrite, TTS, lipsync, render, upload, wall time, GPU memory, RAM, temporary disk, and output hashes; compute `ffprobe`, frame count, blackdetect, ASR CER, and sentence-boundary metrics; preserve blind-review artifacts for subjective items. Update `docs/reports/performance-5090.md` with measured results.

Expected: measured results are reported as measured, never normalized to a target; an absent subjective review is not converted into an automatic pass.

- [ ] **Step 4: Separate MinIO contract evidence from real OSS online evidence**

List the MinIO S3 contract results and the real Alibaba Cloud OSS online smoke results as separate sections in `docs/reports/mvp-acceptance.md`.

Expected: G7 cannot pass without real OSS online evidence; the only exception is that `docs/reports/mvp-acceptance.md` explicitly records the missing OSS online evidence as a release blocker.

- [ ] **Step 5: Run the full candidate verification matrix**

Run:

```powershell
python -m pytest backend/tests -q
python -m pytest gpu_worker/tests -q
Push-Location mobile
flutter analyze
flutter test
Pop-Location
docker compose -f infra/gpu/docker-compose.gpu.yml config -q
docker compose -f infra/gpu/docker-compose.acceptance.yml config -q
docker compose -f infra/compose/docker-compose.ecs-acceptance.yml config -q
git diff --check
git status --short
```

Expected: all commands exit 0; any skips are listed by test name and external reason.

- [ ] **Step 6: Reclassify tasks 0–28**

For each task, include status `passed`, `failed`, `blocked-external`, or `out-of-scope`, plus command, artifact, commit, and date. Task 25 is `out-of-scope`; task 24 cannot exceed documentation-only without a native artifact.

- [ ] **Step 7: Have an independent verifier inspect the candidate**

The verifier must compare the approved design, all six plans, `git diff bfb812f..HEAD`, test logs, GPU and ECS deployment state, rollback metadata on both hosts, and produced media hashes.

Expected: a read-only verification report containing `G7 APPROVED` and confirming G0–G7 evidence is complete, or actionable findings with file and command evidence.

- [ ] **Step 8: Commit the final acceptance report**

Run:

```powershell
git add docs/reports/mvp-acceptance.md docs/reports/performance-5090.md docs/reports/douyin-import-rate.md tests/douyin_canary tests/performance
git commit -m "docs: record Kouboo G7 acceptance evidence"
```

Expected: one documentation-and-test-tooling commit after all fresh verification commands pass.

- [ ] **Step 9: Stop before merge and request approval**

Report in Chinese:

```text
candidate branch and commit list
diff summary by subsystem
fresh backend/GPU/Flutter test counts
GPU and ECS deployment images and rollback points
real MP4 path, SHA-256, ffprobe and benchmark results
MinIO contract vs real OSS online evidence
remaining external exclusions and release blockers
```

Expected: do not merge, push, rebase, or alter `main/master`; wait for explicit user approval.
