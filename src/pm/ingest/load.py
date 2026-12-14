"""Load NormalizedRecords into source_record with COPY (Member 1)."""
from __future__ import annotations

import pandas as pd


def load_records(conn, records: pd.DataFrame, batch_id: str) -> int:
    """COPY records (plus raw JSONB) into source_record. Returns rows inserted."""
    raise NotImplementedError("Member 1")
