"""`make load`: read sources -> normalise -> load into Postgres (Member 1).

Also writes data/interim/records.parquet (normalised records) and, when the input has labels,
data/interim/labels.csv (record_id, true_entity_id) for training and evaluation.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from pm import db
from pm.config import ROOT, settings
from pm.ingest.adapters import load_source
from pm.ingest.load import load_records
from pm.normalize.normalize import normalize_df

log = logging.getLogger(__name__)


def new_batch_id(prefix: str = "batch") -> str:
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}"


def read_and_normalize(input_path: str) -> pd.DataFrame:
    return normalize_df(load_source(input_path))


def run_load(input_path: str, batch_id: str | None = None) -> tuple[str, pd.DataFrame]:
    """Load a file or folder. Returns (batch_id, normalised records)."""
    records = read_and_normalize(input_path)
    batch_id = batch_id or new_batch_id("load")
    with db.connect() as conn:
        load_records(conn, records, batch_id)

    interim = ROOT / settings()["paths"]["interim_dir"]
    interim.mkdir(parents=True, exist_ok=True)
    records.drop(columns=["raw_json"], errors="ignore").to_parquet(interim / "records.parquet", index=False)
    if "true_entity_id" in records.columns:
        records[["record_id", "true_entity_id"]].to_csv(interim / "labels.csv", index=False)
        log.info("labels written to %s", Path(interim / "labels.csv").relative_to(ROOT))
    return batch_id, records
