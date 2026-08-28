import json
from pathlib import Path


MEMORY = Path("docs/acceptance/memory.yaml")
ALLOWED = {"candidate", "user-verified", "locked", "superseded"}
REQUIRED = {
    "id",
    "version",
    "feature",
    "status",
    "scope",
    "user_test_date",
    "device",
    "apk_sha256",
    "ecs_release",
    "rtx_release",
    "regression_commands",
    "locked_files",
    "notes",
}


def test_acceptance_memory_has_complete_unique_records():
    data = json.loads(MEMORY.read_text(encoding="utf-8"))
    records = data["features"]

    assert len({record["id"] for record in records}) == len(records)
    for record in records:
        assert REQUIRED <= record.keys()
        assert record["status"] in ALLOWED
        assert record["version"] >= 1
        assert record["regression_commands"]


def test_only_user_confirmed_features_are_locked():
    records = {
        record["id"]: record
        for record in json.loads(MEMORY.read_text(encoding="utf-8"))["features"]
    }

    assert records["douyin-script-import"]["status"] == "locked"
    assert records["ai-script-rewrite"]["status"] == "locked"
    assert records["avatar-import"]["status"] == "locked"
    assert records["video-generation"]["status"] == "candidate"
    assert records["subtitle-visual"]["status"] == "candidate"
    assert records["fullscreen-materials"]["status"] == "candidate"
