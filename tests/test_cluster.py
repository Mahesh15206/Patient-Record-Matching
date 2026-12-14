"""Unit tests for clustering, risky-component splitting, and cannot-link rules (Member 2)."""

from __future__ import annotations

import datetime as dt

import pandas as pd

from pm.matching.cluster import ClusterConfig, cluster


def test_chain_split_on_weak_bridge():
    record_ids = ["A", "B", "C", "D"]
    scored = pd.DataFrame(
        [
            {"record_id_l": "A", "record_id_r": "B", "prob": 0.95, "model_version": "v1"},
            {"record_id_l": "C", "record_id_r": "D", "prob": 0.95, "model_version": "v1"},
            {"record_id_l": "B", "record_id_r": "C", "prob": 0.68, "model_version": "v1"},
        ]
    )
    cfg = ClusterConfig(t_link=0.65, t_strong=0.80, t_low=0.35, max_size=8)
    assign, review = cluster(record_ids, scored, cfg)

    ent_map = dict(zip(assign["record_id"], assign["entity_id"]))
    assert ent_map["A"] == ent_map["B"]
    assert ent_map["C"] == ent_map["D"]
    assert ent_map["A"] != ent_map["C"]
    assert any({r.record_id_l, r.record_id_r} == {"B", "C"} for r in review.itertuples(index=False))


def test_cannot_link_twins_and_gender_conflict():
    records = pd.DataFrame(
        [
            {
                "record_id": "t1",
                "first_name": "alex",
                "first_canonical": "alex",
                "last_name": "taylor",
                "dob": dt.date(1995, 3, 10),
                "gender": "M",
            },
            {
                "record_id": "t2",
                "first_name": "alice",
                "first_canonical": "alice",
                "last_name": "taylor",
                "dob": dt.date(1995, 3, 10),
                "gender": "F",
            },
            {
                "record_id": "d1",
                "first_name": "mark",
                "first_canonical": "mark",
                "last_name": "green",
                "dob": dt.date(1980, 1, 10),
                "gender": "M",
            },
            {
                "record_id": "d2",
                "first_name": "paul",
                "first_canonical": "paul",
                "last_name": "green",
                "dob": dt.date(1984, 7, 10),
                "gender": "M",
            },
        ]
    )
    scored = pd.DataFrame(
        [
            {"record_id_l": "t1", "record_id_r": "t2", "prob": 0.92, "model_version": "v1"},
            {"record_id_l": "d1", "record_id_r": "d2", "prob": 0.91, "model_version": "v1"},
        ]
    )
    cfg = {"t_link": 0.65, "t_strong": 0.80, "t_low": 0.35, "max_cluster_size": 8}
    assign, review = cluster(["t1", "t2", "d1", "d2"], scored, cfg, records=records)

    ent_map = dict(zip(assign["record_id"], assign["entity_id"]))
    assert ent_map["t1"] != ent_map["t2"]
    assert ent_map["d1"] != ent_map["d2"]
    assert len(review) == 2


def test_singletons_and_complete_coverage():
    record_ids = ["r1", "r2", "r3"]
    scored = pd.DataFrame(
        [{"record_id_l": "r1", "record_id_r": "r2", "prob": 0.90, "model_version": "v1"}]
    )
    assign, _ = cluster(record_ids, scored, {"t_link": 0.65, "t_strong": 0.85, "t_low": 0.35})

    assert sorted(assign["record_id"].tolist()) == sorted(record_ids)
    assert len(assign) == len(record_ids)
    ent_map = dict(zip(assign["record_id"], assign["entity_id"]))
    assert ent_map["r1"] == ent_map["r2"]
    assert ent_map["r3"] != ent_map["r1"]
    assert assign.loc[assign["record_id"] == "r3", "confidence"].iloc[0] == 1.0
