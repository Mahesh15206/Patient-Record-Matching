"""Human-readable reasons for uncertain pairs (Member 2)."""
from __future__ import annotations

import pandas as pd


def explain_pairs(model, features: pd.DataFrame, top_k: int = 3) -> pd.Series:
    raise NotImplementedError("Member 2")
