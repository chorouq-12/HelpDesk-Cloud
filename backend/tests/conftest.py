import os
import sys
from pathlib import Path

# Variables d'environnement de test, posées AVANT l'import de l'application.
os.environ.update(
    DATABASE_URL="sqlite:////tmp/helpdesk_test.db",
    JWT_SECRET_KEY="test-secret-not-for-production",
    S3_BUCKET="test-bucket",
    S3_ENDPOINT="http://localhost:9000",
    S3_ACCESS_KEY="test",
    S3_SECRET_KEY="test",
    RABBITMQ_HOST="localhost",
    RABBITMQ_USER="test",
    RABBITMQ_PASSWORD="test",
    ADMIN_EMAILS="admin@example.com",
    MAX_FILE_SIZE="1024",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.database import Base, engine  # noqa: E402


class FakeBody:
    def __init__(self, data: bytes):
        self._data = data

    def iter_chunks(self, size=65536):
        yield self._data


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def stored(monkeypatch):
    """Faux stockage objet + faux broker : aucun service externe requis."""
    objects: dict[str, bytes] = {}
    published: list[dict] = []
    monkeypatch.setattr(main, "upload_file", lambda f, key: objects.__setitem__(key, f.read()))
    monkeypatch.setattr(main, "download_file", lambda key: FakeBody(objects[key]))
    monkeypatch.setattr(main, "delete_file", lambda key: objects.pop(key, None))
    monkeypatch.setattr(main, "publish_attachment_task", published.append)
    return {"objects": objects, "published": published}


@pytest.fixture()
def client(stored):
    with TestClient(main.app) as c:
        yield c


def make_user(client, email="user@example.com", password="password123", name="Test"):
    client.post("/register", json={"name": name, "email": email, "password": password})
    token = client.post("/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def alice(client):
    return make_user(client, "alice@example.com")


@pytest.fixture()
def bob(client):
    return make_user(client, "bob@example.com")


@pytest.fixture()
def admin(client):
    return make_user(client, "admin@example.com")
