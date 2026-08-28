"""Output cleanup service tests - RED baseline"""
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.models.user import User
from app.models.asset import Asset, AssetType
from app.models.project import Project


def as_utc(dt):
    """Normalize naive datetime to UTC for comparison"""
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


class FakeStorage:
    """Synchronous fake storage matching production contract"""
    def __init__(self):
        self.keys = set()
        self.delete_attempts = []
        self.fail_keys = set()
        self.on_delete = None

    def delete_object(self, key: str):
        """Sync delete matching StorageService.delete_object"""
        self.delete_attempts.append(key)
        if self.on_delete:
            self.on_delete(key)
        if key in self.fail_keys:
            raise Exception(f"Storage failure: {key}")
        self.keys.discard(key)


def require_cleanup_service():
    """Resolve cleanup service or fail precisely"""
    try:
        import app.services.output_cleanup
    except ModuleNotFoundError as exc:
        if exc.name == 'app.services.output_cleanup':
            raise AssertionError("output cleanup service must exist")
        raise

    if not hasattr(app.services.output_cleanup, 'cleanup_expired_outputs'):
        raise AssertionError("output cleanup service must exist")

    func = app.services.output_cleanup.cleanup_expired_outputs

    # After module exists, require all three cleanup fields on Project
    proj_attrs = dir(Project)
    for field in ['cleanup_attempts', 'cleanup_last_error', 'cleanup_retry_at']:
        if field not in proj_attrs:
            raise AssertionError(f"output cleanup service must exist")

    return func


@pytest.fixture
async def test_user(db):
    user = User(email="cleanup@test.com", hashed_password="$argon2id$v=19$m=65536,t=3,p=4$test")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest.fixture
def fake_storage():
    return FakeStorage()


@pytest.fixture
def now():
    return datetime(2026, 8, 6, 12, 0, 0, tzinfo=timezone.utc)


async def create_expired_output(db, user_id, key, expires_at):
    asset = Asset(
        owner_user_id=user_id, asset_type=AssetType.VIDEO, filename=f"{key.split('/')[-1]}.mp4",
        s3_key=key, mime_type="video/mp4", size_bytes=1024000, is_deleted=False
    )
    db.add(asset)
    await db.flush()

    project = Project(
        owner_user_id=user_id, title="Test Output", config_json="{}",
        output_asset_id=asset.id, output_expires_at=expires_at
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    await db.refresh(asset)
    return project, asset


async def create_source_asset(db, user_id, key, asset_type):
    asset = Asset(
        owner_user_id=user_id, asset_type=asset_type, filename=key.split('/')[-1],
        s3_key=key, mime_type="audio/mpeg" if asset_type == AssetType.AUDIO else "video/mp4",
        size_bytes=500000, is_deleted=False
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return asset


@pytest.mark.asyncio
async def test_cleanup_deletes_expired_outputs_in_order(db, test_user, fake_storage, now):
    """Expired outputs selected, object deleted before DB clear, Asset soft-deleted, Project retained"""
    cleanup = require_cleanup_service()

    expired_2d = now - timedelta(days=2)
    expired_1d = now - timedelta(days=1)

    p1, a1 = await create_expired_output(db, test_user.id, "outputs/u1/p1/out.mp4", expired_2d)
    p2, a2 = await create_expired_output(db, test_user.id, "outputs/u1/p2/out.mp4", expired_1d)
    p3, a3 = await create_expired_output(db, test_user.id, "outputs/u1/p3/out.mp4", expired_2d)

    for asset in [a1, a2, a3]:
        fake_storage.keys.add(asset.s3_key)

    # Verify ordering: object deleted before DB metadata cleared
    def verify_delete_before_clear(key):
        for p, a in [(p1, a1), (p2, a2), (p3, a3)]:
            if a.s3_key == key:
                assert p.output_asset_id == a.id, f"Project {p.id} must still reference Asset at delete time"
                assert p.output_expires_at is not None, f"Project {p.id} expiry must still exist at delete time"
                assert a.is_deleted is False, f"Asset {a.id} must not be soft-deleted yet at delete time"

    fake_storage.on_delete = verify_delete_before_clear

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)

    assert result.selected_count == 3
    assert result.deleted_count == 3
    assert result.failed_count == 0
    assert result.next_retry_count == 0
    assert len(result.deleted_output_keys) == 3
    assert len(result.failed_output_keys) == 0

    # Assert exact deterministic order: (expires_at, id)
    expected_order = sorted([(a1.s3_key, expired_2d, p1.id), (a2.s3_key, expired_1d, p2.id),
                              (a3.s3_key, expired_2d, p3.id)], key=lambda x: (x[1], x[2]))
    expected_keys = [k for k, _, _ in expected_order]
    assert fake_storage.delete_attempts == expected_keys
    assert result.deleted_output_keys == expected_keys

    # Verify final state
    for p, a in [(p1, a1), (p2, a2), (p3, a3)]:
        await db.refresh(p)
        await db.refresh(a)
        assert p.id is not None
        assert p.output_asset_id is None
        assert p.output_expires_at is None
        assert a.is_deleted is True


@pytest.mark.asyncio
async def test_cleanup_skips_unexpired_and_retry_not_due(db, test_user, fake_storage, now):
    """Unexpired outputs and retry-not-due outputs untouched"""
    cleanup = require_cleanup_service()

    future = now + timedelta(days=3)
    p_future, a_future = await create_expired_output(db, test_user.id, "outputs/u1/future.mp4", future)
    fake_storage.keys.add(a_future.s3_key)

    expired = now - timedelta(days=1)
    p_retry, a_retry = await create_expired_output(db, test_user.id, "outputs/u1/retry.mp4", expired)
    p_retry.cleanup_retry_at = now + timedelta(hours=2)
    await db.commit()
    fake_storage.keys.add(a_retry.s3_key)

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)

    assert result.selected_count == 0
    assert result.deleted_count == 0
    assert result.failed_count == 0
    assert result.next_retry_count == 0
    assert len(fake_storage.delete_attempts) == 0

    await db.refresh(p_future)
    await db.refresh(a_future)
    assert p_future.output_asset_id == a_future.id
    assert a_future.is_deleted is False


@pytest.mark.asyncio
async def test_cleanup_handles_storage_failure(db, test_user, fake_storage, now):
    """Storage failure returns failed key, keeps Project/output retryable, soft-deletes Asset, records error"""
    cleanup = require_cleanup_service()

    expired = now - timedelta(days=1)
    p, a = await create_expired_output(db, test_user.id, "outputs/u1/fail.mp4", expired)
    fake_storage.keys.add(a.s3_key)
    fake_storage.fail_keys.add(a.s3_key)

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)

    assert result.selected_count == 1
    assert result.deleted_count == 0
    assert result.failed_count == 1
    assert result.next_retry_count == 1
    assert len(result.deleted_output_keys) == 0
    assert len(result.failed_output_keys) == 1
    assert a.s3_key in result.failed_output_keys

    await db.refresh(p)
    await db.refresh(a)

    # Project retains output reference
    assert p.output_asset_id == a.id
    assert as_utc(p.output_expires_at) == expired

    # Asset soft-deleted even though object delete failed
    assert a.is_deleted is True

    # Retry metadata present
    assert p.cleanup_attempts == 1
    assert "Storage failure" in p.cleanup_last_error
    assert as_utc(p.cleanup_retry_at) > now


@pytest.mark.asyncio
async def test_cleanup_backoff_grows_and_caps(db, test_user, fake_storage, now):
    """Exponential backoff with base=60s, cap=24h"""
    cleanup = require_cleanup_service()

    expired = now - timedelta(days=1)
    p, a = await create_expired_output(db, test_user.id, "outputs/u1/backoff.mp4", expired)
    fake_storage.keys.add(a.s3_key)
    fake_storage.fail_keys.add(a.s3_key)

    # Test exact early delays: 60, 120, 240 seconds
    for attempt, expected_delay in [(1, 60), (2, 120), (3, 240)]:
        if attempt > 1:
            p.cleanup_retry_at = now - timedelta(seconds=1)
            await db.commit()

        result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)
        await db.refresh(p)

        # Normalize to UTC before calculating delay
        delay_seconds = (as_utc(p.cleanup_retry_at) - now).total_seconds()
        assert abs(delay_seconds - expected_delay) < 1, f"Attempt {attempt}: expected {expected_delay}s, got {delay_seconds}s"

    # Test cap at 24 hours for high attempt count
    p.cleanup_attempts = 20
    p.cleanup_retry_at = now - timedelta(seconds=1)
    await db.commit()

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)
    await db.refresh(p)

    delay_seconds = (as_utc(p.cleanup_retry_at) - now).total_seconds()
    assert abs(delay_seconds - 86400) < 1, f"High attempt should cap at 86400s, got {delay_seconds}s"


@pytest.mark.asyncio
async def test_cleanup_respects_batch_size(db, test_user, fake_storage, now):
    """batch_size limits deterministic selection by (expires_at, id), rest unaffected"""
    cleanup = require_cleanup_service()

    expired = now - timedelta(days=1)
    items = []
    for i in range(5):
        p, a = await create_expired_output(db, test_user.id, f"outputs/u1/b{i}.mp4", expired)
        fake_storage.keys.add(a.s3_key)
        items.append((p, a))

    # Sort by (expires_at, id) to predict first 2
    items_sorted = sorted(items, key=lambda x: (x[0].output_expires_at, x[0].id))
    first_two_keys = [a.s3_key for p, a in items_sorted[:2]]

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=2)

    assert result.selected_count == 2
    assert result.deleted_count == 2
    assert result.failed_count == 0
    assert result.next_retry_count == 0
    assert len(fake_storage.delete_attempts) == 2
    assert fake_storage.delete_attempts == first_two_keys
    assert result.deleted_output_keys == first_two_keys

    deleted = 0
    untouched = 0
    for p, a in items:
        await db.refresh(p)
        await db.refresh(a)
        if p.output_asset_id is None:
            deleted += 1
            assert a.is_deleted is True
        else:
            untouched += 1
            assert a.is_deleted is False

    assert deleted == 2
    assert untouched == 3


@pytest.mark.asyncio
async def test_cleanup_is_idempotent(db, test_user, fake_storage, now):
    """Second run after success is idempotent, no second storage delete"""
    cleanup = require_cleanup_service()

    expired = now - timedelta(days=1)
    p, a = await create_expired_output(db, test_user.id, "outputs/u1/idem.mp4", expired)
    fake_storage.keys.add(a.s3_key)

    r1 = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)
    assert r1.deleted_count == 1
    assert len(fake_storage.delete_attempts) == 1

    fake_storage.delete_attempts.clear()

    r2 = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)
    assert r2.selected_count == 0
    assert r2.deleted_count == 0
    assert r2.failed_count == 0
    assert r2.next_retry_count == 0
    assert len(fake_storage.delete_attempts) == 0


@pytest.mark.asyncio
async def test_cleanup_preserves_source_assets(db, test_user, fake_storage, now):
    """Long-lived audio/avatar/image keys and DB rows unchanged"""
    cleanup = require_cleanup_service()

    audio = await create_source_asset(db, test_user.id, "users/u1/audio/voice.mp3", AssetType.AUDIO)
    avatar = await create_source_asset(db, test_user.id, "users/u1/avatars/av.mp4", AssetType.VIDEO)
    image = await create_source_asset(db, test_user.id, "users/u1/materials/bg.jpg", AssetType.IMAGE)

    for asset in [audio, avatar, image]:
        fake_storage.keys.add(asset.s3_key)

    expired = now - timedelta(days=1)
    p, out = await create_expired_output(db, test_user.id, "outputs/u1/out.mp4", expired)
    fake_storage.keys.add(out.s3_key)

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)

    assert result.selected_count == 1
    assert result.deleted_count == 1
    assert result.failed_count == 0
    assert out.s3_key in fake_storage.delete_attempts
    assert audio.s3_key not in fake_storage.delete_attempts
    assert avatar.s3_key not in fake_storage.delete_attempts
    assert image.s3_key not in fake_storage.delete_attempts

    for asset in [audio, avatar, image]:
        await db.refresh(asset)
        assert asset.is_deleted is False
        assert asset.s3_key in fake_storage.keys


@pytest.mark.asyncio
async def test_cleanup_rejects_non_output_prefix_as_safety_failure(db, test_user, fake_storage, now):
    """Non-outputs/ source asset never deleted even if referenced by expired Project; retryable safety error"""
    cleanup = require_cleanup_service()

    # Source asset with non-outputs/ prefix
    source = Asset(
        owner_user_id=test_user.id, asset_type=AssetType.VIDEO, filename="avatar.mp4",
        s3_key="users/u1/avatars/av.mp4", mime_type="video/mp4", size_bytes=500000, is_deleted=False
    )
    db.add(source)
    await db.flush()

    # Expired Project incorrectly referencing source asset
    expired = now - timedelta(days=1)
    proj = Project(
        owner_user_id=test_user.id, title="Misconfigured", config_json="{}",
        output_asset_id=source.id, output_expires_at=expired
    )
    db.add(proj)
    await db.commit()
    await db.refresh(proj)
    await db.refresh(source)

    fake_storage.keys.add(source.s3_key)

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)

    # Safety failure recorded
    assert result.selected_count == 1
    assert result.deleted_count == 0
    assert result.failed_count == 1
    assert result.next_retry_count == 1
    assert len(result.failed_output_keys) == 1
    assert source.s3_key in result.failed_output_keys

    # Source asset untouched in storage and DB
    assert source.s3_key not in fake_storage.delete_attempts
    assert source.s3_key in fake_storage.keys

    await db.refresh(proj)
    await db.refresh(source)

    # Project retains reference (retryable)
    assert proj.output_asset_id == source.id

    # Asset NOT soft-deleted (long-lived source protection)
    assert source.is_deleted is False

    # Safety error recorded
    assert proj.cleanup_attempts == 1
    error_lower = proj.cleanup_last_error.lower()
    assert "safety" in error_lower or "prefix" in error_lower or "outputs/" in error_lower
    assert as_utc(proj.cleanup_retry_at) > now


@pytest.mark.asyncio
async def test_cleanup_rejects_owner_mismatch_as_safety_failure(db, test_user, fake_storage, now):
    """Cross-owner output is never deleted and remains retryable even with an outputs/ key"""
    cleanup = require_cleanup_service()

    other_user = User(
        email="other-cleanup@test.com",
        hashed_password="$argon2id$v=19$m=65536,t=3,p=4$test",
    )
    db.add(other_user)
    await db.flush()

    output = Asset(
        owner_user_id=other_user.id, asset_type=AssetType.VIDEO, filename="out.mp4",
        s3_key="outputs/other-user/out.mp4", mime_type="video/mp4",
        size_bytes=500000, is_deleted=False
    )
    db.add(output)
    await db.flush()

    expired = now - timedelta(days=1)
    project = Project(
        owner_user_id=test_user.id, title="Cross-owner output", config_json="{}",
        output_asset_id=output.id, output_expires_at=expired
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    await db.refresh(output)

    fake_storage.keys.add(output.s3_key)

    result = await cleanup(db=db, storage=fake_storage, now=now, batch_size=100)

    assert result.selected_count == 1
    assert result.deleted_count == 0
    assert result.failed_count == 1
    assert result.next_retry_count == 1
    assert result.deleted_output_keys == []
    assert result.failed_output_keys == [output.s3_key]
    assert output.s3_key not in fake_storage.delete_attempts
    assert output.s3_key in fake_storage.keys

    await db.refresh(project)
    await db.refresh(output)

    assert project.output_asset_id == output.id
    assert as_utc(project.output_expires_at) == expired
    assert output.is_deleted is False
    assert project.cleanup_attempts == 1
    assert "safety" in project.cleanup_last_error.lower()
    assert as_utc(project.cleanup_retry_at) > now


@pytest.mark.asyncio
async def test_cleanup_rolls_back_and_reraises_query_failure(fake_storage, now):
    """Database query failure rolls back exactly once and preserves the original exception"""
    cleanup = require_cleanup_service()
    query_error = RuntimeError("query failed")

    class BrokenDB:
        def __init__(self):
            self.rollback_calls = 0

        async def execute(self, *args, **kwargs):
            raise query_error

        async def rollback(self):
            self.rollback_calls += 1

    broken_db = BrokenDB()

    with pytest.raises(RuntimeError) as exc_info:
        await cleanup(db=broken_db, storage=fake_storage, now=now, batch_size=100)

    assert exc_info.value is query_error
    assert broken_db.rollback_calls == 1


@pytest.mark.asyncio
async def test_cleanup_rolls_back_and_reraises_commit_failure(db, fake_storage, now):
    """Database commit failure rolls back exactly once and preserves the original exception"""
    cleanup = require_cleanup_service()
    commit_error = RuntimeError("commit failed")

    class CommitFailingDB:
        def __init__(self, session):
            self.session = session
            self.rollback_calls = 0

        async def execute(self, *args, **kwargs):
            return await self.session.execute(*args, **kwargs)

        async def commit(self):
            raise commit_error

        async def rollback(self):
            self.rollback_calls += 1
            await self.session.rollback()

    broken_db = CommitFailingDB(db)

    with pytest.raises(RuntimeError) as exc_info:
        await cleanup(db=broken_db, storage=fake_storage, now=now, batch_size=100)

    assert exc_info.value is commit_error
    assert broken_db.rollback_calls == 1


@pytest.mark.asyncio
async def test_maintenance_command_treats_object_failures_as_success(db, test_user, fake_storage, now):
    """Maintenance command: per-object failures exit 0 with summary; infrastructure errors exit nonzero"""
    try:
        import app.maintenance
    except ModuleNotFoundError as exc:
        if exc.name == 'app.maintenance':
            raise AssertionError("maintenance entrypoint must exist")
        raise

    if not hasattr(app.maintenance, 'run_cleanup_command'):
        raise AssertionError("maintenance entrypoint must exist")

    from app.maintenance import run_cleanup_command

    # Real per-object failure: one expired output, storage fails
    expired = now - timedelta(days=1)
    p, a = await create_expired_output(db, test_user.id, "outputs/u1/maint_fail.mp4", expired)
    fake_storage.keys.add(a.s3_key)
    fake_storage.fail_keys.add(a.s3_key)

    result = await run_cleanup_command(db=db, storage=fake_storage, batch_size=100, now=now)
    assert result.exit_code == 0
    assert result.summary == {"selected": 1, "deleted": 0, "failed": 1, "next_retry": 1}

    # Infrastructure error propagates with nonzero exit
    class BrokenDB:
        async def execute(self, *args, **kwargs):
            raise RuntimeError("infrastructure down")

    result = await run_cleanup_command(db=BrokenDB(), storage=fake_storage, batch_size=100, now=now)
    assert result.exit_code == 1


def test_cli_help_available_without_runtime_settings():
    """CLI help must not require database, Redis, secrets, Worker, or S3 settings"""
    import sys
    import subprocess
    import os
    from pathlib import Path

    # Locate backend directory relative to this test file
    test_file = Path(__file__).resolve()
    backend_dir = test_file.parent.parent

    # Start from current environment but remove all Kouboo runtime settings
    clean_env = os.environ.copy()
    for key in [
        'ENVIRONMENT', 'DEBUG', 'DATABASE_URL', 'REDIS_URL', 'SECRET_KEY', 'GPU_WORKER_TOKEN',
        'S3_ENDPOINT', 'S3_ACCESS_KEY', 'S3_SECRET_KEY', 'S3_BUCKET', 'S3_REGION'
    ]:
        clean_env.pop(key, None)

    # Run the real CLI entrypoint without mocks
    result = subprocess.run(
        [sys.executable, '-m', 'app.maintenance', '--help'],
        cwd=str(backend_dir),
        env=clean_env,
        capture_output=True,
        text=True
    )

    # CLI help must succeed and document the cleanup command
    assert result.returncode == 0, f"CLI help failed with exit {result.returncode}:\n{result.stderr}"
    assert 'cleanup-expired-outputs' in result.stdout, \
        f"Help text missing cleanup-expired-outputs command:\n{result.stdout}"


def test_cli_process_failure_prints_one_json_summary():
    """CLI process failures still print one machine-readable JSON summary"""
    import os
    import subprocess
    import sys
    from pathlib import Path

    backend_dir = Path(__file__).resolve().parent.parent
    clean_env = os.environ.copy()
    for key in [
        'ENVIRONMENT', 'DEBUG', 'DATABASE_URL', 'REDIS_URL', 'SECRET_KEY', 'GPU_WORKER_TOKEN',
        'S3_ENDPOINT', 'S3_ACCESS_KEY', 'S3_SECRET_KEY', 'S3_BUCKET', 'S3_REGION'
    ]:
        clean_env.pop(key, None)

    result = subprocess.run(
        [sys.executable, '-m', 'app.maintenance', 'cleanup-expired-outputs', '--batch-size', '1'],
        cwd=str(backend_dir),
        env=clean_env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert result.stdout.strip() == '{}'
