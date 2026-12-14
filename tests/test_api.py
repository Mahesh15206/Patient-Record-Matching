from fastapi.testclient import TestClient

from pm.api.app import app

client = TestClient(app)


def test_version_endpoint():
    r = client.get("/version")
    assert r.status_code == 200
    assert {"commit", "model_version"} <= r.json().keys()


def test_health_endpoint_responds():
    r = client.get("/health")
    assert r.status_code in (200, 503)   # 503 when the DB is not running
    assert "status" in r.json()
