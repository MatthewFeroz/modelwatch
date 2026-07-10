from fastapi.testclient import TestClient

from modelwatch.api import create_app
from modelwatch.config import Settings


def test_health_and_dashboard(tmp_path):
    settings = Settings(tmp_path / "api.db", poll_seconds=300, auto_poll=False, request_timeout_seconds=1)
    with TestClient(create_app(settings)) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["models"] == 0
        assert client.get("/").status_code == 200
        assert len(client.get("/api/sources").json()) >= 10
