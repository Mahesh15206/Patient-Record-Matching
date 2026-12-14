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
