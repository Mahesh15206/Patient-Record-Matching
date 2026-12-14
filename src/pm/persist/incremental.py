"""Link a late batch to existing entities without recomputing everything (Member 1)."""
from __future__ import annotations

import pandas as pd


def link_incremental(conn, new_records: pd.DataFrame, scorer, clusterer) -> pd.DataFrame:
    """Returns Assignments (contract 3.4) for the new records only."""
    raise NotImplementedError("Member 1")
