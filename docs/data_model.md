# Data model

Owner: Member 1. Schema: `sql/002_schema.sql` · indexes: `sql/003_indexes.sql` · partitioning demo:
`sql/optional/004_partitioning.sql` · query evidence: [`query_plans/`](query_plans/README.md).

Numbers below come from the synthetic data set (`make synthetic`: 175,287 records, 50,000 people, 4 sources)
and will be refreshed on the real dev data.

## Why PostgreSQL (SQL, not NoSQL)

The system runs three kinds of queries, and one relational store serves all of them:

| Access pattern | How PostgreSQL serves it |
|---|---|
| Candidate generation: equality self-joins on 7 blocking keys over the whole table | set-based SQL joins, one per key, using the same partial indexes |
| Single-record lookup (API `/match`, late batches): equality on each key + fuzzy name | partial B-tree indexes + a `pg_trgm` GIN index |
| Linking: one entity per record, atomic merge / unmerge with an audit trail | primary/foreign keys, CHECK constraints, transactions |

A document store (MongoDB) would add nothing: records have a fixed, known shape, and the hard requirements
(one entity per record, merges that are all-or-nothing, fuzzy text search) are native here. The original
source row is still kept untouched as `JSONB` in `source_record.raw`, so no source field is ever lost.
Trade-off accepted: one node, not horizontally scaled. At 200k–a few million rows that is ample;
partitioning (below) is the growth path.

## Tables

```
source_record (immutable, 1 row per input record)
      │ 1
      │                       candidate_pair (record_id_l < record_id_r, matched_key, prob)
      │ 0..1                  review_queue   (record pair, prob, reason, status)
record_entity_link ──► entity            entity_history (create / merge / unmerge / relink)
 (record_id PK)        (entity_id PK)
```

| Table | Purpose | Key constraints |
|---|---|---|
| `source_record` | Every input record: original row (`raw` JSONB), normalised fields, 7 blocking keys, `batch_id` | PK `record_id` (`<source>:<id>`); CHECK on `dob` range, `gender` ∈ M/F/U, phone digits, member-number digits. Insert-only. |
| `entity` | One row per resolved person | PK; `is_active` false once merged away (never deleted, history points at it) |
| `record_entity_link` | Which entity each record belongs to, with score, method and model version | **PK `record_id` = a record belongs to exactly one entity at a time**; FK to both sides; CHECK `confidence` ∈ [0,1], `method` ∈ model/rule/manual/singleton |
| `candidate_pair` | Pairs produced by blocking and their model score | PK (l, r, key); CHECK `record_id_l < record_id_r` (no duplicates or self-pairs) |
| `review_queue` | Uncertain pairs for a human, with a reason | UNIQUE (l, r); status ∈ open/accepted/rejected; a resolved item is never reopened by a re-run |
| `entity_history` | Audit trail of every change of a record's entity | event type CHECK; written in the same transaction as the change |

Every write path (`persist_results`, `merge_entities`, `unmerge_record`, `resolve_review`, `link_incremental`)
runs in one transaction; `tests/test_persist.py` checks that a failure half-way leaves no rows behind.

## Blocking keys

Computed in Python during normalisation (`src/pm/normalize/normalize.py`), stored as columns, joined in SQL.
A pair is a candidate if it shares **any** key; blocks with more than 300 records are skipped for that key.

| Key | Definition | Catches | Recall alone | True pairs found only by this key |
|---|---|---|---:|---:|
| `bk_lastmeta_by` | metaphone(last) + birth year | spelling variants of surname | 59.8% | 1,678 |
| `bk_firstmeta_md` | metaphone(canonical first) + birth month-day | surname change, wrong birth year | 54.6% | 1,949 |
| `bk_phone` | last 7 phone digits | everything else differs | 57.8% | 6,611 |
| `bk_names` | sorted metaphones of canonical first + last | swapped names, nicknames, missing DOB | 68.5% | 5,287 |
| `bk_dob_initials` | DOB (day/month-swap tolerant) + sorted initials | typos in both names, dd/mm vs mm/dd | 75.0% | 2,245 |
| `bk_member` | partial insurance member number | names and DOB both noisy | 11.5% | 635 |
| `bk_post_initials` | postcode + sorted initials | name typos plus a wrong birth year | 49.0% | 2,497 |
| **union** | | | **98.2%** | |

5.68 M candidate pairs instead of 15.4 billion possible pairs (reduction ratio 99.963%); 2 minutes in SQL
(`make blocking-report`). Every key finds true pairs no other key finds, so none is redundant.
The synthetic name pool is small (≈70 first × 62 last names), which inflates the `bk_names` and
`bk_lastmeta_by` blocks; real data with more varied names gives far fewer pairs per key.

How the keys were chosen (measured, not assumed): the first design (last+year, first+DOB, phone, sorted
tokens+year, ambiguous-DOB swap, member, postcode+initial+year) reached 90.7% recall. Inspecting the
missed pairs showed swaps combined with nicknames or typos, and birth years off by one. Replacing three
keys with the year-free, nickname- and swap-tolerant versions above raised recall to 98.2%.

## Indexes

Each index serves a query in `sql/queries/`; each is backed by a before/after `EXPLAIN (ANALYZE, BUFFERS)`
on 176,984 rows in [`query_plans/README.md`](query_plans/README.md). "Before" drops the index inside a
transaction that is rolled back.

| Index | Type | Serves | Before → after |
|---|---|---|---|
| `ix_sr_bk_*` (7) | partial B-tree (`WHERE key IS NOT NULL`) | single-record candidate lookup per key | ~50 ms parallel seq scan → ~0.02 ms index scan |
| `ix_sr_fullname_trgm` | GIN `gin_trgm_ops` | fuzzy name search `full_name % $1` | 288 ms → 14 ms |
| `ix_sr_batch` | B-tree | records of one (late) batch | 39 ms → 0.3 ms |
| `ix_link_entity` | B-tree | all records of an entity | 10 ms → 0.02 ms |
| `ix_review_open` | partial B-tree (`WHERE status = 'open'`) | oldest open review items | 18 ms → 0.04 ms |

Partial indexes stay small because many keys are NULL (no phone, no member number): each blocking
index is 2–3 MB against a 106 MB table. The batch-wide candidate join uses them too: for `bk_phone` the
plan counts block sizes with an index-only scan on `ix_sr_bk_phone` and probes the inner side with an
index scan, joined to a parallel sequential scan of the outer side (a full pass is needed there anyway).

When an index hurts: every insert updates 10 indexes on `source_record`. For a one-off bulk load of
millions of rows it is faster to load first and create the indexes afterwards.

## Partitioning (design + demo)

Not applied to the main table: at 200k rows a single table with partial indexes answers every lookup in
under 0.05 ms. At 50M+ rows the plan is **hash partitioning on `bk_lastmeta_by`** into 8–32 partitions
(`make plans` builds a copy, `source_record_part`, and captures [the plans](query_plans/partitioning.md)).

- **Speeds up:** a lookup on the partition key reads 1 of 8 partitions (pruning, shown in the plan); the
  blocking self-join for that key becomes 8 independent per-partition joins that can run in parallel;
  each partition's indexes are 1/8 the size.
- **Slows down / costs:** lookups on the other 6 keys read all 8 partitions (shown in the plan); a partitioned
  table's unique keys must include the partition key, so `record_id` alone can no longer be the primary
  key (the loader enforces it instead); a true match whose two surnames hash to different partitions is
  only found through the other keys.
- **Alternative considered:** list partitioning by `source`: cheap to archive or reload one source, but
  matching is mostly *across* sources, so almost every blocking join would span all partitions.

## Adapting to change

- **New source with a different format:** add its column names to `COLUMN_ALIASES` (or one small
  `SourceAdapter` subclass) in `src/pm/ingest/adapters.py`. Schema, blocking and everything downstream
  are unchanged.
- **New field to store:** one `ALTER TABLE source_record ADD COLUMN` + the column in `contracts.py`; it is
  already preserved in `raw` JSONB in the meantime.
- **Late batch:** `link_incremental` loads it with its own `batch_id`, looks up candidates for the new records
  only (indexed), and links them to existing entities without touching existing links.
