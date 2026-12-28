import os
import shutil
from pathlib import Path


TEST_DATA_DIR = Path(__file__).resolve().parents[3] / ".test-data"


def pytest_sessionstart() -> None:
    """Give the suite a deterministic local database on every invocation."""
    os.environ["YANTU_DATA_DIR"] = str(TEST_DATA_DIR)
    os.environ.setdefault("YANTU_API_TOKEN", "test-token")
    shutil.rmtree(TEST_DATA_DIR, ignore_errors=True)
