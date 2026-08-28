import hashlib
import json
import shutil
from pathlib import Path

import pytest

from worker.media.font_registry import load_font_registry


FONT_DIR = Path(__file__).parents[3] / "mobile" / "assets" / "fonts"


def test_font_manifest_matches_vendored_files():
    manifest = json.loads((FONT_DIR / "manifest.json").read_text("utf-8"))
    assert {item["id"] for item in manifest["fonts"]} == {
        "noto_sans_sc",
        "noto_serif_sc",
        "zcool_qingke_huangyou",
        "ma_shan_zheng",
    }
    assert len({item["family"] for item in manifest["fonts"]}) == 4
    for item in manifest["fonts"]:
        path = FONT_DIR / item["file"]
        assert path.is_file() and path.stat().st_size > 100_000
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
        license_path = FONT_DIR / item["license_file"]
        assert license_path.is_file()
        assert all(line == line.rstrip() for line in license_path.read_text("utf-8").splitlines())
        assert item["license"] == "OFL-1.1"


def test_font_registry_returns_exact_families_and_files():
    registry = load_font_registry()

    assert set(registry) == {
        "Noto Sans SC",
        "Noto Serif SC",
        "ZCOOL QingKe HuangYou",
        "Ma Shan Zheng",
    }
    assert all(asset.path.parent == FONT_DIR for asset in registry.values())
    assert all(asset.path.is_file() for asset in registry.values())


def test_font_registry_rejects_missing_file(tmp_path):
    font_dir = tmp_path / "fonts"
    shutil.copytree(FONT_DIR, font_dir)
    (font_dir / "MaShanZheng-Regular.ttf").unlink()

    with pytest.raises(ValueError, match="missing font"):
        load_font_registry(font_dir)


def test_font_registry_rejects_modified_file(tmp_path):
    font_dir = tmp_path / "fonts"
    shutil.copytree(FONT_DIR, font_dir)
    path = font_dir / "MaShanZheng-Regular.ttf"
    with path.open("ab") as stream:
        stream.write(b"drift")

    with pytest.raises(ValueError, match="hash mismatch"):
        load_font_registry(font_dir)
