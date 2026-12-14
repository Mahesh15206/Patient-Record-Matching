"""Unit tests for pairwise evaluation metrics (Member 2)."""

from __future__ import annotations

import pandas as pd
import pytest

from pm.evaluation.metrics import blocking_recall, pairwise_prf


def test_pairwise_prf_perfect():
    truth = pd.DataFrame({"record_id": ["a", "b", "c", "d"], "entity_id": [1, 1, 2, 3]})
    pred = pd.DataFrame({"record_id": ["a", "b", "c", "d"], "entity_id": [10, 10, 20, 30]})
    res = pairwise_prf(pred, truth)
    assert res == {"precision": 1.0, "recall": 1.0, "f1": 1.0}


def test_pairwise_prf_all_singletons():
    truth = pd.DataFrame({"record_id": ["a", "b", "c"], "entity_id": [1, 1, 2]})
    pred = pd.DataFrame({"record_id": ["a", "b", "c"], "entity_id": [1, 2, 3]})
    res = pairwise_prf(pred, truth)
    assert res["precision"] == pytest.approx(1.0)
    assert res["recall"] == pytest.approx(0.0)
    assert res["f1"] == pytest.approx(0.0)


def test_pairwise_prf_all_merged():
    truth = pd.DataFrame({"record_id": ["a", "b", "c"], "entity_id": [1, 1, 2]})
    pred = pd.DataFrame({"record_id": ["a", "b", "c"], "entity_id": [9, 9, 9]})
    res = pairwise_prf(pred, truth)
    assert res["precision"] == pytest.approx(1 / 3)
    assert res["recall"] == pytest.approx(1.0)
    assert res["f1"] == pytest.approx(0.5)


def test_blocking_recall():
    truth = pd.DataFrame({"record_id": ["a", "b", "c", "d"], "entity_id": [1, 1, 2, 2]})
    cands = pd.DataFrame(
        {
            "record_id_l": ["a", "a"],
            "record_id_r": ["b", "c"],
            "matched_keys": ["bk_phone", "bk_lastmeta_by"],
        }
    )
    res = blocking_recall(cands, truth, total_records=4)
    assert res["blocking_recall"] == pytest.approx(0.5)
    assert res["candidate_count"] == 2.0
    assert res["true_pairs"] == 2.0
