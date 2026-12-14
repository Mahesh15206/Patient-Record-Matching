"""Offline smoke test of Member 2 training, prediction, and evaluation pipeline."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from pm import config, db, pipeline
from pm.blocking import candidates
from pm.evaluation.metrics import pairwise_prf
from pm.ingest import adapters, load
from pm.persist import links


def test_train_predict_evaluate_on_mini_fixture(tmp_path: Path, monkeypatch):
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "mini.csv"
    base_cfg = config.settings()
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
    monkeypatch.setattr(
        adapters,
        "load_source",
        lambda path, source="auto": pd.read_csv(path, dtype=str).assign(
            record_id=lambda df: df["source"] + ":" + df["record_id"]
        ),
    )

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
        lambda conn, batch_id=None: candidates.generate_candidates_inmemory(conn["recs"]),
    )
    monkeypatch.setattr(
        links,
        "persist_results",
        lambda conn, assign, scored, review, model_version: state.update(
            {"assign": assign, "review": review}
        ),
    )

    train_report = pipeline.run_train(str(fixture_path), model_type="lightgbm")
    assert "model_comparison" in train_report
    assert (tmp_path / "models" / "model.txt").exists()
    assert (tmp_path / "models" / "model_meta.json").exists()

    out_csv = tmp_path / "predictions" / "predictions.csv"
    assign = pipeline.run_predict(str(fixture_path), str(out_csv))
    assert out_csv.exists()
    assert list(assign.columns) == ["record_id", "entity_id", "confidence"]

    raw = pd.read_csv(fixture_path, dtype=str)
    truth = pd.DataFrame(
        {
            "record_id": [f"{s}:{r}" for s, r in zip(raw["source"], raw["record_id"])],
            "entity_id": raw["entity_id"],
        }
    )
    prf = pairwise_prf(assign, truth)
    assert prf["f1"] >= 0.80

    eval_report = pipeline.run_evaluate(
        str(fixture_path),
        output_report=str(tmp_path / "reports" / "eval.json"),
    )
    assert "error_analysis" in eval_report
    assert eval_report["pairwise"]["f1"] >= 0.80
