# Kouboo ECS Deployment and Recovery Acceptance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy an isolated, reversible acceptance control plane on the Alibaba Cloud ECS host (FastAPI/PostgreSQL/Redis/Caddy), prove backup and demonstrated restore, connect the RTX 5090 Worker through it, and produce independently reviewed G6 evidence.

**Architecture:** Package the candidate commit as a versioned release under `/opt/kouboo-acceptance/releases/<commit>` with Compose project `kouboo-ecs-acceptance`, explicit container names prefixed `kouboo-acceptance-`, isolated named volumes, and loopback-only non-colliding ports (PostgreSQL 15432, Redis 16379, backend 18080, Caddy 18081, MinIO 19000/19001). The pre-existing ECS deployment under `/opt/kouboo` (containers `kouboo-postgres`/`kouboo-redis`/`kouboo-backend`/`kouboo-caddy`, ports 5432/6379/8000/80/443) is inventoried and never modified. The RTX 5090 Worker reaches the loopback-bound acceptance backend through an explicitly provisioned SSH local port-forward from the GPU host.

**Tech Stack:** Docker Compose, PostgreSQL 16, Redis 7, Caddy 2, FastAPI, Alembic, MinIO, Alibaba Cloud OSS, SSH (`ssh aliyun`), pg_dump/pg_restore, pytest.

---

## Fixed constraints

- No database deletion, no production data migration, no DNS cutover, no destructive cleanup, no implicit credential creation.
- Preflight and inventory steps are read-only; any step that changes server state appears only after the preflight evidence is recorded.
- All secrets come from an operator-supplied local environment file outside Git; secret values never appear in Git, command output, transcripts, or logs.
- MinIO contract evidence and real Alibaba Cloud OSS online evidence are recorded separately. G7 cannot pass without real OSS online evidence unless `docs/reports/mvp-acceptance.md` explicitly records it as a release blocker.

### Task 1: Verify the `ssh aliyun` preflight and record the current-state inventory

**Files:**
- Create: `docs/reports/ecs-g6-acceptance.md`
- Modify on ECS host: none (this task is read-only).

- [ ] **Step 1: Prove the SSH alias is stable**

Run three times, expecting exit code 0, the same hostname, and no password prompt each time:

```powershell
ssh -o BatchMode=yes aliyun 'hostname && date -u'
```

Expected: three consecutive identical-hostname successes. If the `aliyun` alias does not exist or prompts interactively, stop and have the operator configure `~/.ssh/config` explicitly; do not create credentials implicitly.

- [ ] **Step 2: Record the exact current-state inventory (read-only)**

Run and paste the outputs into the inventory section of `docs/reports/ecs-g6-acceptance.md`:

```bash
ssh aliyun 'docker ps -a --format "{{.Names}} | {{.Image}} | {{.Status}} | {{.Ports}}"'
ssh aliyun 'docker volume ls'
ssh aliyun 'docker network ls'
ssh aliyun 'ss -tlnp'
ssh aliyun 'df -h / /opt'
ssh aliyun 'ls -la /opt'
ssh aliyun 'docker --version && docker compose version'
```

Expected: ports 15432, 16379, 18080, 18081, 19000, and 19001 are free; `/opt/kouboo-acceptance` is absent or empty; the pre-existing `kouboo-*` containers and volumes are recorded as the rollback baseline.

- [ ] **Step 3: Resolve exact target paths and confirm non-collision**

Print and record the resolved paths before any deployment:

```text
release root:      /opt/kouboo-acceptance/releases/<commit>
shared state:      /opt/kouboo-acceptance/shared
deployment record: /opt/kouboo-acceptance/deployments/<commit>.json
backup directory:  /opt/kouboo-acceptance/backups/<commit>
compose project:   kouboo-ecs-acceptance
```

Expected: `<commit>` is the exact 40-character candidate commit; none of the resolved paths or names overlap the inventoried pre-existing state.

- [ ] **Step 4: Prove the preflight changed nothing**

Re-run:

```bash
ssh aliyun 'docker ps -a --format "{{.Names}} | {{.Status}}"'
ssh aliyun 'ss -tlnp'
```

Expected: identical to the Task 1 Step 2 baseline; any difference aborts the gate for investigation.

- [ ] **Step 5: Commit the inventory**

Run:

```powershell
git add docs/reports/ecs-g6-acceptance.md
git commit -m "docs: record ECS current-state inventory"
```

### Task 2: Define the isolated ECS acceptance Compose stack (config tests first)

**Files:**
- Create: `infra/compose/docker-compose.ecs-acceptance.yml`
- Create: `infra/ecs/Caddyfile.acceptance`
- Create: `infra/ecs/env.acceptance.example`
- Create: `tests/deployment/test_ecs_acceptance_compose.py`

- [ ] **Step 1: Write failing Compose contract tests**

Parse `infra/compose/docker-compose.ecs-acceptance.yml` and assert loopback-only non-colliding bindings, project isolation, healthchecks, and no inline secrets:

```python
assert acceptance["services"]["postgres"]["ports"] == ["127.0.0.1:15432:5432"]
assert acceptance["services"]["redis"]["ports"] == ["127.0.0.1:16379:6379"]
assert acceptance["services"]["backend"]["ports"] == ["127.0.0.1:18080:8000"]
assert acceptance["services"]["caddy"]["ports"] == ["127.0.0.1:18081:8080"]
assert acceptance["services"]["minio"]["ports"] == ["127.0.0.1:19000:9000", "127.0.0.1:19001:9001"]
rendered = json.dumps(acceptance)
for forbidden in ("kouboo-postgres", "kouboo-redis", "kouboo-backend", "kouboo-caddy", ":80:80", ":443:443"):
    assert forbidden not in rendered
for volume in ("pg_acceptance_data", "redis_acceptance_data", "minio_acceptance_data", "caddy_acceptance_data", "caddy_acceptance_config"):
    assert volume in acceptance["volumes"]
```

Run:

```powershell
python -m pytest tests/deployment/test_ecs_acceptance_compose.py -q
```

Expected: FAIL because the acceptance Compose file does not exist yet.

- [ ] **Step 2: Define the acceptance services**

`docker-compose.ecs-acceptance.yml` contains `postgres`, `redis`, `minio`, `minio-init`, `backend`, and `caddy`, modeled on `infra/compose/docker-compose.ecs.yml` but with container names `kouboo-acceptance-postgres`, `kouboo-acceptance-redis`, `kouboo-acceptance-minio`, `kouboo-acceptance-backend`, `kouboo-acceptance-caddy`, the acceptance-prefixed named volumes above, `POSTGRES_DB=kouboo_acceptance`, `${NAME:?message}` substitutions for every secret, and healthchecks for every long-running service. The backend builds from `infra/ecs/Dockerfile.backend`.

- [ ] **Step 3: Add the acceptance Caddyfile and environment example**

`infra/ecs/Caddyfile.acceptance` listens only on `:8080` and reverse-proxies to `backend:8000`; it has no public site and no ACME/DNS dependency. `infra/ecs/env.acceptance.example` lists every required variable with placeholder values and no real secrets.

- [ ] **Step 4: Validate configurations with non-secret test values**

Run:

```powershell
$env:POSTGRES_PASSWORD='test-postgres-not-for-production'
$env:REDIS_PASSWORD='test-redis-not-for-production'
$env:SECRET_KEY='test-secret-key-not-for-production'
$env:GPU_WORKER_TOKEN='test-worker-token-not-for-production'
$env:S3_ENDPOINT='http://minio:9000'
$env:S3_ACCESS_KEY='test-access'
$env:S3_SECRET_KEY='test-secret'
$env:S3_BUCKET='kouboo-acceptance'
docker compose -f infra/compose/docker-compose.ecs-acceptance.yml config -q
python -m pytest tests/deployment/test_ecs_acceptance_compose.py -q
```

Expected: all commands exit 0; rendered Compose output is never committed.

- [ ] **Step 5: Commit the acceptance topology**

Run:

```powershell
git add infra/compose/docker-compose.ecs-acceptance.yml infra/ecs/Caddyfile.acceptance infra/ecs/env.acceptance.example tests/deployment/test_ecs_acceptance_compose.py
git commit -m "infra: define isolated ECS acceptance stack"
```

### Task 3: Add non-destructive versioned deployment tooling (safety tests first)

**Files:**
- Create: `scripts/deploy-ecs-acceptance.ps1`
- Create: `scripts/verify-ecs-acceptance.sh`
- Create: `tests/deployment/test_deploy_ecs_script.py`
- Modify: `scripts/README.md`

- [ ] **Step 1: Write failing deployment safety tests**

Test script parsing and dry-run output. Require an absolute target below `/opt/kouboo-acceptance/releases`, a 40-character commit, and no destructive or secret-leaking operation:

```python
assert "rm -rf" not in script
assert "docker compose down -v" not in script
assert "docker volume rm" not in script
assert "/opt/kouboo-acceptance/releases" in script
assert "--dry-run" in script
```

- [ ] **Step 2: Run safety tests and verify failure**

Run:

```powershell
python -m pytest tests/deployment/test_deploy_ecs_script.py -q
```

Expected: FAIL because the ECS deployment tooling is absent.

- [ ] **Step 3: Implement dry-run-first release upload**

`scripts/deploy-ecs-acceptance.ps1` must:

```text
1. resolve the candidate root and the exact 40-character git commit
2. refuse a dirty tracked worktree
3. print the target /opt/kouboo-acceptance/releases/<commit>
4. archive only git-tracked files with git archive
5. upload to a new release directory and refuse to overwrite an existing release
6. upload the operator-supplied local secret env file with mode 600 without printing its content
7. invoke verify-ecs-acceptance.sh with --dry-run or --apply
```

Do not delete older releases, images, volumes, backups, or any pre-existing path.

- [ ] **Step 4: Implement remote verification/apply**

`scripts/verify-ecs-acceptance.sh` re-checks resolved target prefixes, Docker availability, free acceptance ports, disk space, Compose config validity, and current containers, and writes rollback metadata (previous release, image tags, Compose revision, pre-existing state summary) to `/opt/kouboo-acceptance/deployments/<commit>.json`. `--apply` builds images tagged with the candidate commit, runs migrations only against the isolated acceptance database, starts the acceptance services in dependency order, and waits for backend readiness.

- [ ] **Step 5: Run the dry-run locally and remotely**

Run:

```powershell
./scripts/deploy-ecs-acceptance.ps1 -Host aliyun -EnvFile '<local-secret-env-path>' -DryRun
```

Expected: exit 0; exact remote paths and planned changes are printed; no remote file, container, volume, or port changes. Confirm by re-running the Task 1 Step 4 read-only commands and diffing against the baseline.

- [ ] **Step 6: Commit deployment tooling**

Run:

```powershell
git add scripts/deploy-ecs-acceptance.ps1 scripts/verify-ecs-acceptance.sh scripts/README.md tests/deployment/test_deploy_ecs_script.py
git commit -m "infra: deploy versioned ECS acceptance releases safely"
```

### Task 4: Provision secrets explicitly

**Files:**
- Modify in Git: none.
- Local only: operator-held secret env file based on `infra/ecs/env.acceptance.example`, stored outside the repository.

- [ ] **Step 1: Prepare the local secret env file**

The operator creates the file outside Git with operator-supplied values for `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `SECRET_KEY`, `GPU_WORKER_TOKEN`, and the MinIO test credentials (for example generated locally with `openssl rand -hex 32`). No value is auto-generated by the deployment tooling and none is committed.

- [ ] **Step 2: Upload with mode 600 and verify permissions**

The deploy script uploads the file without printing its content. Verify over SSH:

```bash
ssh aliyun 'stat -c "%a %n" /opt/kouboo-acceptance/shared/env.acceptance'
```

Expected: mode `600`; file owned by the deploying user.

- [ ] **Step 3: Prove secrets stay out of Git, output, and logs**

Run a dry-run transcript capture and search it plus the repository for the secret values:

```powershell
./scripts/deploy-ecs-acceptance.ps1 -Host aliyun -EnvFile '<local-secret-env-path>' -DryRun | Tee-Object '<local-transcript-path>'
```

Expected: no secret value appears in the transcript, in `git grep` results, or in `docs/reports/ecs-g6-acceptance.md`.

### Task 5: Apply the versioned deployment

**Files:**
- Create on ECS host: `/opt/kouboo-acceptance/releases/<commit>/`
- Create on ECS host: `/opt/kouboo-acceptance/shared/`
- Generate on ECS host: `/opt/kouboo-acceptance/deployments/<commit>.json`
- Modify in Git: none.

- [ ] **Step 1: Reconfirm the exact target and current state**

Re-run the Task 1 Step 2 inventory commands and diff against the recorded baseline. Abort on unexpected drift. Do not stop or modify the pre-existing `kouboo-*` containers.

- [ ] **Step 2: Apply the versioned deployment**

Run the deployment script without `-DryRun` using the reviewed secret environment file.

Expected: the release directory is new; images are tagged with the candidate commit; named volumes are created only by project `kouboo-ecs-acceptance`; rollback metadata is written to `/opt/kouboo-acceptance/deployments/<commit>.json`.

- [ ] **Step 3: Run migrations only on the isolated acceptance database**

Run:

```bash
ssh aliyun 'docker compose -p kouboo-ecs-acceptance -f /opt/kouboo-acceptance/releases/<commit>/infra/compose/docker-compose.ecs-acceptance.yml exec -T backend alembic upgrade head'
ssh aliyun 'docker exec kouboo-acceptance-postgres psql -U kouboo -d kouboo_acceptance -c "select version_num from alembic_version;"'
```

Expected: migrations apply only to database `kouboo_acceptance` on the acceptance PostgreSQL (port 15432); the pre-existing `kouboo-postgres` container and its databases are untouched.

- [ ] **Step 4: Verify backend and Caddy health and loopback-only binding**

Run:

```bash
ssh aliyun 'curl --fail http://127.0.0.1:18080/health/live'
ssh aliyun 'curl --fail http://127.0.0.1:18080/health/ready'
ssh aliyun 'curl --fail http://127.0.0.1:18081/health/ready'
ssh aliyun 'docker compose -p kouboo-ecs-acceptance ps'
ssh aliyun 'ss -tlnp | grep -E "15432|16379|18080|18081|19000|19001"'
```

Expected: all health checks pass; Caddy on 18081 proxies to the healthy backend; every acceptance port is bound to `127.0.0.1`; ports 80/443 are untouched.

### Task 6: Prove backup and demonstrated restore on the isolated instance

**Files:**
- Create on ECS host: `/opt/kouboo-acceptance/backups/<commit>/`
- Modify: `docs/reports/ecs-g6-acceptance.md`

- [ ] **Step 1: Back up PostgreSQL and Redis**

Run:

```bash
ssh aliyun 'docker exec kouboo-acceptance-postgres pg_dump -U kouboo -d kouboo_acceptance -Fc -f /backups/kouboo_acceptance-<commit>.dump'
ssh aliyun 'docker exec kouboo-acceptance-redis redis-cli -a "$REDIS_PASSWORD" --no-auth-warning bgsave'
```

Copy the resulting dump and the Redis RDB into `/opt/kouboo-acceptance/backups/<commit>/` and record file names, sizes, and SHA-256 in the acceptance report. Never print the Redis password; it comes from the uploaded env file.

- [ ] **Step 2: Demonstrate restore into a scratch database**

Run:

```bash
ssh aliyun 'docker exec kouboo-acceptance-postgres psql -U kouboo -d postgres -c "CREATE DATABASE kouboo_acceptance_restore_check;"'
ssh aliyun 'docker exec kouboo-acceptance-postgres pg_restore -U kouboo -d kouboo_acceptance_restore_check /backups/kouboo_acceptance-<commit>.dump'
ssh aliyun 'docker exec kouboo-acceptance-postgres psql -U kouboo -d kouboo_acceptance_restore_check -c "select version_num from alembic_version;"'
```

Expected: the restored scratch database has the same `alembic_version` and table row counts as the acceptance database. Only the scratch database `kouboo_acceptance_restore_check` may be dropped afterwards; the acceptance database, the production database, and all volumes are never dropped.

- [ ] **Step 3: Record the restore evidence**

Update `docs/reports/ecs-g6-acceptance.md` with the backup files, SHA-256 values, restore commands, verification query outputs, and timestamps.

Expected: a third party can re-run the same restore from the recorded artifacts.

### Task 7: Provision Worker credentials and prove the cross-host lifecycle

**Files:**
- Modify on GPU host: the `kouboo-gpu` Worker environment only.
- Modify: `docs/reports/ecs-g6-acceptance.md`

- [ ] **Step 1: Establish the explicit Worker-to-ECS tunnel**

The operator explicitly provisions an SSH key for the GPU host to reach ECS (no implicit credential creation), then starts a local port-forward from the GPU host:

```bash
ssh -N -L 18080:127.0.0.1:18080 aliyun
```

Expected: `curl --fail http://127.0.0.1:18080/health/live` succeeds on the GPU host; no ECS firewall, security-group, or port binding changes are made.

- [ ] **Step 2: Provision the Worker credential explicitly**

Set `GPU_WORKER_TOKEN` on the GPU host Worker environment to the same operator-supplied value as the ECS acceptance backend, set `KOUBOO_API_URL=http://127.0.0.1:18080`, and restart only the `kouboo-gpu` Worker. The token value never appears in Git, command output, or logs.

- [ ] **Step 3: Prove registration, claim, heartbeat, cancel, and complete**

Using the `tests/fault_injection/` and `tests/e2e/` harnesses from the GPU deployment plan pointed at `http://127.0.0.1:18080` on the GPU host, record with task IDs and timestamps:

```text
1. Worker registers capabilities and runtime info against the ECS acceptance backend
2. Worker claims a task and renews its lease (heartbeats visible in backend logs)
3. A task cancelled mid-flight reaches terminal cancelled with no output object
4. A task completes with exactly one final output object
```

Expected: all four transitions have real assertions and fresh timestamps; evidence lands in `docs/reports/ecs-g6-acceptance.md`.

- [ ] **Step 4: Collect real OSS online smoke evidence, or record it as pending**

If the operator supplied real Alibaba Cloud OSS credentials, run a non-destructive online smoke against a dedicated acceptance prefix `acceptance-g6/`: upload one small object, download it, verify SHA-256, then delete only that test object. Record the result as a separate section from the MinIO contract evidence. If no OSS credentials are available, record `OSS online evidence: pending` and note that G7 cannot pass without it unless `docs/reports/mvp-acceptance.md` records it as a release blocker.

### Task 8: Exercise rollback and preserve the previous version

**Files:**
- Modify on ECS host: `/opt/kouboo-acceptance/deployments/<commit>.json`
- Modify: `docs/reports/ecs-g6-acceptance.md`

- [ ] **Step 1: Verify rollback metadata**

Read `/opt/kouboo-acceptance/deployments/<commit>.json` and confirm it records the previous release (or `none` for the first acceptance deployment), image tags, Compose revision, and the pre-existing state summary from Task 1.

- [ ] **Step 2: Exercise rollback without data deletion**

Stop the candidate acceptance project with `docker compose -p kouboo-ecs-acceptance stop` (never `down -v`, never volume removal), start the previously recorded release if one exists, verify health, then start the candidate again and re-verify health. For a first deployment the rollback target is the inventoried pre-existing state with the acceptance project stopped.

Expected: both transitions succeed and are appended to the deployment JSON; release directories, volumes, backups, and pre-existing containers are all preserved.

- [ ] **Step 3: Record the rollback evidence**

Update `docs/reports/ecs-g6-acceptance.md` with the transitions, health outputs, and confirmation that `docker ps -a` still matches the pre-existing baseline outside the acceptance project.

### Task 9: Independent G6 review and handoff to G7

**Files:**
- Modify: `docs/reports/ecs-g6-acceptance.md`

- [ ] **Step 1: Assemble the evidence index**

List in `docs/reports/ecs-g6-acceptance.md`: the current-state inventory, Compose contract test results, dry-run transcript, apply output, migration output, backend/Caddy health, backup and demonstrated-restore evidence, Worker lifecycle evidence, rollback transitions, and the OSS online smoke result or its pending status.

- [ ] **Step 2: Scan for leaked secrets**

Sample acceptance container logs and the report for `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `SECRET_KEY`, and `GPU_WORKER_TOKEN` values.

Expected: no secret value appears anywhere.

- [ ] **Step 3: Obtain the independent G6 verdict**

A verifier who did not perform the deployment re-runs the read-only inventory diff, checks loopback-only bindings, isolated volumes, preserved previous version, and the restore artifacts.

Expected: `G6 APPROVED` is recorded in `docs/reports/ecs-g6-acceptance.md`; otherwise remain at G6 with actionable findings.

- [ ] **Step 4: Commit G6 evidence and hand off to G7**

Run:

```powershell
git add docs/reports/ecs-g6-acceptance.md
git commit -m "docs: record Kouboo G6 ECS deployment evidence"
```

Expected: do not push or merge. G7 cross-host acceptance (end-to-end MP4, Douyin canary, performance, task 0–28 reclassification, final reports) runs through this ECS control plane per master plan Task 4.
