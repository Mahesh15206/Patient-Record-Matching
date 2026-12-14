"""Persist entities, links and review items in one transaction (Member 1)."""
from __future__ import annotations

import pandas as pd


def persist_results(conn, assignments: pd.DataFrame, scored_pairs: pd.DataFrame,
                    review_items: pd.DataFrame, model_version: str) -> None:
    """Write entity, record_entity_link, entity_history and review_queue rows atomically."""
    raise NotImplementedError("Member 1")


def merge_entities(conn, entity_a: int, entity_b: int, reason: str) -> int:
    raise NotImplementedError("Member 1")


def unmerge_record(conn, record_id: str, reason: str) -> int:
    raise NotImplementedError("Member 1")
