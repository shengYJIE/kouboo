# Douyin import performance contract

Date: 2026-08-12

Candidate commit: `1b09620`

## Verified contract

- Backend parser calls per import: 1.
- Backend task IDs created per import: 1.
- Local mocked import request budget: less than 3 seconds.
- Worker remote-source calls per task: 1.
- Worker media downloads per task: 1.
- Stage timings retained: `parse_ms`, `task_create_ms`, `queue_wait_ms`,
  `download_ms`, `asr_ms`, `cleanup_ms`.
- Temporary remote media is removed from the Worker task workspace.
- The handoff media URL is hidden from ordinary user task responses.

Verification commands:

```text
backend: python -m pytest tests/imports/test_performance_contract.py -q
gpu: python -m pytest tests/test_remote_asr_performance.py tests/test_task_handlers.py -q
```

Results: Backend 1 passed; GPU Worker 44 passed.

Real Douyin P50/P95 and the 15/30-second stage targets require the isolated
ECS/RTX candidate because local mocks cannot measure provider, network, model
load, queue, or GPU execution time. No real percentile is claimed here.

