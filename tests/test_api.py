"""Smoke and endpoint tests for FastAPI service (Member 2)."""

from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from pm import db
from pm.api.app import app, get_conn
from pm.blocking import candidates
from pm.ingest import load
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


def test_endpoints_strip_namespace_with_mock_db(monkeypatch):
    stored = load.namespace_ids(
        normalize.normalize_df(
            pd.DataFrame(
                [
                    {
                        "record_id": "clinic:C0000010",
                        "source": "clinic",
                        "first_name": "Kavya",
                        "middle_name": None,
                        "last_name": "Nair",
                        "dob_raw": "2001-07-09",
                        "gender_raw": "F",
                        "phone_raw": "5559876543",
                    }
                ]
            ),
            source="clinic",
        ),
        "test-db53d1478fa7",
    )
    ns_id = "test-db53d1478fa7@clinic:C0000010"

    monkeypatch.setattr(
        candidates,
        "candidates_for_record",
        lambda conn, rec, limit=200: pd.DataFrame(
            [{"record_id": ns_id, "matched_keys": "bk_lastmeta_by,bk_phone"}]
        ),
    )
    monkeypatch.setattr(db, "fetch_records", lambda conn, record_ids: stored)
    monkeypatch.setattr(links, "entity_of", lambda conn, record_ids: {ns_id: 202})
    monkeypatch.setattr(
        links,
        "entity_records",
        lambda conn, eid: pd.DataFrame(
            [
                {
                    "record_id": ns_id,
                    "source": "clinic",
                    "full_name": "kavya nair",
                    "dob": "2001-07-09",
                    "gender": "F",
                    "phone": "5559876543",
                    "postcode": None,
                    "confidence": 0.99,
                    "method": "model",
                    "model_version": "v1",
                }
            ]
        ),
    )
    monkeypatch.setattr(
        links,
        "list_review",
        lambda conn, status="open", limit=50: pd.DataFrame(
            [
                {
                    "review_id": 7,
                    "record_id_l": ns_id,
                    "record_id_r": "test-db53d1478fa7@lab:L0000011",
                    "prob": 0.55,
                    "reason": "DOB matches",
                    "status": status,
                    "created_at": "2026-12-15",
                }
            ]
        ),
    )

    app.dependency_overrides[get_conn] = lambda: object()
    try:
        r_match = client.post(
            "/match",
            json={
                "source": "api",
                "first_name": "Kavya",
                "last_name": "Nair",
                "dob": "2001-07-09",
                "gender": "F",
                "phone": "5559876543",
            },
        )
        assert r_match.status_code == 200
        m_body = r_match.json()
        assert m_body["matches"][0]["record_id"] == "clinic:C0000010"
        assert m_body["matches"][0]["entity_id"] == 202

        r_ent = client.get("/entities/202")
        assert r_ent.status_code == 200
        assert r_ent.json()["records"][0]["record_id"] == "clinic:C0000010"

        r_rq = client.get("/review-queue")
        assert r_rq.status_code == 200
        item = r_rq.json()["items"][0]
        assert item["record_id_l"] == "clinic:C0000010"
        assert item["record_id_r"] == "lab:L0000011"
    finally:
        app.dependency_overrides.clear()


def test_match_loads_namespaced_record_and_strips_namespace(db_conn):
    namespaced = load.namespace_ids(
        normalize.normalize_df(
            pd.DataFrame(
                [
                    {
                        "record_id": "clinic:C0000010",
                        "source": "clinic",
                        "first_name": "Kavya",
                        "middle_name": None,
                        "last_name": "Nair",
                        "dob_raw": "2001-07-09",
                        "gender_raw": "F",
                        "phone_raw": "5559876543",
                    }
                ]
            ),
            source="clinic",
        ),
        "test-db53d1478fa7",
    )
    assert load.load_records(db_conn, namespaced, "test-db53d1478fa7") == 1

    app.dependency_overrides[get_conn] = lambda: db_conn
    try:
        r_match = client.post(
            "/match",
            json={
                "source": "api",
                "first_name": "Kavya",
                "last_name": "Nair",
                "dob": "2001-07-09",
                "gender": "F",
                "phone": "5559876543",
            },
        )
        assert r_match.status_code == 200
        matches = r_match.json()["matches"]
        assert len(matches) == 1
        assert matches[0]["record_id"] == "clinic:C0000010"
    finally:
        app.dependency_overrides.clear()
