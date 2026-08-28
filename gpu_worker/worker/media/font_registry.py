"""Validated access to Kouboo's bundled render fonts."""

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


_EXPECTED_IDS = {
    "noto_sans_sc",
    "noto_serif_sc",
    "zcool_qingke_huangyou",
    "ma_shan_zheng",
}
BUNDLED_FONT_FAMILIES = frozenset(
    {
        "Noto Sans SC",
        "Noto Serif SC",
        "ZCOOL QingKe HuangYou",
        "Ma Shan Zheng",
    }
)


@dataclass(frozen=True)
class FontAsset:
    id: str
    family: str
    path: Path
    license_path: Path
    sha256: str


def fonts_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "mobile" / "assets" / "fonts"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_font_registry(font_dir: Path | None = None) -> dict[str, FontAsset]:
    directory = (font_dir or fonts_dir()).resolve()
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"missing font manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text("utf-8"))
    entries = manifest.get("fonts")
    if manifest.get("schema_version") != 1 or not isinstance(entries, list):
        raise ValueError("invalid font manifest")
    if {entry.get("id") for entry in entries if isinstance(entry, dict)} != _EXPECTED_IDS:
        raise ValueError("font manifest IDs do not match the required bundle")

    registry: dict[str, FontAsset] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("invalid font manifest entry")
        filename = entry.get("file")
        license_filename = entry.get("license_file")
        family = entry.get("family")
        expected_hash = entry.get("sha256")
        if (
            not isinstance(filename, str)
            or Path(filename).name != filename
            or not isinstance(license_filename, str)
            or Path(license_filename).name != license_filename
            or not isinstance(family, str)
            or not isinstance(expected_hash, str)
        ):
            raise ValueError("invalid font manifest entry")
        path = directory / filename
        license_path = directory / license_filename
        if not path.is_file():
            raise ValueError(f"missing font: {filename}")
        if not license_path.is_file():
            raise ValueError(f"missing font license: {license_filename}")
        if _sha256(path) != expected_hash:
            raise ValueError(f"font hash mismatch: {filename}")
        if family in registry:
            raise ValueError(f"duplicate font family: {family}")
        registry[family] = FontAsset(
            id=entry["id"],
            family=family,
            path=path,
            license_path=license_path,
            sha256=expected_hash,
        )
    if set(registry) != BUNDLED_FONT_FAMILIES:
        raise ValueError("font manifest families do not match the required bundle")
    return registry


@lru_cache(maxsize=1)
def _default_registry() -> dict[str, FontAsset]:
    return load_font_registry(fonts_dir())


def validate_font_bundle(font_dir: Path | None = None) -> None:
    if font_dir is None:
        _default_registry()
    else:
        load_font_registry(font_dir)


def font_file_for(family: str) -> Path:
    try:
        return _default_registry()[family].path
    except KeyError as exc:
        raise ValueError(f"unknown bundled font family: {family}") from exc
