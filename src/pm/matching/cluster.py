"""Group scored pairs into consistent entities (Member 2). Produces Assignments (3.4) and ReviewItems (3.5)."""
from __future__ import annotations

import pandas as pd


def cluster(record_ids: list[str], scored: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    raise NotImplementedError("Member 2")
