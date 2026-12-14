"""Evaluation metrics (Member 2)."""
from __future__ import annotations

import pandas as pd


def pairwise_prf(pred: pd.DataFrame, truth: pd.DataFrame) -> dict:
    """Pairwise precision/recall/F1 over pairs of records placed in the same entity."""
    raise NotImplementedError("Member 2")


def blocking_recall(candidates: pd.DataFrame, truth: pd.DataFrame) -> dict:
    """Share of true matching pairs present in the candidates, plus the reduction ratio."""
    raise NotImplementedError("Member 2")
