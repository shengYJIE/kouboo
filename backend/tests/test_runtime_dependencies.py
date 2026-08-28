"""The production image must install every backend runtime dependency."""
import re
import tomllib
from pathlib import Path


def test_backend_declares_imported_runtime_dependencies():
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    dependencies = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"][
        "dependencies"
    ]
    names = {
        re.split(r"[<>= @\[]", dependency, maxsplit=1)[0].lower()
        for dependency in dependencies
    }

    assert {
        "asyncpg",
        "beautifulsoup4",
        "boto3",
        "email-validator",
        "httpx",
        "yt-dlp",
    } <= names
