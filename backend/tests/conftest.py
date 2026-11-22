import itertools
import json
import os
import tempfile
from pathlib import Path

# isolate tests from your real data BEFORE rent is imported (the engine is created at import).
# RENT_TEST_DATABASE_URL=postgresql://... runs the same suite against PostgreSQL.
os.environ["RENT_DATA_DIR"] = tempfile.mkdtemp(prefix="rent-test-")
os.environ["RENT_RUN_WORKER"] = "false"
os.environ["RENT_AI_ENABLED"] = "false"
os.environ["RENT_MODE"] = "hosted"
os.environ["RENT_APP_URL"] = "http://testserver"
os.environ["SECRET_KEY"] = "test-secret-" + "x" * 40
os.environ["DATABASE_URL"] = os.environ.get("RENT_TEST_DATABASE_URL", "")
for k in ("ANTHROPIC_API_KEY", "XAI_API_KEY", "GROK_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
          "OPENROUTER_API_KEY", "CEREBRAS_API_KEY", "MISTRAL_API_KEY", "PRIM_API_KEY"):
    os.environ.pop(k, None)

import pytest  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
PASSWORD = "correct horse battery"
_ids = itertools.count(1)


@pytest.fixture
def fixture_text():
    return lambda name: (FIXTURES / name).read_text(encoding="utf-8", errors="replace")


@pytest.fixture
def fixture_json():
    return lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def app():
    from fastapi.testclient import TestClient

    from rent.db import Base, engine
    from rent.main import app

    if engine.dialect.name == "postgresql":  # fresh schema for every run
        Base.metadata.drop_all(engine)
    with TestClient(app):  # runs the lifespan once: tables + app-level seed
        yield app


def new_client(app, email: str | None = None, register: bool = True):
    """A browser: keeps its own cookies and always sends the dashboard's CSRF header."""
    from fastapi.testclient import TestClient

    from rent import auth

    auth.limiter._hits.clear()
    c = TestClient(app, headers={"X-Requested-With": "rent"})
    if register:
        email = email or f"user{next(_ids)}@example.com"
        r = c.post("/api/auth/register", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c.me = r.json()
    return c


@pytest.fixture(scope="session")
def client(app):
    """The first account: admin, adopts the data of the single-user version."""
    return new_client(app, "alice@example.com")


@pytest.fixture
def make_client(app, client):
    return lambda **kw: new_client(app, **kw)


@pytest.fixture(autouse=True)
def no_external_notifications(monkeypatch):
    """The worker never calls a real notification service (ntfy, webhook, e-mail) from a test:
    those sends fail at once, like an unreachable service, instead of waiting on the network."""
    from rent import worker

    real = worker.send

    async def send(db, channel, message):
        if channel.kind != "inapp":
            raise RuntimeError("external notifications are disabled in tests")
        await real(db, channel, message)

    monkeypatch.setattr(worker, "send", send)
