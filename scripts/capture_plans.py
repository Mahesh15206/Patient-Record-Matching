"""Capture EXPLAIN ANALYZE evidence for every index (Member 1).

For each query in sql/queries/: drop its index inside a transaction, run EXPLAIN (ANALYZE, BUFFERS),
roll back (the index comes back untouched), then run it again with the index. Writes one markdown
file per query plus a summary table to docs/query_plans/.

    python scripts/capture_plans.py                  # needs data loaded (make load)
    python scripts/capture_plans.py --partitioning   # also the partition-pruning demo
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics

from pm import db
from pm.config import ROOT

QUERIES = ROOT / "sql" / "queries"
OUT = ROOT / "docs" / "query_plans"

# query file -> index it relies on
INDEX_FOR = {f"lookup_{k}": f"ix_sr_{k}" for k in (
    "bk_lastmeta_by", "bk_firstmeta_md", "bk_phone", "bk_names", "bk_dob_initials", "bk_member", "bk_post_initials",
    "bk_email")}
INDEX_FOR |= {"fuzzy_name": "ix_sr_fullname_trgm", "batch_records": "ix_sr_batch",
              "entity_records": "ix_link_entity", "open_reviews": "ix_review_open"}


def _scalar(cur, query, params=None):
    cur.execute(query, params)
    row = cur.fetchone()
    return row[0] if row else None


def seed_if_empty(conn) -> list[str]:
    """Entity links and review items are needed for their plans. If empty, seed them from labels."""
    notes = []
    with conn.cursor() as cur:
        if _scalar(cur, "SELECT count(*) FROM record_entity_link") == 0:
            labels = ROOT / "data" / "interim" / "labels.csv"
            if labels.exists():
                import pandas as pd

                from pm.persist.links import persist_results
                lab = pd.read_csv(labels, dtype=str)
                persist_results(conn, lab.rename(columns={"true_entity_id": "entity_id"}).assign(confidence=1.0),
                                None, None, "plan-capture-seed")
                notes.append(f"record_entity_link seeded from data/interim/labels.csv ({len(lab)} rows)")
        if _scalar(cur, "SELECT count(*) FROM review_queue") == 0:
            cur.execute("""
                INSERT INTO review_queue (record_id_l, record_id_r, prob, reason, status, created_at)
                SELECT record_id_l, record_id_r, 0.5, 'seeded for plan capture',
                       CASE WHEN random() < 0.95 THEN 'accepted' ELSE 'open' END,
                       now() - random() * interval '30 days'
                FROM (SELECT DISTINCT record_id_l, record_id_r FROM candidate_pair LIMIT 200000) p
            """)
            notes.append(f"review_queue seeded with {cur.rowcount} rows (95% resolved, 5% open)")
    conn.commit()
    return notes


def sample_values(conn) -> dict[str, object]:
    rnd = random.Random(7)
    vals: dict[str, object] = {}
    with conn.cursor() as cur:
        for name in INDEX_FOR:
            if name.startswith("lookup_"):
                key = name.removeprefix("lookup_")
                vals[name] = _scalar(cur, f"SELECT {key} FROM source_record WHERE {key} IS NOT NULL "  # constant
                                          f"OFFSET {rnd.randrange(1000)} LIMIT 1")
        full = _scalar(cur, "SELECT full_name FROM source_record WHERE length(full_name) > 10 OFFSET 777 LIMIT 1")
        vals["fuzzy_name"] = full[:3] + full[4:]                     # a typo'd name, as an API caller might send
        vals["batch_records"] = _scalar(cur, "SELECT batch_id FROM source_record GROUP BY 1 ORDER BY count(*) LIMIT 1")
        vals["entity_records"] = _scalar(cur, "SELECT entity_id FROM record_entity_link OFFSET 500 LIMIT 1")
        vals["open_reviews"] = None
    return vals


def explain(cur, query: str, value, runs: int) -> tuple[float, str]:
    times, plan = [], ""
    for _ in range(runs):
        cur.execute("SELECT set_limit(0.45)")
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + query, {"value": value})
        plan = "\n".join(r[0] for r in cur.fetchall())
        times.append(float(re.search(r"Execution Time: ([\d.]+) ms", plan).group(1)))
    return statistics.median(times), plan


def top_node(plan: str) -> str:
    """Name the access path: the index used, or the sequential scan."""
    m = re.search(r"(Index Only Scan|Index Scan|Bitmap Index Scan) (?:using|on) (\w+)", plan)
    if m:
        return f"{m.group(1)} on {m.group(2)}"
    m = re.search(r"(Parallel Seq Scan|Seq Scan) on (\w+)", plan)
    return f"{m.group(1)} on {m.group(2)}" if m else plan.splitlines()[0].split("(")[0].strip()


def partitions_scanned(plan: str) -> int:
    """Distinct partitions read: the table right after 'Scan [using idx] on' (aliases follow it)."""
    return len(set(re.findall(r"Scan (?:using \w+ )?on source_record_part_(\d)\b", plan)))


def capture(conn, runs: int) -> list[dict]:
    vals = sample_values(conn)
    results = []
    for name, index in INDEX_FOR.items():
        query = "\n".join(line for line in (QUERIES / f"{name}.sql").read_text().splitlines()
                          if not line.startswith("--"))
        with conn.cursor() as cur:
            cur.execute("BEGIN")
            cur.execute(f"DROP INDEX {index}")                          # index name is a constant above
            before_ms, before_plan = explain(cur, query, vals[name], runs)
            cur.execute("ROLLBACK")                                     # index restored
            after_ms, after_plan = explain(cur, query, vals[name], runs)
        res = {"query": name, "index": index, "value": str(vals[name]), "before_ms": before_ms,
               "after_ms": after_ms, "before_node": top_node(before_plan), "after_node": top_node(after_plan),
               "speedup": round(before_ms / after_ms, 1) if after_ms else None}
        results.append(res)
        (OUT / f"{name}.md").write_text(
            f"# {name}\n\nIndex: `{index}` · sample value: `{vals[name]}` · median of {runs} runs\n\n"
            f"```sql\n{query}\n```\n\n## Before (index dropped): {before_ms:.2f} ms\n\n```\n{before_plan}\n```\n\n"
            f"## After (with index): {after_ms:.2f} ms\n\n```\n{after_plan}\n```\n")
        print(f"{name:28s} {before_ms:9.2f} ms -> {after_ms:8.2f} ms  {res['after_node']}")
    return results


def partition_demo(conn) -> str:
    with conn.cursor() as cur:
        cur.execute((ROOT / "sql" / "optional" / "004_partitioning.sql").read_text())
        key = _scalar(cur, "SELECT bk_lastmeta_by FROM source_record WHERE bk_lastmeta_by IS NOT NULL LIMIT 1")
        phone = _scalar(cur, "SELECT bk_phone FROM source_record WHERE bk_phone IS NOT NULL LIMIT 1")
        cur.execute("EXPLAIN (ANALYZE, COSTS OFF) SELECT record_id FROM source_record_part WHERE bk_lastmeta_by = %s",
                    (key,))
        pruned = "\n".join(r[0] for r in cur.fetchall())
        cur.execute("EXPLAIN (ANALYZE, COSTS OFF) SELECT record_id FROM source_record_part WHERE bk_phone = %s",
                    (phone,))
        unpruned = "\n".join(r[0] for r in cur.fetchall())
    conn.commit()
    scanned_pruned, scanned_all = partitions_scanned(pruned), partitions_scanned(unpruned)
    text = (
        "# Partitioning demo: hash on bk_lastmeta_by (8 partitions)\n\n"
        "Created by `sql/optional/004_partitioning.sql` (a copy of `source_record`; the main table is not "
        "partitioned at this scale).\n\n"
        f"## Query on the partition key: {scanned_pruned} of 8 partitions scanned (pruning)\n\n```\n{pruned}\n```\n\n"
        f"## Query on another key (phone): {scanned_all} of 8 partitions scanned (no pruning)\n\n```\n{unpruned}\n```\n")
    (OUT / "partitioning.md").write_text(text)
    print(f"partitioning: key query scans {scanned_pruned}/8 partitions, phone query scans {scanned_all}/8")
    return text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--partitioning", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            rows = _scalar(cur, "SELECT count(*) FROM source_record")
            if not rows:
                raise SystemExit("source_record is empty: run `make load` first")
            cur.execute("ANALYZE")
        conn.autocommit = False
        notes = seed_if_empty(conn)
        conn.autocommit = True
        results = capture(conn, args.runs)
        if args.partitioning:
            partition_demo(conn)

    lines = ["# Query plans: before and after each index", "",
             f"Data: {rows:,} rows in `source_record`. Median execution time of {args.runs} runs, "
             "from `EXPLAIN (ANALYZE, BUFFERS)`. 'Before' drops the index inside a transaction that is "
             "rolled back. Regenerate with `make plans`.", ""]
    lines += [f"- {n}" for n in notes] + ([""] if notes else [])
    lines += ["| Query | Index | Before (ms) | After (ms) | Speed-up | Plan before → after |",
              "|---|---|---:|---:|---:|---|"]
    for r in results:
        lines.append(f"| [{r['query']}]({r['query']}.md) | `{r['index']}` | {r['before_ms']:.2f} | "
                     f"{r['after_ms']:.2f} | {r['speedup']}× | {r['before_node']} → {r['after_node']} |")
    if args.partitioning:
        lines += ["", "Partition pruning: see [partitioning.md](partitioning.md)."]
    (OUT / "README.md").write_text("\n".join(lines) + "\n")
    (OUT / "summary.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
