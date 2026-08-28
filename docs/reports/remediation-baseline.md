# Kouboo Remediation Baseline (G0)

**Status:** DONE_WITH_CONCERNS
**Captured:** 2026-08-05 01:18:40 to 01:21:38 (UTC+08:00, Asia/Shanghai)
**Scope:** Fresh baseline collection only; no code fixes, dependency-install command, deployment, database change, or system configuration change was performed.

## Source and environment

- Worktree: `D:\AI-Agent-Workspaces\kouboo\worktrees\g0-baseline-remediation-codex`
- Branch: `ai/g0-baseline-remediation/codex`
- HEAD: `e743f404505aa4efbcb0e6c62aa714c53c2fddfa`
- Linked-worktree check: `git-dir` was `D:/kouboo/.git/worktrees/g0-baseline-remediation-codex`; `common-dir` was `D:/kouboo/.git`. They were different.
- Initial status: clean (`git status --short --branch` reported only `## ai/g0-baseline-remediation/codex`).
- OS: Microsoft Windows NT 10.0.26200.0
- PowerShell: 5.1.26100.8875
- Python: 3.12.10
- pytest: 8.3.4
- Flutter: 3.44.8, stable channel
- Full external log directory: `D:\AI-Agent-Workspaces\kouboo\logs\g0-baseline-remediation\`
- Environment evidence: `environment.log`; exit-code manifest: `exit-codes.tsv`.
- Final Git evidence: `07-final-git-evidence.log`.

## Fresh command results

Evidence file names below are relative to the external log directory. `not run` means the relevant test-execution phase was not requested or was never reached. `not reported` means the fresh output contained no numeric counter; it must not be read as zero. A numeric `0` is used only when the output explicitly reported zero.

| Command | Exit | Passed | Failed | Errors | Skipped | Evidence file |
|---|---:|---:|---:|---:|---:|---|
| `python -m pytest backend/tests --collect-only -q` | 4 | not run | not run | not reported | not run | `01-backend-collect.log` |
| `python -m pytest backend/tests -q` | 4 | not reported | not reported | not reported | not reported | `02-backend-tests.log` |
| `python -m pytest gpu_worker/tests --collect-only -q` | 2 | not run | not run | 6 | not run | `03-gpu-collect.log` |
| `python -m pytest gpu_worker/tests -q` | 2 | not reported | not reported | 6 | not reported | `04-gpu-tests.log` |
| `flutter analyze` (from `mobile`) | 1 | not run | not run | not reported | not run | `05-flutter-analyze.log` |
| `flutter test --reporter expanded` (from `mobile`) | 1 | 0 | 3 | not reported | not reported | `06-flutter-test.log` |

## Collection and load errors

### Backend

Both backend commands stopped while importing `backend/tests/conftest.py`, before pytest emitted a numeric test summary. Importing `app.main` reached `Settings()` and raised a Pydantic validation error:

- `debug` received `release`, which could not be parsed as a boolean.
- Required configuration was missing for `database_url`, `redis_url`, `secret_key`, `s3_endpoint`, `s3_access_key`, `s3_secret_key`, and `s3_bucket`.

The logs identify the conftest import failure but do not print an aggregate error count, so the table records `not reported`, not `1`.

### GPU worker

Both GPU worker commands reported six collection errors, all `ModuleNotFoundError: No module named 'worker'`:

- `gpu_worker/tests/asr/test_segmenter.py`
- `gpu_worker/tests/avatar/test_avatar_library.py`
- `gpu_worker/tests/avatar/test_preprocessing.py`
- `gpu_worker/tests/avatar/test_video_quality.py`
- `gpu_worker/tests/copywriting/test_emotion_contract.py`
- `gpu_worker/tests/copywriting/test_rewrite_contract.py`

The collect-only output explicitly reported `205 tests collected, 6 errors`. The normal test command explicitly reported `1 warning, 6 errors`; execution was interrupted during collection.

### Flutter tests

The expanded reporter explicitly ended at `+0 -3` and listed three failing test loads. All were compilation failures caused by missing generated Mockito files and their resulting missing mock types/methods:

- `test/auth/auth_provider_test.mocks.dart`
- `test/auth/auth_service_test.mocks.dart`
- `test/core/api_client_test.mocks.dart`

The three failing loads are recorded as `Failed = 3`. Flutter did not emit a separate numeric error counter, so `Errors = not reported`.

## Failure categories and warnings

1. **Backend configuration/import:** invalid `debug` value plus seven absent required settings prevent conftest loading.
2. **GPU worker package resolution:** the `worker` package is not importable from the repository-root pytest invocations.
3. **Flutter analyzer environment:** `flutter analyze` resolved dependencies, then stopped because Windows plugin builds require symlink support and Developer Mode was not enabled. No analyzer issue count was produced. System settings were not changed.
4. **Flutter test generation prerequisite:** three generated `*.mocks.dart` files were absent, causing compile/load failures.
5. **pytest warning:** both GPU outputs identify an unregistered `pytest.mark.integration` at `gpu_worker/tests/integration/test_p3_pipeline.py:477`; the normal test run summarizes one warning.
6. **Flutter dependency behavior:** the Flutter CLI printed `Resolving dependencies...` / `Downloading packages...` as part of the required command. No separate dependency installation command was run, and no dependency file was intentionally edited.

## Final repository state and generated caches

After committing the report, the execution worktree was inspected again at `afda35b08d95dce96d30fa3b312c40730347de8d`:

- `git status --short --untracked-files=all` produced no output and exited 0.
- `git diff --check` produced no output and exited 0.
- Three tracked Windows Flutter plugin registrant files that the Flutter command transiently touched had been restored to their exact `HEAD` content before the commit.
- `git status --short --ignored --untracked-files=all` found 85 ignored generated files: 13 backend `__pycache__`/`.pyc` files, 48 GPU worker `__pycache__`/`.pyc` files, 15 files under `mobile/.dart_tool`, one `mobile/.flutter-plugins-dependencies` file, and eight files under `mobile/build`.
- These ignored caches were neither deleted nor committed. The exact commands, exit codes, and grouped counts are preserved in `07-final-git-evidence.log`.

## Skip reasons

No fresh output reported a skipped-test count or a skip reason. The collect-only commands did not execute tests by design; the backend and GPU normal test commands stopped before test execution; `flutter analyze` is not a test run and did not reach analysis; the Flutter test output reported only 0 passes and 3 failing loads. Consequently no skipped value is inferred as zero.

## Command timing

| Evidence file | Started (UTC+08:00) | Finished (UTC+08:00) |
|---|---|---|
| `01-backend-collect.log` | 2026-08-05T01:18:40.2339093+08:00 | 2026-08-05T01:18:46.2787870+08:00 |
| `02-backend-tests.log` | 2026-08-05T01:18:58.5879291+08:00 | 2026-08-05T01:19:02.9613952+08:00 |
| `03-gpu-collect.log` | 2026-08-05T01:19:18.7427441+08:00 | 2026-08-05T01:19:49.0602506+08:00 |
| `04-gpu-tests.log` | 2026-08-05T01:20:01.1207913+08:00 | 2026-08-05T01:20:21.2644555+08:00 |
| `05-flutter-analyze.log` | 2026-08-05T01:20:33.3855719+08:00 | 2026-08-05T01:20:42.7073196+08:00 |
| `06-flutter-test.log` | 2026-08-05T01:21:02.9538740+08:00 | 2026-08-05T01:21:38.8736834+08:00 |

## Baseline conclusion

All six requested commands were freshly invoked and fully logged even when earlier commands failed. The baseline is not green: backend and GPU worker are blocked at collection/import, Flutter analysis is blocked by the host symlink setting, and Flutter tests have three compile/load failures. These are recorded as baseline evidence only; no remediation was attempted.
