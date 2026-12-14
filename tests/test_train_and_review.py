"""Unit tests for training, model persistence, review reasons, and error analysis (Member 2)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from pm.blocking import candidates
from pm.evaluation import error_analysis, report
from pm.ingest import adapters
from pm.matching import cluster, features, review, score, train
from pm.normalize import normalize


def _load_mini_normalized() -> tuple[pd.DataFrame, pd.DataFrame]:
    fixture = Path(__file__).resolve().parent / "fixtures" / "mini.csv"
    raw = adapters.load_source(str(fixture))
    recs = normalize.normalize_df(raw)
    truth = pd.DataFrame(
        {
            "record_id": recs["record_id"].astype(str),
            "entity_id": recs["true_entity_id"].astype(str),
        }
    )
    return recs, truth


def test_entity_grouped_split_has_no_entity_leakage():
    recs, truth = _load_mini_normalized()
    merged = recs.merge(truth, on="record_id")
    folds = train.split_records_by_entity(merged, entity_col="entity_id", n_splits=5)
    assert len(folds) == 5
    for tr, va in folds:
        tr_ents = set(tr["entity_id"])
        va_ents = set(va["entity_id"])
        assert tr_ents.isdisjoint(va_ents)


def test_models_save_load_and_explain_pairs(tmp_path: Path):
    recs, truth = _load_mini_normalized()
    pairs = candidates.generate_candidates_inmemory(recs)
    stats = features.compute_name_stats(recs)
    feats = features.build_features(pairs, recs, stats)
    labels, groups = train.build_pair_labels_and_groups(pairs, truth)

    for mtype in ("rules", "logistic", "lightgbm"):
        mdl = train.train_model(feats, labels, groups, model_type=mtype)
        scored = score.score_pairs(mdl, feats)
        assert len(scored) == len(pairs)
        assert scored["prob"].between(0.0, 1.0).all()

    lgb_mdl = train.train_model(feats, labels, groups, model_type="lightgbm")
    m_path = tmp_path / "model.txt"
    meta_path = tmp_path / "model_meta.json"
    lgb_mdl.save(m_path, meta_path)
    loaded = train.Model.load(m_path, meta_path)
    assert loaded.model_version == lgb_mdl.model_version
    assert (loaded.predict_proba(feats) == lgb_mdl.predict_proba(feats)).all()

    reasons = review.explain_pairs(lgb_mdl, feats, top_k=3)
    assert len(reasons) == len(feats)
    assert all(isinstance(r, str) and len(r) > 0 for r in reasons)


def test_ablation_threshold_curve_and_error_analysis(tmp_path: Path):
    recs, truth = _load_mini_normalized()
    merged = recs.merge(truth, on="record_id")
    tr_df, va_df = train.split_records_by_entity(merged, entity_col="entity_id", n_splits=3)[0]
    tr_truth = tr_df[["record_id", "entity_id"]]
    va_truth = va_df[["record_id", "entity_id"]]

    tr_pairs = candidates.generate_candidates_inmemory(tr_df)
    va_pairs = candidates.generate_candidates_inmemory(va_df)
    stats = features.compute_name_stats(tr_df)
    tr_feats = features.build_features(tr_pairs, tr_df, stats)
    va_feats = features.build_features(va_pairs, va_df, stats)
    y_tr, g_tr = train.build_pair_labels_and_groups(tr_pairs, tr_truth)

    ablation = report.compute_ablation(tr_feats, y_tr, g_tr, va_df, va_feats, va_truth)
    assert len(ablation) == 5

    mdl = train.train_model(tr_feats, y_tr, g_tr, model_type="lightgbm")
    scored = score.score_pairs(mdl, va_feats)
    curve = report.threshold_curve(va_df["record_id"].tolist(), scored, va_truth, records=va_df)
    assert len(curve) == 6

    assign, review_df = cluster.cluster(
        va_df["record_id"].tolist(), scored, {"t_link": 0.65}, records=va_df
    )
    ea = error_analysis.analyze_errors(assign, va_truth, va_df, scored_pairs=scored)
    rq_metrics = report.review_queue_metrics(review_df, va_truth)
    assert "false_merges_count" in ea and "missed_links_count" in ea
    assert rq_metrics["count"] == len(review_df)

    md_path = report.render_evaluation_markdown(
        {
            "model_version": mdl.model_version,
            "pair_pr_auc": 0.9,
            "review_queue_size": len(review_df),
            "review_queue_metrics": rq_metrics,
            "ablation": ablation,
            "threshold_curve": curve,
            "error_analysis": ea,
        },
        out_path=tmp_path / "evaluation.md",
    )
    assert md_path.exists()
    assert "## 4. Ablation Study" in md_path.read_text(encoding="utf-8")

    fi_svg = report.render_feature_importance_svg(
        mdl.feature_importance().to_dict(orient="records"),
        out_path=tmp_path / "feature_importance.svg",
    )
    tc_svg = report.render_threshold_curve_svg(curve, out_path=tmp_path / "threshold_curve.svg")
    assert fi_svg.exists() and "<svg" in fi_svg.read_text(encoding="utf-8")
    assert tc_svg.exists() and "<svg" in tc_svg.read_text(encoding="utf-8")
