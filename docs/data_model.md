# Data model

Owner: Member 1. Schema: `sql/002_schema.sql` · indexes: `sql/003_indexes.sql` · partitioning demo:
`sql/optional/004_partitioning.sql` · query evidence: [`query_plans/`](query_plans/README.md).

Numbers below come from the generated data (`make data`: 197,932 records, 52,002 people, 5 sources; see
[`DATA.md`](../DATA.md)). Blocking recall is measured on the history + dev truth only; the sealed test truth is
never read for data-layer work.

## Why PostgreSQL (SQL, not NoSQL)

The system runs three kinds of queries, and one relational store serves all of them:

| Access pattern | How PostgreSQL serves it |
|---|---|
| Candidate generation: equality self-joins on 8 blocking keys over the whole table | set-based SQL joins, one per key, using the same partial indexes |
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
| `source_record` | Every input record: original row (`raw` JSONB), normalised fields (incl. `email`), 8 blocking keys, `batch_id` | PK `record_id` (`<source>:<id>`); CHECK on `dob` range, `gender` ∈ M/F/U, phone digits, member-number digits, email format. Insert-only. |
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
Measured with `make blocking-report` on 157,928 loaded records (history + dev):

| Key | Definition | Catches | Recall alone | True pairs found only by this key |
|---|---|---|---:|---:|
| `bk_lastmeta_by` | metaphone(last) + birth year | spelling variants of surname | 62.4% | 1,332 |
| `bk_firstmeta_md` | metaphone(canonical first) + birth month-day | surname change, wrong birth year | 51.4% | 1,221 |
| `bk_phone` | last 7 phone digits | everything else differs | 55.5% | 4,082 |
| `bk_names` | sorted metaphones of canonical first + last | swapped names, nicknames, missing DOB, sparse records | 68.0% | 11,894 |
| `bk_dob_initials` | DOB (day/month-swap tolerant) + sorted initials | typos in both names, dd/mm vs mm/dd | 75.3% | 1,519 |
| `bk_member` | partial insurance member number | names and DOB both noisy | 12.9% | 1,056 |
| `bk_post_initials` | postcode + sorted initials | name typos plus a wrong birth year | 60.2% | 2,459 |
| `bk_email` | normalised email (hospital only; migration `005`) | duplicates inside the 5th source | 0.8% | 32 |
| **union** | | | **97.35%** | |

4.08 M candidate pairs instead of 12.5 billion possible pairs (reduction ratio 99.967%); 2 minutes in SQL.
Every key finds true pairs no other key finds, so none is redundant. The 2.65% never generated are mostly
sparse records (name only) whose name is also misspelt; see [limitations](limitations.md).

How the keys were chosen (measured, not assumed): the first design (last+year, first+DOB, phone, sorted
tokens+year, ambiguous-DOB swap, member, postcode+initial+year) reached 90.7% recall on an earlier synthetic
set. Inspecting the missed pairs showed swaps combined with nicknames or typos, and birth years off by one.
Replacing three keys with the year-free, nickname- and swap-tolerant versions above raised it to 98.2%; on the
harder final data (sparse records, more lookalikes) it is 97.35%.


## Indexes

Each index serves a query in `sql/queries/`; each is backed by a before/after `EXPLAIN (ANALYZE, BUFFERS)`
on 197,932 rows in [`query_plans/README.md`](query_plans/README.md). "Before" drops the index inside a
transaction that is rolled back.

| Index | Type | Serves | Before → after |
|---|---|---|---|
| `ix_sr_bk_*` (8, incl. `ix_sr_bk_email`) | partial B-tree (`WHERE key IS NOT NULL`) | single-record candidate lookup per key | 41–49 ms parallel seq scan → 0.01–0.03 ms index scan |
| `ix_sr_fullname_trgm` | GIN `gin_trgm_ops` | fuzzy name search `full_name % $1` | 190 ms → 11 ms |
| `ix_sr_batch` | B-tree | records of one batch (batch-scoped blocking) | 42 ms → 6 ms |
| `ix_link_entity` | B-tree | all records of an entity | 2.9 ms → 0.01 ms |
| `ix_review_open` | partial B-tree (`WHERE status = 'open'`) | oldest open review items | 1.3 ms → 0.02 ms |

Partial indexes stay small because many keys are NULL (no phone, no member number, email only in one source):
`ix_sr_bk_email` is 0.9 MB against a 126 MB table. The batch-wide candidate join uses them too: for `bk_phone`
the plan counts block sizes with an index-only scan on `ix_sr_bk_phone` and probes the inner side with an
index scan, joined to a parallel sequential scan of the outer side (a full pass is needed there anyway).

When an index hurts: every insert updates 11 indexes on `source_record`. For a one-off bulk load of
millions of rows it is faster to load first and create the indexes afterwards.

**Planner statistics matter as much as indexes.** The loader runs `ANALYZE source_record` in the same
transaction as each load. Without it, the first batch-scoped blocking query after loading the 40k test records
was planned with stale statistics (PostgreSQL assumed the batch was tiny) and ran for over 10 minutes; with
fresh statistics the same query finishes in seconds.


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

## Adapting to change (kickoff requirements)

- **Data-layer change: a new field.** The 5th source brings `email`. It was added as a migration,
  [`sql/005_email.sql`](../sql/005_email.sql): two `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, a CHECK constraint
  and one partial index. No existing table, column, index or query was rewritten; existing rows get NULL, which
  the partial index skips. The new query pattern (lookup by email) is in `sql/queries/lookup_bk_email.sql` with
  its plan (47 ms → 0.01 ms). On an existing database: `make migrate`.
- **New source with a different format.** The hospital source is nested JSON with ISO date-times. The adapter
  flattens nested JSON (`patient.name.given` → `patient_name_given`) and maps it through `COLUMN_ALIASES` in
  `src/pm/ingest/adapters.py`; normalisation, blocking and everything downstream are unchanged.
- **Late batch.** `link_incremental` loads it with its own `batch_id`, looks up candidates for the new records
  only (indexed), and links them to existing entities without touching existing links. It never merges two
  existing entities on its own: a new record that matches several entities joins the best one, and the other
  links go to the review queue (accepting one merges them, with history). Measured on the sealed test set +
  its 1,549-record late batch: automatic merging gave F1 0.970 (precision 0.962); review instead gives
  **F1 0.979** (precision 0.982, recall 0.977). `make evaluate-late` reproduces it.
- **A second data set that reuses record ids** (e.g. a file whose ids restart at 1) is rejected with a clear
  error instead of being silently skipped; prediction namespaces its ids (`namespace_ids` / `strip_namespace`).
