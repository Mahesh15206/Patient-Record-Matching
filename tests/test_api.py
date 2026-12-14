"""Smoke and endpoint tests for FastAPI service (Member 2)."""

from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from pm import db
from pm.api.app import app, get_conn
from pm.blocking import candidates
from pm.normalize import normalize

client = TestClient(app)


class _DummyCursor:
    def __init__(self, rows: list[tuple] | None = None, cols: list[str] | None = None):
        self._rows = rows or []
        self.description = [(c,) for c in (cols or [])]

    def execute(self, _sql: str, _params=None):
        return None

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _DummyConn:
    def cursor(self):
        return _DummyCursor(rows=[("clinic:1", 101)], cols=["record_id", "entity_id"])


def test_version_endpoint():
    r = client.get("/version")
    assert r.status_code == 200
    assert {"commit", "model_version"} <= r.json().keys()


def test_health_endpoint_responds():
    r = client.get("/health")
    assert r.status_code in (200, 503)  # 503 when the DB is not running
    assert "status" in r.json()


def test_match_and_validation_with_mock_db(monkeypatch):
    stored = normalize.normalize_df(
        pd.DataFrame(
            [
                {
                    "record_id": "clinic:1",
                    "source": "clinic",
                    "first_name": "William",
                    "middle_name": None,
                    "last_name": "Smith",
                    "dob_raw": "1985-04-03",
                }
            ]
        ),
        source="clinic",
    )

    monkeypatch.setattr(
        candidates,
        "candidates_for_record",
        lambda conn, rec, limit=200: pd.DataFrame(
            [{"record_id_l": rec["record_id"], "record_id_r": "clinic:1", "matched_keys": "bk_lastmeta_by"}]
        ),
    )
    monkeypatch.setattr(db, "fetch_records", lambda conn, record_ids: stored)

    app.dependency_overrides[get_conn] = lambda: _DummyConn()
    try:
        r_match = client.post(
            "/match",
            json={
                "source": "lab",
                "first_name": "William",
                "last_name": "Smith",
                "dob": "1985-04-03",
                "gender": "M",
                "phone": "5551234567",
            },
        )
        assert r_match.status_code == 200
        body = r_match.json()
        assert len(body["matches"]) == 1
        assert body["matches"][0]["record_id"] == "clinic:1"
        assert body["matches"][0]["entity_id"] == 101

        r_bad = client.post(
            "/match",
            json={"first_name": "Bill", "last_name": "Smith", "dob": "not-a-valid-date"},
        )
        assert r_bad.status_code == 422
    finally:
        app.dependency_overrides.clear()
