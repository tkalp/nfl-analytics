
from __future__ import annotations

import pytest

from src.pipeline.storage import init_db

@pytest.fixture()
def db_path(tmp_path) -> str:
    p = tmp_path / "test.db"
    print(f"Creating test database at {p}")
    init_db(str(p))
    return str(p)

