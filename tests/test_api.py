"""Smoke and endpoint tests for FastAPI service (Member 2)."""

from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from pm import db
from pm.api.app import app, get_conn
from pm.blocking import candidates
from pm.normalize import normalize
from pm.persist import links

client = TestClient(app)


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
                    "gender_raw": "M",
                    "phone_raw": "5551234567",
                }
            ]
        ),
        source="clinic",
    )

    monkeypatch.setattr(
        candidates,
        "candidates_for_record",
        lambda conn, rec, limit=200: pd.DataFrame(
            [{"record_id": "clinic:1", "matched_keys": "bk_lastmeta_by,bk_phone"}]
        ),
    )
    monkeypatch.setattr(db, "fetch_records", lambda conn, record_ids: stored)
    monkeypatch.setattr(links, "entity_of", lambda conn, record_ids: {"clinic:1": 101})

    app.dependency_overrides[get_conn] = lambda: object()
    try:
        r_match = client.post(
            "/match",
            json={
                "source": "lab",
                "first_name": "Bill",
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
    monkeypatch.setattr(
        links,
        "entity_records",
        lambda conn, eid: (
            pd.DataFrame(
                [
                    {
                        "record_id": "clinic:1",
                        "source": "clinic",
                        "full_name": "william smith",
                        "dob": "1985-04-03",
                        "gender": "M",
                        "phone": "5551234567",
                        "postcode": "10001",
                        "confidence": 0.95,
                        "method": "model",
                        "model_version": "v1",
                    }
                ]
            )
            if eid == 101
            else pd.DataFrame()
        ),
    )
    monkeypatch.setattr(
        links,
        "list_review",
        lambda conn, status="open", limit=50: pd.DataFrame(
            [
                {
                    "review_id": 1,
                    "record_id_l": "clinic:1",
                    "record_id_r": "lab:9",
                    "prob": 0.52,
                    "reason": "DOB matches; phone differs",
                    "status": status,
                    "created_at": "2026-12-14",
                }
            ]
        ),
    )

    def _fake_resolve(conn, review_id: int, accept: bool, reason: str = "manual review") -> str:
        if review_id == 999:
            raise ValueError("review item 999 not found")
        if review_id == 888:
            raise ValueError("review item 888 is already rejected")
        return "accepted" if accept else "rejected"

    monkeypatch.setattr(links, "resolve_review", _fake_resolve)

    app.dependency_overrides[get_conn] = lambda: object()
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
        assert r_res.json()["status"] == "accepted"

        r_res_404 = client.post("/review-queue/999/resolve", json={"decision": "reject"})
        assert r_res_404.status_code == 404

        r_res_409 = client.post("/review-queue/888/resolve", json={"decision": "accept"})
        assert r_res_409.status_code == 409
    finally:
        app.dependency_overrides.clear()
