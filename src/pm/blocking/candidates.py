"""Candidate generation (Member 1). Produces CandidatePairs (contract 3.2).

Blocking keys are computed during normalisation and stored as indexed columns, so candidate
generation is a set of indexed equality joins in PostgreSQL: records are never compared all-vs-all.
"""
from __future__ import annotations

import logging

import pandas as pd
from psycopg import sql

from pm.config import settings
from pm.contracts import BLOCK_KEYS, CANDIDATE_COLUMNS, check_pairs

log = logging.getLogger(__name__)

SCOPES = {"all", "within", "touching"}


def _batch_filters(scope: str) -> tuple[sql.Composable, sql.Composable]:
    """(filter for the block-size subquery, filter for the pair join)."""
    if scope == "all":
        return sql.SQL(""), sql.SQL("")
    if scope == "within":      # both records in this batch (e.g. a test file predicted on its own)
        return (sql.SQL("AND s.batch_id = %(batch)s"),
                sql.SQL("AND a.batch_id = %(batch)s AND b.batch_id = %(batch)s"))
    # touching: at least one record in this batch (late batch linked to existing records)
    return sql.SQL(""), sql.SQL("AND (a.batch_id = %(batch)s OR b.batch_id = %(batch)s)")


def generate_candidates(conn, batch_id: str | None = None, scope: str = "within",
                        max_block_size: int | None = None) -> pd.DataFrame:
    """Insert candidate pairs into candidate_pair (one indexed self-join per key) and return them.

    scope: "all" = every stored record; "within" = only pairs inside `batch_id`;
           "touching" = pairs with at least one record in `batch_id`.
    Blocks larger than max_block_size are skipped for that key (other keys still cover those records).
    """
    if batch_id is None:
        scope = "all"
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    cap = max_block_size or settings()["blocking"]["max_block_size"]
    block_filter, pair_filter = _batch_filters(scope)
    params = {"batch": batch_id, "cap": cap}

    with conn.transaction():
        with conn.cursor() as cur:
            for key in BLOCK_KEYS:
                k = sql.Identifier(key)
                query = sql.SQL("""
                    INSERT INTO candidate_pair (record_id_l, record_id_r, matched_key)
                    SELECT a.record_id, b.record_id, {key_name}
                    FROM source_record a
                    JOIN source_record b ON a.{k} = b.{k} AND a.record_id < b.record_id
                    WHERE a.{k} IN (
                        SELECT s.{k} FROM source_record s
                        WHERE s.{k} IS NOT NULL {block_filter}
                        GROUP BY s.{k} HAVING count(*) BETWEEN 2 AND %(cap)s)
                      {pair_filter}
                    ON CONFLICT DO NOTHING
                """).format(key_name=sql.Literal(key), k=k, block_filter=block_filter, pair_filter=pair_filter)
                cur.execute(query, params)
                log.info("blocking %-18s +%d pairs", key, cur.rowcount)
    return fetch_candidates(conn, batch_id, scope)


def fetch_candidates(conn, batch_id: str | None = None, scope: str = "within") -> pd.DataFrame:
    """Read candidate pairs (one row per pair, keys comma-joined) for a scope."""
    if batch_id is None:
        scope = "all"
    _, pair_filter = _batch_filters(scope)
    query = sql.SQL("""
        SELECT cp.record_id_l, cp.record_id_r, string_agg(cp.matched_key, ',' ORDER BY cp.matched_key)
        FROM candidate_pair cp
        JOIN source_record a ON a.record_id = cp.record_id_l
        JOIN source_record b ON b.record_id = cp.record_id_r
        WHERE TRUE {pair_filter}
        GROUP BY cp.record_id_l, cp.record_id_r
    """).format(pair_filter=pair_filter)
    with conn.cursor() as cur:
        cur.execute(query, {"batch": batch_id})
        rows = cur.fetchall()
    out = pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)
    log.info("candidate pairs (%s): %d", scope, len(out))
    return check_pairs(out, "CandidatePairs")


def candidates_for_record(conn, rec: dict, limit: int | None = None,
                          exclude_batch_id: str | None = None) -> pd.DataFrame:
    """Stored records that share any blocking key with one normalised record, plus fuzzy-name matches.

    Used by the API (/match) and by incremental linking. Returns columns [record_id, matched_keys],
    best-covered candidates first. Every lookup is an indexed equality or trigram search.
    """
    blk = settings()["blocking"]
    limit = limit or blk["single_record_limit"]
    params: dict = {"rid": rec.get("record_id"), "ex": exclude_batch_id, "limit": limit,
                    "trgm_limit": blk["trigram_threshold"]}
    parts: list[sql.Composable] = []
    for key in BLOCK_KEYS:
        value = rec.get(key)
        if value is None or (isinstance(value, float) and value != value):
            continue
        params[key] = value
        parts.append(sql.SQL("SELECT s.record_id, {name} AS matched_key FROM source_record s "
                             "WHERE s.{k} = %({p})s").format(name=sql.Literal(key), k=sql.Identifier(key),
                                                              p=sql.SQL(key)))
    if rec.get("full_name"):
        params["full_name"] = rec["full_name"]
        parts.append(sql.SQL(
            "(SELECT s.record_id, 'trgm_name' AS matched_key FROM source_record s "
            "WHERE s.full_name %% %(full_name)s "
            "ORDER BY similarity(s.full_name, %(full_name)s) DESC LIMIT 50)"))
    if not parts:
        return pd.DataFrame(columns=["record_id", "matched_keys"])

    query = sql.SQL("""
        SELECT u.record_id, string_agg(DISTINCT u.matched_key, ',') AS matched_keys
        FROM ({union}) u
        JOIN source_record r ON r.record_id = u.record_id
        WHERE u.record_id IS DISTINCT FROM %(rid)s
          AND (%(ex)s::text IS NULL OR r.batch_id <> %(ex)s)
        GROUP BY u.record_id
        ORDER BY count(DISTINCT u.matched_key) DESC, u.record_id
        LIMIT %(limit)s
    """).format(union=sql.SQL(" UNION ALL ").join(parts))
    with conn.cursor() as cur:
        cur.execute("SELECT set_limit(%(trgm_limit)s::real)", params)   # pg_trgm similarity threshold for %
        cur.execute(query, params)
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=["record_id", "matched_keys"])


def generate_candidates_inmemory(records: pd.DataFrame, max_block_size: int = 300) -> pd.DataFrame:
    """Same blocking in pandas, for unit tests and development without a database."""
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
    all_pairs = pd.concat(frames) if frames else pd.DataFrame()
    if all_pairs.empty:
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)
    out = (
        all_pairs
        .groupby(["record_id_l", "record_id_r"], as_index=False)["matched_keys"]
        .agg(lambda s: ",".join(sorted(set(s))))
    )
    return check_pairs(out[CANDIDATE_COLUMNS], "CandidatePairs")
