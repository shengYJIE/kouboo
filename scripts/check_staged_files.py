from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


BLOCKED_SUFFIXES = {
    ".bin",
    ".ckpt",
    ".key",
    ".m4a",
    ".mkv",
    ".mov",
    ".mp3",
    ".mp4",
    ".onnx",
    ".p12",
    ".pem",
    ".pfx",
    ".pt",
    ".pth",
    ".safetensors",
    ".wav",
}
SECRET_MARKERS = (b"-----BEGIN PRIVATE KEY-----",)


def staged_paths(repo: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "-z"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    return [Path(value) for value in result.stdout.decode("utf-8").split("\0") if value]


def is_blocked(path: Path) -> bool:
    if path.name.startswith(".env") and path.name != ".env.example":
        return True
    return path.suffix.lower() in BLOCKED_SUFFIXES


def staged_blob(repo: Path, path: Path) -> bytes:
    result = subprocess.run(
        ["git", "show", f":{path.as_posix()}"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    blocked: list[Path] = []
    for path in staged_paths(args.repo):
        if is_blocked(path):
            blocked.append(path)
            continue
        content = staged_blob(args.repo, path)
        if any(
            line.startswith(marker)
            for line in content.splitlines()
            for marker in SECRET_MARKERS
        ):
            blocked.append(path)
    if blocked:
        for path in blocked:
            print(f"blocked staged file: {path.as_posix()}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
