"""Test fixtures: an isolated SQLite database and the app without the background simulation loop.

The simulation is advanced deterministically by calling `engine.tick()` directly.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_TMP = Path(tempfile.mkdtemp(prefix="fg360-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["SIMULATION_ENABLED"] = "false"
os.environ["NOTIFICATION_WORKER_ENABLED"] = "false"   # deliveries are processed explicitly in tests
os.environ["NOTIFICATIONS_DEMO_MODE"] = "true"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["SMS_PROVIDER"] = ""
os.environ["PUBLIC_READ"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.simulation.engine import engine  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs lifespan: migrations, seed, model load, engine load
        yield c


def _token(client, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client):
    return _token(client, "admin", "FireGuard!2026")


@pytest.fixture(scope="session")
def operator(client):
    return _token(client, "operator", "Operator!2026")


@pytest.fixture(scope="session")
def viewer(client):
    return _token(client, "viewer", "Viewer!2026")


@pytest.fixture()
def fresh_sim(client):
    """Reset the simulation (history is kept) before and after a test."""
    engine.reset(user="test", publish=False)
    yield engine
    engine.reset(user="test", publish=False)


def room_id(name: str) -> int:
    return next(r.id for r in engine.rooms.values() if r.name == name)
