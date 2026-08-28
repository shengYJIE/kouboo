"""Real PostgreSQL admission tests; never point TEST_DATABASE_URL at production."""
import asyncio
import os
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models import User, Worker
from app.models.task import Task, TaskStatus, TaskType
from app.services.generation_queue import QueueLimitError, enqueue_generation
from app.services.task_dispatcher import find_and_claim_task


@pytest.fixture
async def pg_session_factory():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is required")
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if not database_url.startswith("postgresql+asyncpg://"):
        pytest.fail("TEST_DATABASE_URL must use PostgreSQL")

    schema = f"kouboo_queue_test_{uuid4().hex}"
    assert re.fullmatch(r"kouboo_queue_test_[a-f0-9]{32}", schema)
    admin_engine = create_async_engine(database_url)
    engine = None
    try:
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(
            database_url,
            connect_args={"server_settings": {"search_path": schema}},
        )
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    finally:
        if engine is not None:
            await engine.dispose()
        assert schema.startswith("kouboo_queue_test_")
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin_engine.dispose()


async def _create_users(session_factory, count: int) -> list[int]:
    async with session_factory() as session:
        users = [
            User(email=f"pg-queue-{uuid4().hex}@example.com", hashed_password="unused")
            for _ in range(count)
        ]
        session.add_all(users)
        await session.commit()
        return [user.id for user in users]


async def _enqueue(session_factory, owner_user_id: int, number: int, key: str | None = None):
    async with session_factory() as session:
        return await enqueue_generation(
            session,
            owner_user_id=owner_user_id,
            payload={"request": number},
            idempotency_key=key,
        )


@pytest.mark.postgres
async def test_concurrent_same_user_admission_accepts_only_two(pg_session_factory):
    owner_user_id = (await _create_users(pg_session_factory, 1))[0]

    results = await asyncio.gather(
        *(_enqueue(pg_session_factory, owner_user_id, number) for number in range(3)),
        return_exceptions=True,
    )

    accepted = [result for result in results if isinstance(result, Task)]
    rejected = [result for result in results if isinstance(result, QueueLimitError)]
    assert len(accepted) == 2
    assert [error.code for error in rejected] == ["USER_QUEUE_LIMIT"]


@pytest.mark.postgres
async def test_concurrent_global_admission_accepts_only_twenty(pg_session_factory):
    owner_ids = await _create_users(pg_session_factory, 21)

    results = await asyncio.gather(
        *(
            _enqueue(pg_session_factory, owner_user_id, number)
            for number, owner_user_id in enumerate(owner_ids)
        ),
        return_exceptions=True,
    )

    accepted = [result for result in results if isinstance(result, Task)]
    rejected = [result for result in results if isinstance(result, QueueLimitError)]
    assert len(accepted) == 20
    assert [error.code for error in rejected] == ["QUEUE_FULL"]


@pytest.mark.postgres
async def test_concurrent_idempotent_admission_creates_one_task(pg_session_factory):
    owner_user_id = (await _create_users(pg_session_factory, 1))[0]
    key = f"same-{uuid4().hex}"

    results = await asyncio.gather(
        *(
            _enqueue(pg_session_factory, owner_user_id, number, key)
            for number in range(10)
        )
    )

    assert len({task.id for task in results}) == 1
    async with pg_session_factory() as session:
        count = await session.scalar(select(func.count(Task.id)))
    assert count == 1


@pytest.mark.postgres
async def test_generation_claim_uses_original_time_then_id(pg_session_factory):
    owner_ids = await _create_users(pg_session_factory, 3)
    async with pg_session_factory() as session:
        worker = Worker(
            worker_id=f"pg-fifo-{uuid4().hex}",
            capabilities_json='["video_generation"]',
            model_versions_json="{}",
            available_vram_mib=8192,
            max_concurrency=3,
            active_tasks=0,
            enabled=True,
            last_seen_at=datetime.now(timezone.utc),
        )
        session.add(worker)
        same_time = datetime(2026, 8, 16, tzinfo=timezone.utc)
        tasks = [
            Task(
                owner_user_id=owner_user_id,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.PENDING,
                required_capability="video_generation",
                input_data="{}",
                original_queued_at=(
                    same_time + timedelta(seconds=1) if number == 0 else same_time
                ),
                created_at=datetime(2026, 8, 17, tzinfo=timezone.utc)
                + timedelta(seconds=number),
                stage="queued",
            )
            for number, owner_user_id in enumerate(owner_ids)
        ]
        session.add_all(tasks)
        await session.commit()

        claimed = [
            (await find_and_claim_task(session, worker.worker_id, 300))[0].id
            for _ in tasks
        ]

    assert claimed == [tasks[1].id, tasks[2].id, tasks[0].id]


@pytest.mark.postgres
async def test_concurrent_claims_allow_one_processing_task_per_user(pg_session_factory):
    owner_user_id = (await _create_users(pg_session_factory, 1))[0]
    async with pg_session_factory() as session:
        workers = [
            Worker(
                worker_id=f"pg-single-user-{number}-{uuid4().hex}",
                capabilities_json='["video_generation"]',
                model_versions_json="{}",
                available_vram_mib=8192,
                max_concurrency=1,
                active_tasks=0,
                enabled=True,
                last_seen_at=datetime.now(timezone.utc),
            )
            for number in range(2)
        ]
        tasks = [
            Task(
                owner_user_id=owner_user_id,
                task_type=TaskType.VIDEO_GENERATION,
                status=TaskStatus.PENDING,
                required_capability="video_generation",
                input_data="{}",
                stage="queued",
            )
            for _ in range(2)
        ]
        session.add_all([*workers, *tasks])
        await session.commit()
        worker_ids = [worker.worker_id for worker in workers]

    async def claim(worker_id: str):
        async with pg_session_factory() as session:
            return await find_and_claim_task(session, worker_id, 300)

    results = await asyncio.gather(*(claim(worker_id) for worker_id in worker_ids))

    assert sum(result is not None for result in results) == 1
    async with pg_session_factory() as session:
        processing = await session.scalar(
            select(func.count(Task.id)).where(Task.status == TaskStatus.PROCESSING)
        )
    assert processing == 1
