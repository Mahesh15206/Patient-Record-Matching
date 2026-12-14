"""End-to-end integration test across Member 1 (Postgres/blocking/persist) and Member 2 (matching/cluster)."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from pm import db, pipeline
from pm.blocking import candidates
from pm.evaluation.metrics import pairwise_prf
from pm.ingest import adapters, load
from pm.matching import cluster, features, score, train
from pm.normalize import normalize
from pm.persist import incremental, links


def test_end_to_end_postgres_matching_and_incremental(db_conn, tmp_path: Path, monkeypatch):
    fixture = Path(__file__).resolve().parent / "fixtures" / "mini.csv"
    raw = adapters.load_source(str(fixture))
    recs = normalize.normalize_df(raw)

    # Split into initial batch and a late incremental batch
    initial = recs.iloc[:-4].copy()
    late = recs.iloc[-4:].copy()

    load.load_records(db_conn, initial, batch_id="b_init")
    pairs = candidates.generate_candidates(db_conn, batch_id="b_init", scope="within")
    truth_init = pd.DataFrame(
        {
            "record_id": initial["record_id"].astype(str),
            "entity_id": initial["true_entity_id"].astype(str),
        }
    )

    stats = features.compute_name_stats(initial)
    feats = features.build_features(pairs, initial, stats)
    labels, groups = train.build_pair_labels_and_groups(pairs, truth_init)
    model = train.train_model(feats, labels, groups, model_type="lightgbm")
    scored = score.score_pairs(model, feats)

    assign, review = cluster.cluster(
        initial["record_id"].astype(str).tolist(),
        scored,
        {"t_link": 0.65, "t_strong": 0.85, "t_low": 0.35, "max_cluster_size": 8},
        records=initial,
        model=model,
    )
    links.persist_results(db_conn, assign, scored, review, model.model_version)

    assert sorted(assign["record_id"].tolist()) == sorted(initial["record_id"].astype(str).tolist())
    assert pairwise_prf(assign, truth_init)["f1"] >= 0.85

    # Incremental link of late batch using M2's scorer(pairs, records) contract
    scorer = score.make_scorer(model=model, name_stats=stats)
    late_out = incremental.link_incremental(db_conn, late, scorer, model.model_version, batch_id="b_late")
    assert len(late_out) == len(late)

    # Test run_predict against the same Postgres DB when test IDs reuse dev IDs (clinic:c1, lab:l1)
    model_path = tmp_path / "models" / "model.txt"
    meta_path = tmp_path / "models" / "model_meta.json"
    train.save_name_stats(stats, model_path.parent / "name_stats.json")
    model.save(model_path, meta_path)

    base_cfg = pipeline.settings()
    test_cfg = {
        **base_cfg,
        "paths": {
            **base_cfg["paths"],
            "model_path": str(model_path),
            "model_meta_path": str(meta_path),
        },
    }
    monkeypatch.setattr(pipeline, "settings", lambda: test_cfg)

    @contextmanager
    def _reuse_conn():
        yield db_conn

    monkeypatch.setattr(db, "connect", _reuse_conn)

    test_csv = tmp_path / "colliding_test.csv"
    pd.DataFrame(
        [
            {
                "record_id": "c1",
                "source": "clinic",
                "first_name": "Anjali",
                "last_name": "Rao",
                "dob_raw": "1993-05-12",
                "gender_raw": "F",
                "phone_raw": "9811122233",
            },
            {
                "record_id": "l1",
                "source": "lab",
                "first_name": "Anjali",
                "last_name": "Rao",
                "dob_raw": "1993-05-12",
                "gender_raw": "F",
                "phone_raw": "9811122233",
            },
        ]
    ).to_csv(test_csv, index=False)

    out_csv = tmp_path / "predictions.csv"
    pred_df = pipeline.run_predict(str(test_csv), str(out_csv))
    assert sorted(pred_df["record_id"].tolist()) == ["clinic:c1", "lab:l1"]
    assert pred_df["entity_id"].nunique() == 1
