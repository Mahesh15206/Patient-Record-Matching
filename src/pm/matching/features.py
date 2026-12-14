"""Pair features (Member 2). See PROJECT_PLAN.md section 9."""
from __future__ import annotations

import pandas as pd


def build_features(pairs: pd.DataFrame, records: pd.DataFrame, stats=None) -> pd.DataFrame:
    """One row per candidate pair; keeps record_id_l / record_id_r for joining back."""
    raise NotImplementedError("Member 2")
