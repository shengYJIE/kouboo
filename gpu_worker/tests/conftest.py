import shutil
import uuid
from pathlib import Path

import pytest


@pytest.fixture
def tmp_path():
    root = Path(__file__).parent / ".tmp"
    path = root / uuid.uuid4().hex
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path)
        try:
            root.rmdir()
        except OSError:
            pass
