"""Offline smoke test of Member 2 training, prediction, evaluation, and scorer contract."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from pm import db, pipeline
from pm.blocking import candidates
from pm.contracts import SCORED_COLUMNS
from pm.evaluation.metrics import pairwise_prf
from pm.ingest import adapters, load
from pm.matching import score
from pm.normalize import normalize
from pm.persist import links


def test_train_predict_evaluate_and_incremental_scorer(tmp_path: Path, monkeypatch):
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "mini.csv"
    base_cfg = pipeline.settings()
    test_cfg = {
        **base_cfg,
        "paths": {
            "raw_dir": str(fixture_path),
            "interim_dir": str(tmp_path / "interim"),
            "model_path": str(tmp_path / "models" / "model.txt"),
            "model_meta_path": str(tmp_path / "models" / "model_meta.json"),
            "predictions_path": str(tmp_path / "predictions" / "predictions.csv"),
            "reports_dir": str(tmp_path / "reports"),
        },
    }
    monkeypatch.setattr(pipeline, "settings", lambda: test_cfg)
    monkeypatch.setattr(score, "settings", lambda: test_cfg)

    state: dict[str, object] = {}

    @contextmanager
    def _dummy_connect():
        yield state

    monkeypatch.setattr(db, "connect", _dummy_connect)
    monkeypatch.setattr(
        load,
        "load_records",
        lambda conn, recs, batch_id: state.setdefault("recs", recs).__len__(),
    )
    monkeypatch.setattr(
        candidates,
        "generate_candidates",
        lambda conn, batch_id=None, scope="within": candidates.generate_candidates_inmemory(conn["recs"]),
    )
    monkeypatch.setattr(
        links,
        "persist_results",
        lambda conn, assign, scored, review, model_version: state.update(
            {"assign": assign, "review": review}
        )
        or {},
    )

    train_report = pipeline.run_train(str(fixture_path), model_type="lightgbm")
    assert "model_comparison" in train_report
    assert (tmp_path / "models" / "model.txt").exists()
    assert (tmp_path / "models" / "model_meta.json").exists()

    out_csv = tmp_path / "predictions" / "predictions.csv"
    assign = pipeline.run_predict(str(fixture_path), str(out_csv))
    assert out_csv.exists()
    assert list(assign.columns) == ["record_id", "entity_id", "confidence"]

    raw = adapters.load_source(str(fixture_path))
    recs = normalize.normalize_df(raw)
    truth = pd.DataFrame(
        {
            "record_id": recs["record_id"].astype(str),
            "entity_id": recs["true_entity_id"].astype(str),
        }
    )
    prf = pairwise_prf(assign, truth)
    assert prf["f1"] >= 0.85

    eval_report = pipeline.run_evaluate(
        str(fixture_path),
        output_report=str(tmp_path / "reports" / "eval.json"),
    )
    assert "error_analysis" in eval_report
    assert eval_report["pairwise"]["f1"] >= 0.85

    # Verify incremental scorer contract: scorer(pairs, records) -> ScoredPairs (+ reason)
    scorer = score.make_scorer()
    pairs = candidates.generate_candidates_inmemory(recs)
    scored_inc = scorer(pairs, recs)
    assert list(scored_inc.columns[: len(SCORED_COLUMNS)]) == SCORED_COLUMNS
    assert "reason" in scored_inc.columns
    assert len(scored_inc) == len(pairs)


def test_run_predict_namespaces_colliding_test_ids_and_uses_tuned_thresholds(tmp_path: Path, monkeypatch):
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "mini.csv"
    base_cfg = pipeline.settings()
    test_cfg = {
        **base_cfg,
        "paths": {
            "raw_dir": str(fixture_path),
            "interim_dir": str(tmp_path / "interim"),
            "model_path": str(tmp_path / "models" / "model.txt"),
            "model_meta_path": str(tmp_path / "models" / "model_meta.json"),
            "predictions_path": str(tmp_path / "predictions" / "predictions.csv"),
            "reports_dir": str(tmp_path / "reports"),
        },
    }
    monkeypatch.setattr(pipeline, "settings", lambda: test_cfg)
    monkeypatch.setattr(score, "settings", lambda: test_cfg)

    stored_ids: set[str] = set()

    @contextmanager
    def _dummy_connect():
        yield stored_ids

    recs_by_batch: dict[str, pd.DataFrame] = {}

    def _mock_load(conn, recs_df, batch_id):
        incoming = set(recs_df["record_id"].astype(str))
        if conn & incoming:
            raise load.RecordIdCollision("collision detected")
        conn.update(incoming)
        recs_by_batch[batch_id] = recs_df.copy()
        return len(recs_df)

    monkeypatch.setattr(db, "connect", _dummy_connect)
    monkeypatch.setattr(load, "load_records", _mock_load)
    monkeypatch.setattr(
        candidates,
        "generate_candidates",
        lambda conn, batch_id=None, scope="within": candidates.generate_candidates_inmemory(
            recs_by_batch[batch_id]
        ),
    )
    monkeypatch.setattr(links, "persist_results", lambda *args, **kwargs: {})

    pipeline.run_train(str(fixture_path), model_type="lightgbm")

    # Simulate dev data already loaded with clinic:c1 and lab:l1
    dev_raw = adapters.load_source(str(fixture_path))
    dev_recs = normalize.normalize_df(dev_raw)
    load.load_records(stored_ids, dev_recs, batch_id="dev-batch")

    # Unseen test file reuses clinic:c1 and lab:l1 for a completely different person
    test_csv = tmp_path / "test_reused_ids.csv"
    pd.DataFrame(
        [
            {
                "record_id": "c1",
                "source": "clinic",
                "first_name": "Priya",
                "last_name": "Nair",
                "dob_raw": "1991-08-19",
                "gender_raw": "F",
                "phone_raw": "9876501234",
            },
            {
                "record_id": "l1",
                "source": "lab",
                "first_name": "Priya",
                "last_name": "Nair",
                "dob_raw": "1991-08-19",
                "gender_raw": "F",
                "phone_raw": "9876501234",
            },
            {
                "record_id": "p99",
                "source": "pharmacy",
                "first_name": "Suresh",
                "last_name": "Patel",
                "dob_raw": "1978-03-11",
                "gender_raw": "M",
                "phone_raw": "9123456789",
            },
        ]
    ).to_csv(test_csv, index=False)

    out_csv = tmp_path / "predictions" / "test_preds.csv"
    assign = pipeline.run_predict(str(test_csv), str(out_csv))
    written = pd.read_csv(out_csv)

    expected_ids = {"clinic:c1", "lab:l1", "pharmacy:p99"}
    assert set(assign["record_id"]) == expected_ids
    assert set(written["record_id"]) == expected_ids
    ent_map = dict(zip(written["record_id"], written["entity_id"]))
    assert ent_map["clinic:c1"] == ent_map["lab:l1"] != ent_map["pharmacy:p99"]

    # Check _matching_cfg picks up tuned thresholds over settings.yaml
    model, _ = pipeline._load_or_default_model(test_cfg)
    assert pipeline._matching_cfg(test_cfg, model) == {
        **test_cfg["matching"],
        **model.metadata["thresholds"],
    }

    # Verify evaluate-test compares predictions CSV against rules baseline
    truth_csv = tmp_path / "test_truth.csv"
    pd.DataFrame(
        [
            {"record_id": "clinic:c1", "true_entity_id": "E1"},
            {"record_id": "lab:l1", "true_entity_id": "E1"},
            {"record_id": "pharmacy:p99", "true_entity_id": "E2"},
        ]
    ).to_csv(truth_csv, index=False)
    res = pipeline.run_evaluate_test(
        predictions_path=str(out_csv),
        truth_path=str(truth_csv),
        test_input_path=str(test_csv),
    )
    assert res["model"]["f1"] == 1.0
    assert (tmp_path / "reports" / "test_metrics.json").exists()
