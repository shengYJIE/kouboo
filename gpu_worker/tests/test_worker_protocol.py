"""GPU Worker HTTP protocol tests - registration, lease tokens, and cancellation"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import numpy as np
import pytest

from main import GPUWorker


async def make_worker(
    tmp_path,
    *,
    heartbeat_cancelled: bool = False,
    claim_capability: str | None = None,
):
    """Create a test worker with MockTransport and request recording"""
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/worker/claim":
            claim = {
                "task_id": 42,
                "task_type": "video_generation",
                "input_data": {},
                "lease_token": "lease-42",
                "lease_expires_at": "2026-08-05T12:00:00Z",
            }
            if claim_capability is not None:
                claim["required_capability"] = claim_capability
            return httpx.Response(
                200,
                json=claim,
            )
        if request.url.path.endswith("/heartbeat") and heartbeat_cancelled:
            return httpx.Response(
                409,
                json={
                    "detail": {
                        "code": "TASK_CANCELLED",
                        "message": "cancelled",
                    }
                },
            )
        return httpx.Response(204 if "/tasks/" in request.url.path else 200, json={})

    config = SimpleNamespace(
        worker_id="gpu-test-1",
        api_base_url="http://test",
        worker_token="worker-token",
        poll_interval=0,
        heartbeat_interval=0,
        lease_duration=300,
        capabilities=list(dict.fromkeys(["video_generation", claim_capability]))
        if claim_capability
        else ["video_generation"],
        model_versions={"lstmsync": "256.m.onnx"},
        available_vram_mib=32768,
        max_concurrency=1,
        lstmsync_weights=tmp_path / "256.m.onnx",
        hubert_model=tmp_path / "hubert",
        checkpoints=tmp_path / "checkpoints",
        lstmsync_batch_size=4,
        workspace=tmp_path / "workspace",
    )
    worker = GPUWorker(config)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    return worker, requests


@pytest.mark.asyncio
async def test_register_happens_before_first_claim(tmp_path):
    """Registration sends exact required fields before claim"""
    worker, recorded_requests = await make_worker(tmp_path)
    try:
        await worker._register_worker()
        await worker._claim_task()
    finally:
        await worker.client.aclose()

    assert [request.url.path for request in recorded_requests] == [
        "/worker/register",
        "/worker/claim",
    ]
    payload = json.loads(recorded_requests[0].content)
    assert payload == {
        "worker_id": "gpu-test-1",
        "capabilities": ["video_generation"],
        "model_versions": {"lstmsync": "256.m.onnx"},
        "available_vram_mib": 32768,
        "max_concurrency": 1,
    }


@pytest.mark.asyncio
async def test_lease_token_is_sent_to_heartbeat_complete_and_fail(tmp_path):
    """Heartbeat, complete, and fail all propagate the lease token"""
    from worker.failures import FailureReport

    worker, recorded_requests = await make_worker(tmp_path)
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        await worker._heartbeat_once(progress=30)
        await worker._complete_task(42, {"video_url": "https://example.invalid/out.mp4"})
        await worker._fail_task(42, FailureReport("INJECTED", False, "injected"))
    finally:
        await worker.client.aclose()

    bodies = [json.loads(request.content) for request in recorded_requests]
    assert [body["lease_token"] for body in bodies] == ["lease-42"] * 3
    assert bodies[2]["error_message"] == "injected"
    assert bodies[2]["error_code"] == "INJECTED"
    assert bodies[2]["retryable"] is False


@pytest.mark.asyncio
async def test_heartbeat_sends_real_stage_and_free_vram(tmp_path):
    worker, recorded_requests = await make_worker(tmp_path)
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"
    worker.current_progress = 70
    worker.current_stage = "lipsync"
    worker.current_stage_progress = 40
    worker.free_vram_mib = lambda: 6144

    try:
        await worker._heartbeat_once()
    finally:
        await worker.client.aclose()

    body = json.loads(recorded_requests[0].content)
    assert body["progress"] == 70
    assert body["stage"] == "lipsync"
    assert body["stage_progress"] == 40
    assert body["available_vram_mib"] == 6144


@pytest.mark.asyncio
async def test_complete_task_serializes_numpy_scalars(tmp_path):
    """Model outputs are converted to JSON-native values at the protocol boundary."""
    worker, recorded_requests = await make_worker(tmp_path)
    worker.current_lease_token = "lease-42"

    try:
        await worker._complete_task(
            42,
            {
                "valid": np.bool_(True),
                "validation_result": {
                    "blur_score": np.float32(2.5),
                    "frame_count": np.int64(25),
                },
            },
        )
    finally:
        await worker.client.aclose()

    payload = json.loads(recorded_requests[0].content)
    assert payload["output_data"] == {
        "valid": True,
        "validation_result": {
            "blur_score": 2.5,
            "frame_count": 25,
        },
    }


@pytest.mark.asyncio
async def test_task_cancelled_response_sets_local_event(tmp_path):
    """Exact 409 TASK_CANCELLED response sets cancellation event"""
    worker, _requests = await make_worker(tmp_path, heartbeat_cancelled=True)
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        keep_running = await worker._heartbeat_once(progress=30)
    finally:
        await worker.client.aclose()

    assert keep_running is False
    assert worker.cancel_event.is_set()


@pytest.mark.asyncio
async def test_heartbeat_forbidden_marks_lease_lost(tmp_path):
    """A definite stale lease stops local work instead of being retried."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/heartbeat"):
            return httpx.Response(403, json={"detail": "租约令牌不匹配"})
        return httpx.Response(204)

    worker, _ = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker.current_task_id = 42
    worker.current_lease_token = "stale-lease"

    try:
        keep_running = await worker._heartbeat_once(progress=30)
    finally:
        await worker.client.aclose()

    assert keep_running is False
    assert worker.cancel_event.is_set()


@pytest.mark.asyncio
async def test_registration_retries_transport_failure(tmp_path, monkeypatch):
    """Registration retries transport errors at poll_interval"""
    worker, _requests = await make_worker(tmp_path)
    worker._register_worker = AsyncMock(
        side_effect=[httpx.ConnectError("offline"), None]
    )
    sleep = AsyncMock()
    monkeypatch.setattr("main.asyncio.sleep", sleep)
    try:
        await worker._register_until_ready()
    finally:
        await worker.client.aclose()

    assert worker._register_worker.await_count == 2
    sleep.assert_awaited_once_with(worker.config.poll_interval)


@pytest.mark.asyncio
async def test_registration_http_5xx_retries(tmp_path):
    """Registration retries 5xx errors"""
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        if len(attempts) == 1:
            return httpx.Response(502, json={"detail": "bad gateway"})
        return httpx.Response(200, json={})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )

    try:
        await worker._register_until_ready()
    finally:
        await worker.client.aclose()

    assert len(attempts) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [401, 403, 422])
async def test_registration_http_4xx_terminates(tmp_path, status_code):
    """Registration does not retry 401/403/422"""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"detail": "client error"})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )

    try:
        with pytest.raises(httpx.HTTPStatusError):
            await worker._register_until_ready()
    finally:
        await worker.client.aclose()


@pytest.mark.asyncio
async def test_lease_mismatch_409_marks_lease_lost(tmp_path):
    """A lease-mismatch conflict stops local work."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/heartbeat"):
            return httpx.Response(
                409,
                json={"detail": {"code": "LEASE_MISMATCH", "message": "wrong token"}},
            )
        return httpx.Response(204, json={})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        keep_running = await worker._heartbeat_once(progress=30)
    finally:
        await worker.client.aclose()

    assert keep_running is False
    assert worker.cancel_event.is_set()


@pytest.mark.asyncio
async def test_malformed_409_body_still_marks_lease_lost(tmp_path):
    """Any heartbeat conflict is a definite lost lease."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/heartbeat"):
            return httpx.Response(409, content=b"not json")
        return httpx.Response(204, json={})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        keep_running = await worker._heartbeat_once(progress=30)
    finally:
        await worker.client.aclose()

    assert keep_running is False
    assert worker.cancel_event.is_set()


@pytest.mark.asyncio
async def test_claim_stores_lease_token_and_clears_event(tmp_path):
    """Claiming a task stores lease token and clears cancellation event"""
    worker, _requests = await make_worker(tmp_path)
    worker.cancel_event.set()

    try:
        task = await worker._claim_task()
    finally:
        await worker.client.aclose()

    assert task is not None
    assert worker.current_lease_token == "lease-42"
    assert worker.current_stage == "queued"
    assert not worker.cancel_event.is_set()


@pytest.mark.asyncio
async def test_non_generation_claim_keeps_legacy_progress_contract(tmp_path):
    worker, _requests = await make_worker(tmp_path, claim_capability="asr")

    try:
        await worker._claim_task()
    finally:
        await worker.client.aclose()

    assert worker.current_stage is None


@pytest.mark.asyncio
async def test_work_loop_clears_task_and_token_in_finally(tmp_path, monkeypatch):
    """Work loop clears task_id and lease_token in finally block"""
    worker, _requests = await make_worker(tmp_path)
    worker._execute_task = AsyncMock(return_value={"video_url": "https://example.invalid/out.mp4"})
    worker._complete_task = AsyncMock()

    try:
        await worker._work_loop()
    finally:
        await worker.client.aclose()

    assert worker.current_task_id is None
    assert worker.current_lease_token is None


@pytest.mark.asyncio
async def test_complete_task_cancellation_raises_task_cancelled(tmp_path):
    """Complete receives 409 TASK_CANCELLED and raises TaskCancelled"""
    from main import TaskCancelled

    def handler(request: httpx.Request) -> httpx.Response:
        if "/complete" in request.url.path:
            return httpx.Response(
                409,
                json={"detail": {"code": "TASK_CANCELLED", "message": "cancelled"}},
            )
        return httpx.Response(204, json={})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        with pytest.raises(TaskCancelled):
            await worker._complete_task(42, {"video_url": "https://example.invalid/out.mp4"})
        assert worker.cancel_event.is_set()
    finally:
        await worker.client.aclose()


@pytest.mark.asyncio
async def test_fail_task_cancellation_raises_task_cancelled(tmp_path):
    """Fail receives 409 TASK_CANCELLED and raises TaskCancelled"""
    from main import TaskCancelled
    from worker.failures import FailureReport

    def handler(request: httpx.Request) -> httpx.Response:
        if "/fail" in request.url.path:
            return httpx.Response(
                409,
                json={"detail": {"code": "TASK_CANCELLED", "message": "cancelled"}},
            )
        return httpx.Response(204, json={})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker.current_task_id = 42
    worker.current_lease_token = "lease-42"

    try:
        with pytest.raises(TaskCancelled):
            await worker._fail_task(
                42, FailureReport("GENERATION_FAILED", False, "error")
            )
        assert worker.cancel_event.is_set()
    finally:
        await worker.client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["_complete_task", "_fail_task"])
@pytest.mark.parametrize("status_code", [403, 409])
async def test_settlement_lost_lease_stops_local_work(
    tmp_path, method_name, status_code
):
    """Definite settlement rejection stops work for the stale lease."""
    from main import TaskCancelled

    def handler(request: httpx.Request) -> httpx.Response:
        detail = (
            {"code": "LEASE_MISMATCH", "message": "wrong token"}
            if status_code == 409
            else "forbidden"
        )
        return httpx.Response(status_code, json={"detail": detail})

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker.current_task_id = 42
    worker.current_lease_token = "stale-lease"

    method = getattr(worker, method_name)
    args = (42, {"video_url": "https://example.invalid/out.mp4"})
    if method_name == "_fail_task":
        from worker.failures import FailureReport

        args = (42, FailureReport("GENERATION_FAILED", False, "error"))

    try:
        with pytest.raises(TaskCancelled):
            await method(*args)
        assert worker.cancel_event.is_set()
    finally:
        await worker.client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["server_error", "transport_error"])
async def test_complete_ack_failure_is_not_reported_as_task_failure(tmp_path, failure):
    """An uncertain completion ACK must not be converted into a business failure."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/worker/claim":
            return httpx.Response(
                200,
                json={
                    "task_id": 42,
                    "task_type": "video_generation",
                    "input_data": {},
                    "lease_token": "lease-42",
                    "lease_expires_at": "2026-08-05T12:00:00Z",
                },
            )
        if request.url.path.endswith("/complete"):
            if failure == "transport_error":
                raise httpx.ConnectError("offline", request=request)
            return httpx.Response(500, json={"detail": "server error"})
        return httpx.Response(204)

    worker, _requests = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )
    worker._execute_task = AsyncMock(
        return_value={"video_url": "https://example.invalid/out.mp4"}
    )
    worker._heartbeat_loop = AsyncMock()
    worker._fail_task = AsyncMock()

    try:
        await worker._work_loop()
    finally:
        await worker.client.aclose()

    worker._fail_task.assert_not_awaited()
    assert not worker.cancel_event.is_set()


@pytest.mark.asyncio
async def test_start_orders_model_load_registration_work_loop(tmp_path, monkeypatch):
    """start() calls model load, then registration, then work loop"""
    call_order = []

    async def mock_register_until_ready():
        call_order.append("register")

    async def mock_work_loop():
        call_order.append("work_loop")
        worker.shutdown = True

    def mock_create_lstmsync_runner(weights, hubert, checkpoints, *, batch_size):
        assert batch_size == 4
        call_order.append("model_load")
        return "mock_runner"

    def mock_signal(signum, handler):
        call_order.append("signal")

    def mock_load_generation_models():
        call_order.append("generation_model_load")

    monkeypatch.setattr("main.create_lstmsync_runner", mock_create_lstmsync_runner)
    monkeypatch.setattr("main.signal.signal", mock_signal)
    monkeypatch.setattr("worker.runner.shutil.which", lambda _binary: "/usr/bin/tool")

    worker, _requests = await make_worker(tmp_path)
    worker._load_generation_models = mock_load_generation_models
    worker._register_until_ready = mock_register_until_ready
    worker._work_loop = mock_work_loop

    try:
        await worker.start()
    finally:
        await worker.client.aclose()

    assert call_order == [
        "model_load",
        "generation_model_load",
        "signal",
        "signal",
        "register",
        "work_loop",
    ]
    assert worker.lstmsync_runner == "mock_runner"


@pytest.mark.asyncio
async def test_work_loop_task_cancelled_in_execute_skips_fail_task(tmp_path):
    """TaskCancelled during execute does not send fail_task and clears state"""
    from main import TaskCancelled

    worker, recorded_requests = await make_worker(tmp_path)
    worker._execute_task = AsyncMock(side_effect=TaskCancelled("cancelled during execution"))
    worker._complete_task = AsyncMock()
    worker._fail_task = AsyncMock()

    try:
        await worker._work_loop()
    finally:
        await worker.client.aclose()

    worker._execute_task.assert_awaited_once()
    worker._complete_task.assert_not_awaited()
    worker._fail_task.assert_not_awaited()
    assert worker.current_task_id is None
    assert worker.current_lease_token is None


@pytest.mark.asyncio
async def test_work_loop_task_cancelled_in_complete_skips_fail_task(tmp_path):
    """TaskCancelled during complete does not send fail_task and clears state"""
    from main import TaskCancelled

    worker, recorded_requests = await make_worker(tmp_path)
    worker._execute_task = AsyncMock(return_value={"video_url": "https://example.invalid/out.mp4"})
    worker._complete_task = AsyncMock(side_effect=TaskCancelled("cancelled during completion"))
    worker._fail_task = AsyncMock()

    try:
        await worker._work_loop()
    finally:
        await worker.client.aclose()

    worker._execute_task.assert_awaited_once()
    worker._complete_task.assert_awaited_once()
    worker._fail_task.assert_not_awaited()
    assert worker.current_task_id is None
    assert worker.current_lease_token is None


@pytest.mark.asyncio
async def test_work_loop_lipsync_cancelled_skips_complete_and_fail(tmp_path):
    """LipsyncCancelled in _execute_task skips complete/fail and clears state"""
    from main import LipsyncCancelled

    worker, recorded_requests = await make_worker(tmp_path)
    worker._execute_task = AsyncMock(side_effect=LipsyncCancelled("cancelled at segment boundary"))
    worker._complete_task = AsyncMock()
    worker._fail_task = AsyncMock()

    try:
        await worker._work_loop()
    finally:
        await worker.client.aclose()

    worker._execute_task.assert_awaited_once()
    worker._complete_task.assert_not_awaited()
    worker._fail_task.assert_not_awaited()
    assert worker.current_task_id is None
    assert worker.current_lease_token is None


@pytest.mark.asyncio
async def test_claim_sends_worker_capabilities(tmp_path):
    """Claim request sends Worker's current capabilities to backend"""
    worker, recorded_requests = await make_worker(tmp_path)

    # Override config capabilities
    worker.config.capabilities = ["lipsync", "asr"]

    try:
        await worker._claim_task()
    finally:
        await worker.client.aclose()

    # Find the claim request
    claim_requests = [r for r in recorded_requests if r.url.path == "/worker/claim"]
    assert len(claim_requests) == 1

    payload = json.loads(claim_requests[0].content)
    assert payload["worker_id"] == "gpu-test-1"
    assert payload["capabilities"] == ["lipsync", "asr"]
    assert payload["lease_duration_seconds"] == 300


@pytest.mark.asyncio
async def test_claim_response_includes_required_capability(tmp_path):
    """Claim response includes required_capability field"""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/worker/claim":
            return httpx.Response(
                200,
                json={
                    "task_id": 42,
                    "task_type": "video_generation",
                    "input_data": {},
                    "lease_token": "lease-42",
                    "lease_expires_at": "2026-08-05T12:00:00Z",
                    "required_capability": "lipsync",
                },
            )
        return httpx.Response(204, json={})

    worker, _ = await make_worker(tmp_path)
    worker.config.capabilities = ["lipsync"]
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )

    try:
        task = await worker._claim_task()
    finally:
        await worker.client.aclose()

    assert task is not None
    assert task["required_capability"] == "lipsync"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("worker_capabilities", "required_capability"),
    [
        (["video_generation"], "asr"),
        (["unknown"], "unknown"),
    ],
)
async def test_claim_rejects_unavailable_or_unknown_capability(
    tmp_path, worker_capabilities, required_capability
):
    """A claimed task must be executable by this Worker's explicit handlers."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/worker/claim":
            return httpx.Response(
                200,
                json={
                    "task_id": 42,
                    "task_type": "video_generation",
                    "input_data": {},
                    "lease_token": "lease-42",
                    "lease_expires_at": "2026-08-05T12:00:00Z",
                    "required_capability": required_capability,
                },
            )
        return httpx.Response(204)

    worker, _ = await make_worker(tmp_path)
    worker.config.capabilities = worker_capabilities
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )

    try:
        task = await worker._claim_task()
    finally:
        await worker.client.aclose()

    assert task is None
    assert worker.current_lease_token is None


@pytest.mark.asyncio
async def test_claim_with_empty_lease_token_is_rejected(tmp_path):
    """Claim response with empty lease token should be rejected"""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/worker/claim":
            return httpx.Response(
                200,
                json={
                    "task_id": 42,
                    "task_type": "video_generation",
                    "input_data": {},
                    "lease_token": "",  # Invalid: empty
                    "lease_expires_at": "2026-08-05T12:00:00Z",
                },
            )
        return httpx.Response(204, json={})

    worker, _ = await make_worker(tmp_path)
    await worker.client.aclose()
    worker.client = httpx.AsyncClient(
        base_url="http://test",
        headers={"X-Worker-Token": "worker-token"},
        transport=httpx.MockTransport(handler),
    )

    try:
        task = await worker._claim_task()
    finally:
        await worker.client.aclose()

    # Worker should reject empty lease token
    assert task is None or not task.get("lease_token")
