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


def test_entities_and_review_queue_endpoints(monkeypatch):
    from pm.persist import links

    merged_calls: list[tuple[int, int, str]] = []
    monkeypatch.setattr(
        links,
        "merge_entities",
        lambda conn, a, b, reason: merged_calls.append((a, b, reason)) or a,
    )

    class _QueueCursor:
        def __init__(self):
            self._last_sql = ""
            self._params = ()

        def execute(self, sql: str, params=None):
            self._last_sql = sql
            self._params = params or ()

        def fetchall(self):
            if "JOIN source_record" in self._last_sql:
                if self._params == (999,):
                    return []
                return [
                    ("clinic:1", "clinic", "william smith", "1985-04-03", "M", None, None, 0.95, "model", "v1")
                ]
            if "FROM record_entity_link" in self._last_sql:
                return [("clinic:1", 101), ("lab:9", 102)]
            if "FROM review_queue" in self._last_sql:
                return [(1, "clinic:1", "lab:9", 0.52, "DOB matches; phone differs", "open", "2026-12-14")]
            return []

        def fetchone(self):
            if "UPDATE review_queue" in self._last_sql:
                if self._params[1] == 999:
                    return None
                return (1, "clinic:1", "lab:9", 0.52, "DOB matches; phone differs", self._params[0])
            return None

        @property
        def description(self):
            if "FROM record_entity_link" in self._last_sql:
                cols = [
                    "record_id",
                    "source",
                    "full_name",
                    "dob",
                    "gender",
                    "phone",
                    "address_norm",
                    "confidence",
                    "method",
                    "model_version",
                ]
            elif "FROM review_queue" in self._last_sql:
                cols = ["review_id", "record_id_l", "record_id_r", "prob", "reason", "status", "created_at"]
            else:
                cols = ["review_id", "record_id_l", "record_id_r", "prob", "reason", "status"]
            return [(c,) for c in cols]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _QueueConn:
        def cursor(self):
            return _QueueCursor()

    app.dependency_overrides[get_conn] = lambda: _QueueConn()
    try:
        r_ent = client.get("/entities/101")
        assert r_ent.status_code == 200
        assert r_ent.json()["count"] == 1

        r_missing = client.get("/entities/999")
        assert r_missing.status_code == 404

        r_rq = client.get("/review-queue?status=open&limit=10")
        assert r_rq.status_code == 200
        assert r_rq.json()["count"] == 1

        r_res = client.post("/review-queue/1/resolve", json={"decision": "accept", "reason": "verified"})
        assert r_res.status_code == 200
        assert r_res.json()["item"]["status"] == "accepted"
        assert merged_calls == [(101, 102, "verified")]

        r_res_404 = client.post("/review-queue/999/resolve", json={"decision": "reject"})
        assert r_res_404.status_code == 404
    finally:
        app.dependency_overrides.clear()
