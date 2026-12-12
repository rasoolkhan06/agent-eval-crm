import os
import tempfile

# Must be set before the app (and its engine) is imported.
_tmp = tempfile.mkdtemp(prefix="agent-eval-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SANDBOX_FROZEN_TIME"] = "2026-11-20T09:00:00"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import session_scope  # noqa: E402
from app.main import create_app  # noqa: E402
from app.snapshot import load_snapshot, restore_world  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(create_app()) as c:  # runs lifespan: create tables, seed, baseline
        yield c


@pytest.fixture(autouse=True)
def _reset_after(client):
    yield
    with session_scope() as db:
        restore_world(db, load_snapshot(db, "baseline"))
