"""Fault tests that cross real Kouboo application and service boundaries."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from botocore.exceptions import ClientError
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.health import readiness
from app.config import get_settings
from app.db.session import get_db
from app.main import create_app
from app.models.task import Task, TaskStatus, TaskType
from app.models.user import User
from app.services.password import hash_password
from app.services.storage import StorageService


async def _create_user(db_session: AsyncSession, email: str = "fault@example.com") -> User:
    user = User(email=email, hashed_password=hash_password("ValidPassword123!"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.mark.asyncio
async def test_readiness_reports_database_failure():
    db = AsyncMock()
    db.execute.side_effect = RuntimeError("database unavailable")
    redis = MagicMock()
    redis.ping = AsyncMock(return_value=True)

    response = await readiness(db=db, redis=redis)

    assert isinstance(response, JSONResponse)
    assert response.status_code == 503
    assert response.body == (
        b'{"status":"unavailable","database":"unavailable","redis":"ready"}'
    )


@pytest.mark.asyncio
async def test_readiness_reports_redis_failure():
    db = AsyncMock()
    redis = MagicMock()
    redis.ping = AsyncMock(side_effect=RuntimeError("redis unavailable"))

    response = await readiness(db=db, redis=redis)

    assert isinstance(response, JSONResponse)
    assert response.status_code == 503
    assert response.body == (
        b'{"status":"unavailable","database":"ready","redis":"unavailable"}'
    )


@pytest.mark.asyncio
async def test_storage_delete_retries_transient_failure():
    service = StorageService()
    transient_error = ClientError(
        {"Error": {"Code": "ServiceUnavailable"}, "ResponseMetadata": {"HTTPStatusCode": 503}},
        "DeleteObject",
    )
    service.client = MagicMock()
    service.client.delete_object.side_effect = [transient_error, {}]

    service.delete_object("users/1/assets/video/output.mp4")

    assert service.client.delete_object.call_count == 2


@pytest.mark.asyncio
async def test_storage_delete_non_transient_error_raises_immediately():
    """Non-transient S3 errors (403 AccessDenied) are re-raised without retry."""
    service = StorageService()
    non_transient_error = ClientError(
        {"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}},
        "DeleteObject",
    )
    service.client = MagicMock()
    service.client.delete_object.side_effect = non_transient_error

    with pytest.raises(ClientError) as exc_info:
        service.delete_object("users/1/forbidden.mp4")

    assert exc_info.value is non_transient_error
    assert service.client.delete_object.call_count == 1


@pytest.mark.asyncio
async def test_storage_delete_bounded_retries_on_repeated_transient_failure():
    """Repeated transient 5xx failures have a maximum of 3 total calls."""
    service = StorageService()
    transient_error = ClientError(
        {"Error": {"Code": "InternalError"}, "ResponseMetadata": {"HTTPStatusCode": 500}},
        "DeleteObject",
    )
    service.client = MagicMock()
    service.client.delete_object.side_effect = transient_error

    with pytest.raises(ClientError) as exc_info:
        service.delete_object("users/1/always-fails.mp4")

    assert exc_info.value is transient_error
    assert service.client.delete_object.call_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("error_class,error_arg", [
    ("ConnectionError", {"error": "connection reset"}),
    ("ReadTimeoutError", {"endpoint_url": "http://s3", "operation_name": "DeleteObject"}),
])
async def test_storage_delete_retries_connection_timeout(error_class, error_arg):
    """Botocore connection/timeout transient failures are retried."""
    from botocore import exceptions as botocore_exceptions

    service = StorageService()
    error_cls = getattr(botocore_exceptions, error_class)
    transient_error = error_cls(**error_arg)
    service.client = MagicMock()
    service.client.delete_object.side_effect = [transient_error, {}]

    service.delete_object("users/1/retry-connection.mp4")

    assert service.client.delete_object.call_count == 2


@pytest.mark.asyncio
async def test_expired_lease_is_reclaimed(
    client: AsyncClient, db_session: AsyncSession
):
    from app.models.worker import Worker

    user = await _create_user(db_session)

    # B3: Register replacement worker with capability/VRAM
    replacement_worker = Worker(
        worker_id="replacement-worker",
        capabilities_json='["video_generation"]',
        model_versions_json="{}",
        available_vram_mib=8192,
        max_concurrency=2,
        active_tasks=0,
        enabled=True,
        last_seen_at=datetime.now(timezone.utc)
    )
    db_session.add(replacement_worker)
    await db_session.commit()

    task = Task(
        owner_user_id=user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        required_capability="video_generation",
        worker_id="offline-worker",
        lease_token="expired-offline-token",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        input_data='{"script": "test"}',
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.post(
        "/worker/claim",
        json={"worker_id": "replacement-worker", "lease_duration_seconds": 300},
        headers={"X-Worker-Token": get_settings().gpu_worker_token},
    )

    assert response.status_code == 200
    assert response.json()["task_id"] == task.id
    await db_session.refresh(task)
    assert task.worker_id == "replacement-worker"
    assert task.lease_expires_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)


@pytest.mark.asyncio
async def test_duplicate_task_submission_returns_original_task(
    client: AsyncClient, db_session: AsyncSession, auth_headers
):
    user = await _create_user(db_session)
    payload = {
        "task_type": "video_generation",
        "input_data": {"script": "same work"},
        "idempotency_key": "stable-request-key",
    }

    first = await client.post("/tasks", json=payload, headers=auth_headers(user.id))
    second = await client.post("/tasks", json=payload, headers=auth_headers(user.id))

    assert first.status_code == 201
    assert second.status_code in (200, 201)
    assert second.json()["id"] == first.json()["id"]


@pytest.mark.asyncio
async def test_processing_task_can_be_cancelled(
    client: AsyncClient, db_session: AsyncSession, auth_headers
):
    user = await _create_user(db_session)
    task = Task(
        owner_user_id=user.id,
        task_type=TaskType.VIDEO_GENERATION,
        status=TaskStatus.PROCESSING,
        worker_id="worker-1",
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        input_data='{"script": "cancel me"}',
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    response = await client.post(f"/tasks/{task.id}/cancel", headers=auth_headers(user.id))

    assert response.status_code == 204
    await db_session.refresh(task)
    assert task.cancel_requested is True


@pytest.mark.asyncio
async def test_failed_task_commit_leaves_no_persisted_task(
    engine, db_session: AsyncSession, auth_headers
):
    user = await _create_user(db_session)
    app = create_app()

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    original_flush = db_session.flush

    async def fail_commit():
        await original_flush()
        raise RuntimeError("injected commit failure")

    db_session.commit = fail_commit
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        with pytest.raises(RuntimeError, match="injected commit failure"):
            await client.post(
                "/tasks",
                json={"task_type": "video_generation", "input_data": {"marker": "rollback"}},
                headers=auth_headers(user.id),
            )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as independent_session:
        result = await independent_session.execute(
            select(Task).where(Task.input_data.contains('"marker": "rollback"'))
        )
        assert result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_login_rate_limit_returns_429(client: AsyncClient, db_session: AsyncSession):
    """20 wrong-password attempts for one normalized email produce 429 with Retry-After."""
    user = await _create_user(db_session)

    responses = [
        await client.post(
            "/auth/login",
            json={"email": user.email, "password": "wrong-password"},
        )
        for _ in range(20)
    ]

    rate_limited = [r for r in responses if r.status_code == 429]
    assert rate_limited, "20 wrong-password attempts must trigger rate limit"

    retry_after = rate_limited[0].headers.get("Retry-After")
    assert retry_after is not None, "429 response must include Retry-After header"
    assert int(retry_after) > 0, "Retry-After must be a positive integer"


@pytest.mark.asyncio
async def test_redis_incr_failure_does_not_break_valid_login(
    client: AsyncClient, db_session: AsyncSession, fake_redis, caplog
):
    """Redis incr failure does not turn valid login into 500; core auth remains available."""
    import logging

    user = await _create_user(db_session)
    fake_redis.inject_incr_failure(True)
    caplog.set_level(logging.WARNING, logger="app")

    response = await client.post(
        "/auth/login",
        json={"email": user.email, "password": "ValidPassword123!"},
    )

    assert response.status_code == 200, "valid login succeeds despite Redis failure"
    assert "access_token" in response.json()

    # Require at least one WARNING proving limiter attempted Redis and degraded
    app_warnings = [r for r in caplog.records if r.levelno >= logging.WARNING and r.name.startswith("app")]
    assert app_warnings, "limiter Redis failure must emit at least one app WARNING"

    # Verify warning contains neither raw password nor email local part
    log_text = caplog.text.lower()
    assert "validpassword123!" not in log_text, "password must not appear in warning logs"
    assert user.email.split("@")[0].lower() not in log_text, "email local part must be redacted in warning logs"


@pytest.mark.asyncio
async def test_rate_limit_separate_actors_independent_counters(
    client: AsyncClient, db_session: AsyncSession
):
    """Separate actor keys do not share rate limit counters (10-attempt allowance)."""
    user1 = await _create_user(db_session, email="actor1@example.com")
    user2 = await _create_user(db_session, email="actor2@example.com")

    # 11 failures for user1 - last response must be 429
    responses1 = [
        await client.post(
            "/auth/login",
            json={"email": user1.email, "password": "wrong"},
        )
        for _ in range(11)
    ]

    assert responses1[-1].status_code == 429, \
        "actor1 must be rate-limited after 11 wrong attempts"

    # No more than 10 failures for user2 - all must be 401
    responses2 = [
        await client.post(
            "/auth/login",
            json={"email": user2.email, "password": "wrong"},
        )
        for _ in range(10)
    ]

    assert all(r.status_code == 401 for r in responses2), \
        "actor2 must not be rate-limited at 10 attempts (proves counter isolation)"


@pytest.mark.asyncio
async def test_rate_limit_repairs_ttl_after_expire_failure(
    client: AsyncClient, db_session: AsyncSession, fake_redis
):
    """Rate limiter repairs missing TTL when expire fails on first request."""
    import hashlib

    user = await _create_user(db_session, email="repair@example.com")

    # First request: incr succeeds, expire fails, limiter fails open
    fake_redis.inject_expire_failure(True)
    first_response = await client.post(
        "/auth/login",
        json={"email": user.email, "password": "wrong-password"},
    )

    assert first_response.status_code == 401, "first request returns 401 despite expire failure"

    # Derive the expected Redis key using approved SHA-256 format
    normalized_email = user.email.strip().lower()
    email_hash = hashlib.sha256(normalized_email.encode()).hexdigest()
    rate_limit_key = f"ratelimit:login:{email_hash}"

    # Key exists with no TTL after expire failure
    ttl_after_first = await fake_redis.ttl(rate_limit_key)
    assert ttl_after_first == -1, "key exists with no TTL after expire failure"

    # Second request: expire works, should repair TTL
    fake_redis.inject_expire_failure(False)
    second_response = await client.post(
        "/auth/login",
        json={"email": user.email, "password": "wrong-password"},
    )

    assert second_response.status_code == 401, "second request returns 401"

    # Verify TTL was repaired (should be positive now)
    ttl_after_second = await fake_redis.ttl(rate_limit_key)
    assert ttl_after_second > 0, \
        f"TTL must be repaired to positive value after second request, got {ttl_after_second}"
