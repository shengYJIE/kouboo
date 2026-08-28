from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKER = PROJECT_ROOT / "scripts" / "check_staged_files.py"


class CheckStagedFilesTests(unittest.TestCase):
    def test_allows_safe_staged_source_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            subprocess.run(
                ["git", "init", "-q"], cwd=repo, check=True
            )
            (repo / "app.py").write_text("print('safe')\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)

            result = subprocess.run(
                [sys.executable, str(CHECKER), "--repo", str(repo)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_staged_model_weight(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / "model.onnx").write_bytes(b"not-a-real-model")
            subprocess.run(["git", "add", "model.onnx"], cwd=repo, check=True)

            result = subprocess.run(
                [sys.executable, str(CHECKER), "--repo", str(repo)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("model.onnx", result.stderr)

    def test_rejects_staged_secret_or_media_file(self) -> None:
        for filename in (".env", "sample.mp4", "signing.p12", "model.safetensors"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temp_dir:
                repo = Path(temp_dir)
                subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
                (repo / filename).write_bytes(b"private")
                subprocess.run(["git", "add", filename], cwd=repo, check=True)

                result = subprocess.run(
                    [sys.executable, str(CHECKER), "--repo", str(repo)],
                    text=True,
                    capture_output=True,
                    check=False,
                )

                self.assertEqual(result.returncode, 1)
                self.assertIn(filename, result.stderr)

    def test_rejects_private_key_content_in_safe_filename(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / "settings.txt").write_text(
                "-----BEGIN PRIVATE KEY-----\nsecret\n", encoding="utf-8"
            )
            subprocess.run(["git", "add", "settings.txt"], cwd=repo, check=True)

            result = subprocess.run(
                [sys.executable, str(CHECKER), "--repo", str(repo)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("settings.txt", result.stderr)

    def test_allows_source_code_that_mentions_private_key_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / "scanner.py").write_text(
                'MARKER = b"-----BEGIN PRIVATE KEY-----"\n', encoding="utf-8"
            )
            subprocess.run(["git", "add", "scanner.py"], cwd=repo, check=True)

            result = subprocess.run(
                [sys.executable, str(CHECKER), "--repo", str(repo)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
