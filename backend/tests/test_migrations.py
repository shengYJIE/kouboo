"""Alembic migration integration tests."""
import importlib.util
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest


def test_generation_queue_migration_follows_current_head():
    migration = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "n1o2p3q4r567_add_generation_queue_contract.py"
    )
    spec = importlib.util.spec_from_file_location("generation_queue_migration", migration)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.down_revision == "m0n1o2p3q456"
    assert module.revision == "n1o2p3q4r567"


def test_project_migration_roundtrip_preserves_source_assets(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    config = repo_root / "backend" / "alembic.ini"
    database = tmp_path / "migration.db"
    env = os.environ | {
        "ALEMBIC_DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}"
    }

    def alembic(*args: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(config), *args],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    alembic("upgrade", "e8f3g4h9c567")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO users (email, hashed_password) VALUES (?, ?)",
            ("migration@example.com", "hash"),
        )
        connection.execute(
            """INSERT INTO assets
               (owner_user_id, asset_type, filename, s3_key, mime_type,
                size_bytes, created_at, updated_at)
               VALUES (1, 'audio', 'source.wav', 'source/source.wav',
                       'audio/wav', 12, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
        )

    project_tables = {"projects", "sentences", "sentence_versions"}
    alembic("upgrade", "head")
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        for table in ("assets", "tasks", "scripts"):
            columns = {
                row[1]: row for row in connection.execute(f"PRAGMA table_info({table})")
            }
            assert columns["created_at"][4] is not None
            assert columns["updated_at"][4] is not None
    assert project_tables <= tables

    alembic("downgrade", "e8f3g4h9c567")
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        source_assets = connection.execute(
            "SELECT count(*) FROM assets WHERE s3_key = 'source/source.wav'"
        ).fetchone()[0]
    assert not project_tables & tables
    assert source_assets == 1

    alembic("upgrade", "head")
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert project_tables <= tables

    alembic("downgrade", "base")
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert not tables - {"alembic_version"}

    alembic("upgrade", "head")
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
    assert project_tables <= tables


def test_asset_preparation_migration_roundtrip(tmp_path):
    """Test asset preparation fields: upgrade, downgrade, re-upgrade."""
    repo_root = Path(__file__).resolve().parents[2]
    config = repo_root / "backend" / "alembic.ini"
    database = tmp_path / "asset_prep.db"
    env = os.environ | {
        "ALEMBIC_DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}"
    }

    def alembic(*args: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(config), *args],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    # Upgrade to j7k8l9m0n123 (before asset preparation)
    alembic("upgrade", "j7k8l9m0n123")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO users (email, hashed_password) VALUES (?, ?)",
            ("prep@example.com", "hash"),
        )
        connection.execute(
            """INSERT INTO assets
               (owner_user_id, asset_type, asset_role, filename, s3_key,
                mime_type, size_bytes, created_at, updated_at)
               VALUES (1, 'VIDEO', 'avatar', 'avatar.mp4', 'users/1/video/avatar.mp4',
                       'video/mp4', 1024, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
        )
        connection.execute(
            """INSERT INTO assets
               (owner_user_id, asset_type, asset_role, filename, s3_key,
                mime_type, size_bytes, created_at, updated_at)
               VALUES (1, 'AUDIO', 'voice', 'voice.m4a', 'users/1/audio/voice.m4a',
                       'audio/mp4', 512, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
        )
        connection.commit()

    # Upgrade to k8l9m0n1o234 (asset preparation)
    alembic("upgrade", "k8l9m0n1o234")
    with sqlite3.connect(database) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(assets)")
        }
        assert "status" in columns
        assert "preview_object_key" in columns
        assert "validation_result" in columns
        assert "voice_reference_text" in columns

        # Legacy assets should default to 'ready'
        assets = connection.execute(
            "SELECT id, asset_type, status FROM assets ORDER BY id"
        ).fetchall()
        assert len(assets) == 2
        assert [row[1] for row in assets] == ["video", "audio"]
        assert all(row[2] == "ready" for row in assets)

    # The current ORM is only expected to match the current schema head.
    alembic("upgrade", "head")
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.models.asset import Asset, AssetPreparationStatus

    sync_engine = create_engine(f"sqlite:///{database.as_posix()}")
    with Session(sync_engine) as session:
        migrated_assets = session.scalars(select(Asset).order_by(Asset.id)).all()
    sync_engine.dispose()
    assert [asset.status for asset in migrated_assets] == [
        AssetPreparationStatus.READY,
        AssetPreparationStatus.READY,
    ]
    alembic("downgrade", "k8l9m0n1o234")

    # Downgrade to j7k8l9m0n123
    alembic("downgrade", "j7k8l9m0n123")
    with sqlite3.connect(database) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(assets)")
        }
        assert "status" not in columns
        assert "preview_object_key" not in columns
        assert "validation_result" not in columns
        assert "voice_reference_text" not in columns
        assert [row[0] for row in connection.execute(
            "SELECT asset_type FROM assets ORDER BY id"
        )] == ["VIDEO", "AUDIO"]

    # Re-upgrade to k8l9m0n1o234
    alembic("upgrade", "k8l9m0n1o234")
    with sqlite3.connect(database) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(assets)")
        }
        assert "status" in columns
        assert "preview_object_key" in columns
        assert "validation_result" in columns
        assert "voice_reference_text" in columns
        assert [row[0] for row in connection.execute(
            "SELECT asset_type FROM assets ORDER BY id"
        )] == ["video", "audio"]


def test_asset_library_sequence_migration_roundtrip_keeps_legacy_values_null(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    config = repo_root / "backend" / "alembic.ini"
    database = tmp_path / "asset_library_sequence.db"
    env = os.environ | {
        "ALEMBIC_DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}"
    }

    def alembic(*args: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(config), *args],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    alembic("upgrade", "l9m0n1o2p345")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO users (email, hashed_password) VALUES (?, ?)",
            ("legacy-library@example.com", "hash"),
        )
        connection.execute(
            """INSERT INTO assets
               (owner_user_id, asset_type, asset_role, filename, s3_key,
                mime_type, size_bytes, created_at, updated_at)
               VALUES (1, 'image', 'material', 'legacy.jpg',
                       'users/1/image/legacy.jpg', 'image/jpeg', 10,
                       CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
        )
        connection.commit()

    alembic("upgrade", "head")
    with sqlite3.connect(database) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(assets)")
        }
        indexes = {
            row[1] for row in connection.execute("PRAGMA index_list(assets)")
        }
        value = connection.execute(
            "SELECT library_sequence FROM assets WHERE filename = 'legacy.jpg'"
        ).fetchone()[0]
    assert "library_sequence" in columns
    assert "uq_assets_owner_role_library_sequence" in indexes
    assert value is None

    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE assets SET library_sequence = 1 WHERE filename = 'legacy.jpg'"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO assets
                   (owner_user_id, asset_type, asset_role, library_sequence,
                    filename, s3_key, mime_type, size_bytes, created_at, updated_at)
                   VALUES (1, 'image', 'material', 1, 'duplicate.jpg',
                           'users/1/image/duplicate.jpg', 'image/jpeg', 10,
                           CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""
            )

    alembic("downgrade", "l9m0n1o2p345")
    with sqlite3.connect(database) as connection:
        columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(assets)")
        }
    assert "library_sequence" not in columns
