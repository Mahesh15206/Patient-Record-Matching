# Patient Record Matching — End-to-End Project Plan (Track E, team of 2)

> **Goal:** Given patient records from several source systems, decide which records belong to the same person and give every record one `entity_id`. Uncertain cases go to a review queue with a reason. Everything runs from one command on a fresh clone and is backed by a PostgreSQL data layer with query-plan evidence.
>
> **Scored on:** Results 35% (pairwise F1 on hidden data) · Approach 25% · Evaluation 20% · Code quality 20%. Each member's contribution is checked through commit history.

---

## 0. Before writing code

1. Read the released problem statement fully. Note the exact **input columns**, **output format**, **metric**, **number of sources**, and the **new requirement**, then update section 3 (Contracts) to match. Everything else in this plan stays the same.
2. Find out how hidden data is scored: a test file you predict on, or the judges running your code. Support both with one command:
   `make predict INPUT=data/raw/test.csv OUTPUT=predictions/predictions.csv`
3. Agree on the contracts in section 3 **before splitting up**. They are what lets the two halves join with no rework.
4. Rules: never inspect, hand-label or tune on test data. Never share code with other teams. Each member commits only their own work from their own account.

---

## 1. Architecture

```
            ┌────────────────────────── MEMBER 1: Data & Retrieval ──────────────────────────┐
 raw CSVs → │ adapters (per source) → normalise → block keys → Postgres (source_record)      │
            │                                          └→ candidate generation (SQL, indexed) │
            └───────────────────────────────────────────────┬────────────────────────────────┘
                                                            │ candidate_pairs (record_id_l, record_id_r)
            ┌────────────────────────── MEMBER 2: Matching & Serving ────────────────────────┐
            │ pair features → LightGBM pair model → scored_pairs → entity clustering         │
            │   → assignments (record_id, entity_id) + review items (pair, score, reason)    │
            └───────────────────────────────────────────────┬────────────────────────────────┘
                                                            │
            ┌──────────────── MEMBER 1: persistence ──────┴─────── MEMBER 2: outputs ─────────┐
            │ entity / record_entity_link / review_queue    │ predictions.csv, evaluation report │
            │ merge/unmerge txn, incremental linking        │ FastAPI (/match, /health, ...)     │
            └────────────────────────────────────────────────────────────────────────────────┘
```

**Pipeline stages (one function each):**

| # | Stage | Owner | Input | Output |
|---|-------|-------|-------|--------|
| 1 | Ingest + adapt | M1 | raw files | raw DataFrame per source |
| 2 | Normalise | M1 | raw DF | `NormalizedRecords` (contract 3.1) |
| 3 | Load to DB | M1 | NormalizedRecords | `source_record` table |
| 4 | Block / candidates | M1 | DB | `CandidatePairs` (contract 3.2) |
| 5 | Features | M2 | records + pairs | feature matrix |
| 6 | Score | M2 | features | `ScoredPairs` (contract 3.3) |
| 7 | Cluster | M2 | scored pairs + record ids | `Assignments` + `ReviewItems` (3.4, 3.5) |
| 8 | Persist | M1 | assignments, review items | `entity`, `record_entity_link`, `review_queue` |
| 9 | Predictions + evaluation | M2 | assignments (+ labels) | `predictions.csv`, metrics, report |
| 10 | API | M2 (uses M1's DB functions) | HTTP | JSON |

---

## 2. Repository structure

```
patient-matching/
├── README.md                     # both
├── AI_USAGE.md                   # both (each logs own agent mistakes)
├── Makefile                      # M1
├── docker-compose.yml            # M1
├── Dockerfile                    # M1
├── .env.example                  # M1
├── requirements.txt              # pinned (both add, M1 owns)
├── .github/workflows/ci.yml      # M1
├── config/
│   └── settings.yaml             # thresholds, blocking caps, paths (both)
├── sql/                          # M1
│   ├── 001_extensions.sql
│   ├── 002_schema.sql
│   ├── 003_indexes.sql
│   ├── 004_partitioning.sql      # stretch
│   └── queries/                  # named queries used in code + plans
├── src/pm/
│   ├── contracts.py              # SHARED — column names & dataclasses (agree first)
│   ├── config.py                 # M1
│   ├── db.py                     # M1 — connection, parameterised helpers
│   ├── ingest/
│   │   ├── adapters.py           # M1 — one adapter per source
│   │   └── load.py               # M1 — COPY into Postgres
│   ├── normalize/
│   │   ├── names.py              # M1
│   │   ├── dates.py              # M1
│   │   ├── phones_address.py     # M1
│   │   ├── nicknames.csv         # M1
│   │   └── normalize.py          # M1 — normalize_df()
│   ├── blocking/
│   │   ├── keys.py               # M1 — block key functions
│   │   └── candidates.py         # M1 — batch + single-record SQL
│   ├── persist/
│   │   ├── links.py              # M1 — write entities/links/review (one txn)
│   │   └── incremental.py        # M1 — link late batch to existing entities
│   ├── matching/
│   │   ├── features.py           # M2
│   │   ├── train.py              # M2
│   │   ├── score.py              # M2
│   │   ├── cluster.py            # M2
│   │   └── review.py             # M2 — reasons for uncertain pairs
│   ├── evaluation/
│   │   ├── metrics.py            # M2 — pairwise P/R/F1, blocking recall
│   │   └── error_analysis.py     # M2
│   ├── pipeline.py               # M2 — run_train(), run_predict() wiring all stages
│   └── api/
│       └── app.py                # M2 — FastAPI
├── models/                       # M2 — model.txt + model_meta.json (version)
├── predictions/                  # M2 — predictions.csv
├── reports/                      # M2 — metrics json, plots
├── docs/
│   ├── architecture.md           # M2
│   ├── data_model.md             # M1 (schema, indexes, partitioning, SQL vs NoSQL)
│   ├── query_plans/              # M1 — before/after EXPLAIN ANALYZE outputs
│   ├── api.md                    # M2
│   ├── evaluation.md             # M2
│   ├── runbook.md                # M1
│   └── limitations.md            # both
└── tests/
    ├── test_normalize.py         # M1
    ├── test_blocking.py          # M1
    ├── test_persist.py           # M1
    ├── test_features.py          # M2
    ├── test_cluster.py           # M2
    ├── test_metrics.py           # M2
    ├── test_api.py               # M2
    └── test_end_to_end.py        # both (integration, on a tiny fixture)
```

---

## 3. Contracts (agree first, commit first)

The contracts live in `src/pm/contracts.py`. **Both members code against these names only.** If a contract needs to change, change it in a small PR that both of you approve.

### 3.1 NormalizedRecords (M1 produces → M2 consumes)

| column | type | notes |
|---|---|---|
| `record_id` | str | unique across all sources (`<source>:<original_id>`) |
| `source` | str | source system name |
| `first_name` | str \| null | lowercase, ascii, no titles |
| `middle_name` | str \| null | |
| `last_name` | str \| null | |
| `full_name` | str \| null | `first middle last`, single spaces |
| `name_tokens_sorted` | str \| null | tokens sorted alphabetically (catches swapped parts) |
| `first_canonical` | str \| null | nickname-resolved first name (bill → william) |
| `first_metaphone` / `last_metaphone` | str \| null | Double Metaphone primary code |
| `dob` | date \| null | parsed |
| `dob_ambiguous` | bool | day and month both ≤ 12 in a source that could be dd/mm or mm/dd |
| `birth_year` | int \| null | |
| `gender` | `M`/`F`/`U` | |
| `phone` | str \| null | digits only, last 10 |
| `address_norm` | str \| null | lowercase, abbreviations expanded |
| `postcode` | str \| null | |
| `member_no_partial` | str \| null | digits only |
| `record_date` | date \| null | |
| `bk_*` | str \| null | blocking keys (see 4.4) |

### 3.2 CandidatePairs (M1 → M2)
`record_id_l`, `record_id_r` (always `record_id_l < record_id_r`, no duplicates), `matched_keys` (comma-separated list of the blocking keys that produced the pair).

### 3.3 ScoredPairs (M2 internal / → M1 persist)
`record_id_l`, `record_id_r`, `prob` (0–1), `model_version`.

### 3.4 Assignments (M2 → M1 persist, → predictions)
`record_id`, `entity_id`, `confidence` (min link probability inside its group, or 1.0 for singletons).

### 3.5 ReviewItems (M2 → M1 persist)
`record_id_l`, `record_id_r`, `prob`, `reason` (human-readable string).

### 3.6 Function signatures

```python
# ---- Member 1 ----
def load_source(path: str, source: str) -> pd.DataFrame                   # ingest/adapters.py
def normalize_df(raw: pd.DataFrame, source: str) -> pd.DataFrame          # normalize/normalize.py  -> 3.1
def load_records(conn, records: pd.DataFrame, batch_id: str) -> int       # ingest/load.py
def generate_candidates(conn, batch_id: str | None = None) -> pd.DataFrame  # blocking/candidates.py -> 3.2
def candidates_for_record(conn, rec: dict, limit: int = 200) -> pd.DataFrame  # single record (API / incremental)
def fetch_records(conn, record_ids: list[str]) -> pd.DataFrame           # db.py -> 3.1
def persist_results(conn, assignments, scored_pairs, review_items, model_version) -> None  # one transaction
def link_incremental(conn, new_records, scorer, model_version, batch_id=None) -> pd.DataFrame  # persist/incremental.py
# scorer(candidate_pairs, records) -> ScoredPairs (+ optional "reason" column)  <- Member 2 provides this
# API helpers (persist/links.py): entity_records(conn, id), entity_of(conn, ids),
#   list_review(conn, status, limit), resolve_review(conn, review_id, accept)

# ---- Member 2 ----
def build_features(pairs: pd.DataFrame, records: pd.DataFrame, stats: NameStats) -> pd.DataFrame
def train_model(features: pd.DataFrame, labels: pd.Series, groups: pd.Series) -> Model
def score_pairs(model: Model, features: pd.DataFrame) -> pd.DataFrame     # -> 3.3
def cluster(record_ids: list[str], scored: pd.DataFrame, cfg) -> tuple[pd.DataFrame, pd.DataFrame]  # -> 3.4, 3.5
def pairwise_prf(pred: pd.DataFrame, truth: pd.DataFrame) -> dict
def run_predict(input_path: str, output_path: str) -> None                # pipeline.py
```

**Tip for working in parallel:** M2 can start straight away on dev data by calling a temporary `normalize_df` and `generate_candidates` stub (simple pandas versions), and swap in M1's real functions when they merge. M1 can test persistence with a fake `Assignments` frame.

---

# MEMBER 1 — Data & Retrieval

## 4. Ingestion, normalisation and blocking

### 4.1 Source adapters (`ingest/adapters.py`)
- One small class per source, `SourceAdapter.to_common(df) -> df`, that maps that source's column names and formats to the common raw columns (`first_name`, `last_name`, `full_name`, `dob_raw`, `gender_raw`, `phone_raw`, `address_raw`, `member_no_raw`, `record_date_raw`).
- Keep a registry: `ADAPTERS = {"clinic": ClinicAdapter, "lab": LabAdapter, ...}`. **A new source (the likely new requirement) is one new class plus one registry line.** Point this out in the README; it shows the design adapts.
- Bad rows are logged and kept, not dropped: unparseable fields become null, and a `parse_warnings` column records what failed.

### 4.2 Normalisation rules (`normalize/`)
| field | rules |
|---|---|
| names | `unidecode`, lowercase, strip punctuation, remove titles (mr, mrs, dr, ms, jr, sr), split `"LAST, FIRST"` when there is a comma, collapse spaces, handle single-field full names by splitting on the last token |
| nicknames | `nicknames.csv` (bill→william, bob→robert, liz→elizabeth, …) → `first_canonical` |
| phonetics | `jellyfish.metaphone` (or Double Metaphone) on first and last |
| DOB | parse with per-source format first, fall back to `dateutil`; reject dates in the future or before 1900; set `dob_ambiguous` when day ≤ 12 and month ≤ 12 |
| gender | map m/male/1 → M, f/female/2 → F, else U |
| phone | digits only, drop country code, keep the last 10; null if fewer than 7 digits; null known junk (0000000000, 1234567890) |
| address | lowercase; expand st→street, rd→road, ave→avenue, apt→apartment, etc.; extract postcode with regex |
| member no | digits only |

All functions are pure and vectorised where possible. Unit-test each with nasty cases.

### 4.3 Loading (`ingest/load.py`)
- `COPY` through psycopg's `copy` API (fast for 200k+ rows). `source_record` is immutable: insert only, never update.
- Each load has a `batch_id`, which is what makes "link the late batch without rerunning everything" possible.

### 4.4 Blocking (`blocking/`)
Compute the keys in Python while normalising, store them as columns, and **join in SQL on indexed columns**. A pair is a candidate if it shares **any** key (union of passes):

| key | definition | catches |
|---|---|---|
| `bk_lastmeta_by` | last_metaphone + birth_year | spelling variants |
| `bk_firstmeta_md` | first_metaphone + birth month-day | surname changes, wrong birth year |
| `bk_phone` | last 7 phone digits | everything else differs |
| `bk_names` | sorted metaphones of canonical first + last name | swapped names, nicknames, missing DOB |
| `bk_dob_initials` | DOB (day/month-swap tolerant) + sorted initials | typos in both names, dd/mm vs mm/dd |
| `bk_member` | member_no_partial | partial insurance id |
| `bk_post_initials` | postcode + sorted initials | typos in names together with a wrong birth year |

**Batch candidate SQL (one pass per key, then de-duplicate):**
```sql
INSERT INTO candidate_pair (record_id_l, record_id_r, matched_key)
SELECT a.record_id, b.record_id, 'bk_lastmeta_by'
FROM source_record a
JOIN source_record b
  ON a.bk_lastmeta_by = b.bk_lastmeta_by AND a.record_id < b.record_id
WHERE a.bk_lastmeta_by IN (
  SELECT bk_lastmeta_by FROM source_record
  WHERE bk_lastmeta_by IS NOT NULL
  GROUP BY 1 HAVING count(*) <= %(max_block)s)     -- cap huge blocks
ON CONFLICT DO NOTHING;
```
- Cap block size (for example 300). Very common surnames are still covered by the other keys.
- **Measure blocking recall** on the dev labels: the share of true matching pairs that appear in the candidates. Target ≥ 99%. Also report the reduction ratio (candidates ÷ all possible pairs). Tune the keys until recall is high and candidates stay manageable. This number goes into the evaluation report.

**Single-record retrieval** (`candidates_for_record`), used by the API and incremental linking: one parameterised `UNION` query over the key columns, plus a trigram query on `full_name` (`full_name % %(name)s` ordered by `similarity`) limited to N rows.

## 5. Data layer

### 5.1 Why PostgreSQL (goes in `docs/data_model.md`)
- The access patterns are relational: equality lookups on blocking keys, self-joins for candidates, and fuzzy name search. Postgres covers all three with B-tree indexes plus `pg_trgm` GIN.
- Correctness needs **constraints and transactions**: a record belongs to exactly one entity, and merge/unmerge must be atomic and auditable.
- One store keeps it simple and reproducible. A document store would add nothing, because the records have a fixed, known shape. Raw source rows are kept as `JSONB` for traceability.
- Trade-off you accept: one node, not horizontally sharded. At the stated scale that's fine; partitioning (5.4) is the path to growth.

### 5.2 Schema (`sql/002_schema.sql`)
```sql
CREATE TABLE source_record (
  record_id          TEXT PRIMARY KEY,
  source             TEXT NOT NULL,
  batch_id           TEXT NOT NULL,
  raw                JSONB NOT NULL,                -- original row, untouched
  first_name         TEXT, middle_name TEXT, last_name TEXT,
  full_name          TEXT, name_tokens_sorted TEXT, first_canonical TEXT,
  first_metaphone    TEXT, last_metaphone TEXT,
  dob                DATE CHECK (dob IS NULL OR dob BETWEEN DATE '1900-01-01' AND CURRENT_DATE),
  dob_ambiguous      BOOLEAN NOT NULL DEFAULT FALSE,
  birth_year         SMALLINT,
  gender             CHAR(1) NOT NULL DEFAULT 'U' CHECK (gender IN ('M','F','U')),
  phone              TEXT CHECK (phone IS NULL OR phone ~ '^[0-9]{7,10}$'),
  address_norm       TEXT, postcode TEXT, member_no_partial TEXT,
  record_date        DATE,
  bk_lastmeta_by TEXT, bk_firstmeta_md TEXT, bk_phone TEXT, bk_names TEXT,
  bk_dob_initials TEXT, bk_member TEXT, bk_post_initials TEXT,
  loaded_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE entity (
  entity_id     BIGSERIAL PRIMARY KEY,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  is_active     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE record_entity_link (
  record_id      TEXT PRIMARY KEY REFERENCES source_record(record_id),  -- one entity per record
  entity_id      BIGINT NOT NULL REFERENCES entity(entity_id),
  confidence     REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  method         TEXT NOT NULL CHECK (method IN ('model','rule','manual','singleton')),
  model_version  TEXT NOT NULL,
  linked_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE candidate_pair (
  record_id_l TEXT NOT NULL REFERENCES source_record(record_id),
  record_id_r TEXT NOT NULL REFERENCES source_record(record_id),
  matched_key TEXT NOT NULL,
  prob        REAL CHECK (prob IS NULL OR prob BETWEEN 0 AND 1),
  PRIMARY KEY (record_id_l, record_id_r, matched_key),
  CHECK (record_id_l < record_id_r)
);

CREATE TABLE review_queue (
  review_id    BIGSERIAL PRIMARY KEY,
  record_id_l  TEXT NOT NULL REFERENCES source_record(record_id),
  record_id_r  TEXT NOT NULL REFERENCES source_record(record_id),
  prob         REAL NOT NULL,
  reason       TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','rejected')),
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (record_id_l, record_id_r),
  CHECK (record_id_l < record_id_r)
);

CREATE TABLE entity_history (              -- audit of merges/unmerges
  event_id     BIGSERIAL PRIMARY KEY,
  event_type   TEXT NOT NULL CHECK (event_type IN ('create','merge','unmerge','relink')),
  record_id    TEXT REFERENCES source_record(record_id),
  from_entity  BIGINT, to_entity BIGINT,
  model_version TEXT, reason TEXT,
  at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
```
The `record_entity_link.record_id` primary key enforces "a record belongs to exactly one entity at a time" in the database itself.

### 5.3 Indexes (`sql/003_indexes.sql`): only ones a real query uses
```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX ix_sr_bk_lastmeta_by  ON source_record (bk_lastmeta_by)  WHERE bk_lastmeta_by IS NOT NULL;
CREATE INDEX ix_sr_bk_firstmeta_md ON source_record (bk_firstmeta_md) WHERE bk_firstmeta_md IS NOT NULL;
CREATE INDEX ix_sr_bk_phone        ON source_record (bk_phone)        WHERE bk_phone IS NOT NULL;
CREATE INDEX ix_sr_bk_names    ON source_record (bk_names)    WHERE bk_names IS NOT NULL;
CREATE INDEX ix_sr_bk_member       ON source_record (bk_member)       WHERE bk_member IS NOT NULL;
CREATE INDEX ix_sr_fullname_trgm   ON source_record USING GIN (full_name gin_trgm_ops);
CREATE INDEX ix_link_entity        ON record_entity_link (entity_id);           -- "all records of entity X"
CREATE INDEX ix_review_open        ON review_queue (created_at) WHERE status = 'open';
```
Partial indexes (`WHERE ... IS NOT NULL`) keep them small, because many keys are null. Drop any index you can't show a query using.

**Evidence (`docs/query_plans/`)** — for each of these queries, save `EXPLAIN (ANALYZE, BUFFERS)` **before** and **after** the index on the full 200k table:
1. Single-record candidate lookup by `bk_lastmeta_by` (Seq Scan → Index/Bitmap Scan).
2. Fuzzy name lookup `full_name % 'jon smyth'` (Seq Scan → Bitmap Index Scan on the GIN index).
3. Phone lookup.
4. All records of an entity (API `/entities/{id}`).
Script it: `make plans` runs `scripts/capture_plans.py`, which drops the indexes, runs the queries, recreates the indexes, runs them again, and writes markdown with timings. Summarise in a table in `data_model.md` (query, before ms, after ms, plan node).

### 5.4 Partitioning (stretch, documented either way)
- Design: `PARTITION BY HASH (bk_lastmeta_by)` into 8 partitions, or `LIST (source)`.
- What it speeds up: blocking self-joins become per-partition joins that can run in parallel, and each partition's index is smaller.
- What it costs: a true match whose two records land in different partitions (for example a surname spelled differently, so a different metaphone) is missed by that pass. The other keys (phone, first+DOB) catch it across partitions, so recall on cross-partition matches is measured and reported.
- Show partition pruning with `EXPLAIN` on an equality query on the partition key.
- Note in the docs: needs PostgreSQL (not SQLite).

### 5.5 Persistence (`persist/links.py`)
- `persist_results` runs **inside one transaction**: create entities, upsert `record_entity_link`, insert `entity_history` rows, insert `review_queue` items. Use parameterised queries only (`psycopg` `%s` / `executemany` / `COPY`).
- `merge_entities(a, b, reason)` and `unmerge_record(record_id, reason)` are each one transaction with a history row. Test that a failure halfway leaves nothing changed.

### 5.6 Incremental linking (`persist/incremental.py`): the late-batch requirement
For each new record:
1. normalise it and load it (new `batch_id`),
2. call `candidates_for_record` against **existing** records only, using the indexes,
3. let M2's scorer score the pairs,
4. decide:
   - best probability ≥ link threshold and all its strong links point to one entity → attach to that entity;
   - strong links point to several entities → send to the review queue (or merge, if every link is very strong);
   - nothing strong → create a new singleton entity;
   - in the uncertain band → review queue.
5. Write everything in one transaction.

Nothing already linked gets recomputed. Show the time and number of rows touched in the runbook.

## 6. Infrastructure (M1)
- **docker-compose.yml:** `db` (postgres:16, healthcheck, mounts `sql/` to `/docker-entrypoint-initdb.d`) and `app` (builds the Dockerfile, depends on a healthy db, runs uvicorn).
- **.env.example:** `DATABASE_URL=postgresql://pm:pm@localhost:5432/pm`, `MODEL_PATH=models/model.txt`, `GIT_SHA=`, `LOG_LEVEL=INFO`. Never commit `.env`.
- **Makefile targets:**
  ```make
  setup:      pip install -r requirements.txt
  db:         docker compose up -d db
  load:       python -m pm.pipeline load --input data/raw
  train:      python -m pm.pipeline train
  predict:    python -m pm.pipeline predict --input $(INPUT) --output $(OUTPUT)
  evaluate:   python -m pm.pipeline evaluate
  plans:      python scripts/capture_plans.py
  test:       pytest -q
  serve:      uvicorn pm.api.app:app --host 0.0.0.0 --port 8000
  all:        db load train predict evaluate
  ```
- **CI (`.github/workflows/ci.yml`):** Postgres service container, `pip install`, `ruff check`, `pytest`.
- **Logging:** standard `logging`, one line per pipeline stage with counts (records loaded, candidates, links, review items).

## 7. Member 1 tests
- `test_normalize.py`: "SMITH, John" → first=john, last=smith; "Dr. José Núñez" → jose nunez; DOB formats (03/04/1990 ambiguous, 1990-04-03, 3-Apr-1990); phone "+91 98765-43210" → 9876543210; junk phone → null.
- `test_blocking.py`: swapped names share `bk_names`; a known matching pair from fixtures appears in the candidates; no self-pairs; `l < r`; block cap respected.
- `test_persist.py` (against the test DB): one entity per record is enforced; a transaction rolled back halfway leaves no partial rows; unmerge writes history.

---

# MEMBER 2 — Matching & Serving

## 8. Training data
- Load the dev set through M1's pipeline, then generate candidates with M1's blocking.
- Label each candidate pair `1` if both records share a true entity, else `0`.
- **Split by entity, not by pair** (GroupKFold on entity id, 5 folds, or 80/20 entities). Assign the records of each entity to one fold, block within the fold, and train and evaluate separately. Splitting pairs at random leaks people across the split and inflates F1. Say this in the docs; judges look for it.
- Add the given known matching / non-matching pairs as extra labelled rows (if they aren't already among the candidates, add them).

## 9. Pair features (`matching/features.py`)
All features come from one row each of the left and right records. Missing values stay as NaN (LightGBM handles them) plus explicit `*_missing` flags.

| group | features |
|---|---|
| first name | Jaro-Winkler, Levenshtein ratio, exact, `first_canonical` equal (nickname), metaphone equal, initial-only match (j vs john) |
| last name | Jaro-Winkler, Levenshtein ratio, exact, metaphone equal, one contains the other (double-barrelled names) |
| swaps | first(l)≈last(r) **and** last(l)≈first(r); token-set ratio on the full name; sorted-token equal |
| name rarity | `-log(freq(last_name))` and `-log(freq(first_name))` computed on the training records: a match on a rare name is strong evidence, on "smith" it's weak. **This is usually a big win.** |
| DOB | exact; day/month swapped equal; year equal; year diff; one-digit difference (typo); one missing |
| gender | equal, conflict (both known and different), missing |
| phone | exact; last 7 equal; edit distance |
| address | token-set ratio; postcode equal; house number equal |
| member no | partial equal / one is a suffix of the other |
| context | same source (same source + everything equal = likely a true duplicate); record date gap (days); number of blocking keys that matched (`matched_keys` count) |

Implement with `rapidfuzz.distance` and `rapidfuzz.process.cdist`-style vectorisation over arrays. Loop over pairs only if fast enough (it is, at a few million pairs, with rapidfuzz).

## 10. Model (`matching/train.py`, `score.py`)
- **Baseline first:** a hand-weighted rule score (for example DOB exact + last JW > 0.9 + first JW > 0.85 → match). It gives a submittable result early and a number to beat in the comparison table.
- **Main model:** LightGBM binary classifier (`num_leaves` 31–63, `learning_rate` 0.05, early stopping on the validation fold, `scale_pos_weight` or nothing, since you tune the threshold anyway).
- **Compare at least two models** in the evaluation: rules vs logistic regression vs LightGBM. Report pair-level PR-AUC and final pairwise F1.
- Save `models/model.txt` and `models/model_meta.json` (`model_version` = date + short git SHA, feature list, thresholds, validation metrics). The API `/version` reads this file.
- Optional: calibrate probabilities (isotonic on the validation fold) so the review-band thresholds mean something.

## 11. Entity clustering (`matching/cluster.py`)
Pair decisions can contradict each other (A=B, B=C, but A≠C). Grouping must be consistent:

1. Build a graph whose edges are pairs with `prob ≥ t_link`.
2. Take connected components (networkx, or union-find for speed).
3. **Split risky components:** if a component has more than `max_size` records (for example 8) or its weakest internal link is below `t_strong`, re-cluster it with **average-linkage agglomerative clustering**. Distance = `1 − prob`; missing pairs count as distance 1; cut at `1 − t_link`. This stops one wrong edge from chaining two families together.
4. **Cannot-link rules** (hard): never merge records with conflicting known gender **and** different first names; with DOBs that differ by more than one digit **and** different first names (twins and family members at one address).
5. Records with no edges become singleton entities.
6. Tune `t_link`, `t_strong`, `max_size` on the validation fold **for pairwise F1 after clustering**, not for pair accuracy. Grid search is fine.

Output: `Assignments` (3.4). The `entity_id` is stable: the smallest `record_id` in the group, hashed, or a sequence number.

## 12. Review queue (`matching/review.py`)
- Pairs with `t_low ≤ prob < t_link` (for example 0.35–0.65), plus pairs cut by the cluster split or the cannot-link rules → `ReviewItems`.
- **Reason text** from the top LightGBM feature contributions (`model.predict(X, pred_contrib=True)`), turned into plain words:
  `"DOB and phone match; last name differs (Jaro-Winkler 0.71); different sources"`.
- Report how many items go to review and what precision you'd get if a human resolved them.

## 13. Evaluation (`evaluation/`)
**Metrics (`metrics.py`)**
```python
def pairwise_prf(pred, truth):
    # pred, truth: DataFrames [record_id, entity_id] on the same records
    df = pred.merge(truth, on="record_id", suffixes=("_p", "_t"))
    c2 = lambda n: n * (n - 1) // 2
    tp = df.groupby(["entity_id_p", "entity_id_t"]).size().map(c2).sum()
    pred_pairs = df.groupby("entity_id_p").size().map(c2).sum()
    true_pairs = df.groupby("entity_id_t").size().map(c2).sum()
    p = tp / pred_pairs if pred_pairs else 1.0
    r = tp / true_pairs if true_pairs else 1.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}
```
Unit-test it on small hand-made examples (perfect, all singletons, all merged).

**Report (`docs/evaluation.md`, numbers from `reports/metrics.json`)**
1. Blocking: recall and reduction ratio per key and for the union (from M1).
2. Model comparison table: rules / logistic regression / LightGBM → pair PR-AUC, pairwise P, R, F1.
3. Effect of each step (ablation): + name rarity, + swap features, + cluster splitting, + cannot-link rules.
4. Threshold curve: F1 vs `t_link`.
5. **Error analysis (`error_analysis.py`):**
   - false merges and missed links broken down by source pair (clinic–lab, …) and by the field that disagreed;
   - 10 example errors of each kind, with the record fields side by side and an explanation of why;
   - known weak spots: twins, family members at one address, people with a common name and missing DOB, records with almost nothing filled in.
6. Feature importance (gain) plot.
7. Honest limitations: what you'd fix with more time.

## 14. Pipeline wiring (`pipeline.py`, M2 owns, calls M1 functions)
```python
def run_predict(input_path, output_path):
    conn = db.connect()
    raw = adapters.load_source(input_path, source="auto")      # M1
    recs = normalize.normalize_df(raw, source="auto")           # M1
    batch = load.load_records(conn, recs, batch_id=new_batch())  # M1
    pairs = candidates.generate_candidates(conn, batch_id=batch)  # M1
    feats = features.build_features(pairs, recs, name_stats)    # M2
    scored = score.score_pairs(model, feats)                     # M2
    assign, review = cluster.cluster(recs.record_id.tolist(), scored, cfg)  # M2
    links.persist_results(conn, assign, scored, review, model_version)       # M1
    write_predictions(assign, output_path)                       # M2, exact template format
```
Also add `train`, `evaluate` and `load` sub-commands. **If the DB isn't reachable, the pipeline fails with a clear message** that names the fix (`make db`).

## 15. API (`api/app.py`, FastAPI)
| method | path | does |
|---|---|---|
| GET | `/health` | DB ping + model loaded → `{"status":"ok"}` or 503 |
| GET | `/version` | `{"commit": GIT_SHA, "model_version": ..., "trained_at": ...}` |
| POST | `/match` | body = one patient record → normalise → `candidates_for_record` → score → top-k matches with prob, entity_id, reason |
| GET | `/entities/{entity_id}` | all linked records + confidence |
| GET | `/review-queue?status=open&limit=50` | open review items |
| POST | `/review-queue/{id}/resolve` | accept/reject → calls M1's merge/unmerge |

- Validate input with Pydantic (bad DOB → 422 with a clear message, not a 500).
- OpenAPI docs come free at `/docs`. Copy example requests and responses into `docs/api.md`.

## 16. Member 2 tests
- `test_features.py`: swapped names → swap flag 1; nickname bill/william → canonical equal; missing DOB → NaN + flag.
- `test_cluster.py`: chain A-B-C with a weak A-C is split as expected; cannot-link is respected; singletons get entities; output covers every input record exactly once.
- `test_metrics.py`: pairwise F1 on hand-built cases.
- `test_api.py`: `TestClient` smoke test: `/health`, `/version`, `/match` with a fixture record, 422 on bad input.

---

# INTEGRATION — joining the halves

## 17. Merge order
1. **Contracts PR** (`contracts.py`, `config/settings.yaml`, repo skeleton, empty Makefile targets). Both review it. Merge first.
2. M1: schema + adapters + normalise + load → merge. M2 can now replace the stub normaliser.
3. M1: blocking + candidates → merge. M2 replaces the stub candidate generator.
4. M2: features + model + cluster + metrics + `pipeline.py` → merge. **First end-to-end run → first predictions file committed.**
5. M1: persistence + incremental; M2: review reasons + API → merge.
6. M1: indexes + plans + Docker + CI; M2: evaluation report + error analysis → merge.
7. Both: docs, README, AI_USAGE → merge.

Work on short branches (`m1/blocking`, `m2/cluster`), open a PR, and have the other person review it. Never push directly to `main` once the contracts are merged.

## 18. Integration test (`tests/test_end_to_end.py`, written together)
- A tiny fixture `tests/fixtures/mini.csv` (about 40 records, 12 known people, including a swapped name, a nickname, a day/month-swapped DOB, a twin pair and a new-format source row).
- It runs `run_predict` against the test DB and checks: every record has exactly one entity, F1 on the fixture is above a floor (for example 0.9), the twins are not merged, and the predictions file matches the template's columns.
- Run it in CI. If this test passes, the halves fit together.

## 19. Definition of done (check before submitting)
- [ ] `git clone` into a new folder → `cp .env.example .env` → `make db load train predict` works with no manual steps
- [ ] `make test` passes, CI is green
- [ ] Predictions file for the hidden/test data is committed in the exact template format (if a test file is given)
- [ ] `/health` and `/version` work; `/version` shows the final commit SHA
- [ ] `docs/` has: architecture, data_model (schema, index table with before/after plans, partitioning, SQL vs NoSQL), api, evaluation (metrics, comparison, ablation, error analysis), runbook, limitations, and all of it matches the code
- [ ] README: approach, how to run, dev results table, schema/index rationale with links to the plans, known limitations, **who built what** (table: member → modules → main PRs)
- [ ] `AI_USAGE.md`: tools used, how you used them, and 3 concrete cases where the agent was wrong and how you caught each (a failing test, a wrong query plan, a leakage bug…)
- [ ] No secrets in the repo or its history; dependencies pinned
- [ ] Both members have substantial commits across the whole project
- [ ] Repo is public or shared with ValueHealth AI; form submitted with the link

## 20. README outline
1. One-paragraph summary + dev results (pairwise P/R/F1, blocking recall)
2. Quick start (the 4 commands)
3. Approach (diagram from section 1, one paragraph per stage)
4. Data layer summary + link to `docs/data_model.md`
5. Results table + link to `docs/evaluation.md`
6. API summary + link to `docs/api.md`
7. Handling new sources and late batches
8. Known limitations
9. Who built what
10. AI usage (link)

## 21. Where most F1 comes from (priority order if you're short on effort)
1. Blocking recall (a pair that is never generated can never be matched)
2. Correct normalisation of names and DOB across source formats
3. Name-rarity and swap features
4. Splitting risky clusters + cannot-link rules (prevents large false merges, which hurt pairwise precision a lot because pairs grow with the square of group size)
5. Tuning the threshold on cluster-level F1
6. Everything else

## 22. Risks and fallbacks
| risk | fallback |
|---|---|
| Too many candidate pairs (memory) | lower the block cap, drop the weakest key, score in chunks |
| Model underperforms the rules | ship whichever is better on validation and report both honestly |
| Giant false clusters | lower `max_size`, raise `t_strong` |
| DB issues on the judge's machine | clear error messages + runbook troubleshooting section; Docker compose for a known-good setup |
| New source has an unexpected format | add an adapter; the normaliser and the rest are unchanged |
| Test format differs from dev | `predict` reads columns through the adapter registry; integration test covers it |
