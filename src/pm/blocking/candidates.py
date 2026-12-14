"""Candidate generation (Member 1). Produces CandidatePairs (contract 3.2)."""
from __future__ import annotations

import pandas as pd

from pm.contracts import BLOCK_KEYS, CANDIDATE_COLUMNS, check_pairs


def generate_candidates(conn, batch_id: str | None = None) -> pd.DataFrame:
    """Batch candidates via indexed SQL self-joins on each blocking key (PROJECT_PLAN.md 4.4)."""
    raise NotImplementedError("Member 1: SQL blocking passes")


def candidates_for_record(conn, rec: dict, limit: int = 200) -> pd.DataFrame:
    """Candidates for one normalised record against stored records (API + incremental linking)."""
    raise NotImplementedError("Member 1: single-record UNION query + trigram lookup")


def generate_candidates_inmemory(records: pd.DataFrame, max_block_size: int = 300) -> pd.DataFrame:
    """In-memory blocking with the same keys. Used for development without a DB and in unit tests."""
    frames = []
    for key in BLOCK_KEYS:
        df = records[["record_id", key]].dropna()
        if df.empty:
            continue
        sizes = df.groupby(key)["record_id"].transform("size")
        df = df[sizes.between(2, max_block_size)]
        pairs = df.merge(df, on=key, suffixes=("_l", "_r"))
        pairs = pairs[pairs["record_id_l"] < pairs["record_id_r"]]
        frames.append(pairs[["record_id_l", "record_id_r"]].assign(matched_keys=key))
    if not frames:
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)
    out = (
        pd.concat(frames)
        .groupby(["record_id_l", "record_id_r"], as_index=False)["matched_keys"]
        .agg(lambda s: ",".join(sorted(set(s))))
    )
    return check_pairs(out[CANDIDATE_COLUMNS], "CandidatePairs")
