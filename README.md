# Patient Record Matching

**ValueHealth AI Hackathon · Track E (Patient Record Matching)** · team of two:
[@Mahesh15206](https://github.com/Mahesh15206) (Member 1: data and data layer) and
[@kadudulabhanuprakash](https://github.com/kadudulabhanuprakash) (Member 2: matching and serving)

A patient visits a clinic, a lab, a pharmacy and a hospital, and each system stores them a little differently
(`Kavya Nair`, `NAIR, Kavya`, `KAVYA NAIR`, a typo, a nickname, an old address). This repository finds which
records belong to the same person and gives every record **one entity ID**, keeps **lookalikes apart** (twins,
family members at one address, people with the same name), and sends **uncertain cases to a review queue with a
plain-English reason**. Everything is backed by a PostgreSQL data layer with constraints, indexes and query-plan
evidence, and runs from **one command**.

> No deployed URL: the service runs locally (`make serve`), see [API](#9-api).

---

## Results at a glance

| | Precision | Recall | **Pairwise F1** |
|---|---:|---:|---:|
| **Sealed test set**: rules baseline (40,004 records) | 0.6268 | 0.9536 | 0.7564 |
| **Sealed test set**: our model, LightGBM + clustering ([`predictions/predictions.csv`](predictions/predictions.csv)) | **0.9892** | **0.9779** | **0.9835** |
| Sealed test + late batch (1,549 records linked incrementally) | 0.9798 | 0.9782 | 0.9790 |
| Dev set, full evaluation (20,004 records) | 0.9989 | 0.9821 | 0.9904 |

- The test set was **split off and sealed before any modelling** (by household, fixed seed, file hashes committed);
  all training and threshold tuning used the dev set only.
- **Blocking** (candidate generation) finds **97.35%** of all true matching pairs while comparing only **0.03%** of
  possible pairs (4.1 M instead of 12.5 B).
- **Indexes** turn every candidate lookup from a ~45 ms sequential scan into a ~0.02 ms index scan on a
  198k-row table; fuzzy name search goes from 190 ms to 11 ms.

Sources: [`reports/test_metrics.json`](reports/test_metrics.json), [`reports/late_metrics.json`](reports/late_metrics.json),
[`reports/metrics.json`](reports/metrics.json), [`reports/blocking.json`](reports/blocking.json),
[`docs/query_plans/`](docs/query_plans/README.md).

---

## Contents
1. [Quick start](#1-quick-start)
2. [Workflow](#2-workflow)
3. [Data](#3-data)
4. [Approach](#4-approach)
5. [Data layer: schema, indexes, query plans](#5-data-layer)
6. [Evaluation and error analysis](#6-evaluation-and-error-analysis)
7. [Kickoff requirements: new source, new field, late batch](#7-kickoff-requirements)
8. [Production basics](#8-production-basics)
9. [API](#9-api)
10. [Repository layout and `make` targets](#10-repository-layout-and-make-targets)
11. [Known limitations](#11-known-limitations)
12. [Who built what](#12-who-built-what)
13. [AI usage](#13-ai-usage)
14. [Documentation index](#14-documentation-index)

---

## 1. Quick start

**Needs:** Python 3.10+, PostgreSQL 16+ (Docker or a local install), Git, `make`.

```bash
git clone https://github.com/Mahesh15206/Patient-Record-Matching.git
cd Patient-Record-Matching
cp .env.example .env          # Windows: copy .env.example .env
make setup                    # pinned dependencies + the `pm` package
make db                       # PostgreSQL 16 in Docker (skip if you run your own; set DATABASE_URL in .env)
```

**Everything in one command** (schema → data → sealed split → load → train on dev → predict the sealed test set → score):

```bash
make all
```

Takes about 2½ minutes. It prints the sealed-test comparison:

```
Sealed test (40004 records):
  Rules baseline : P=0.6268  R=0.9536  F1=0.7564
  LightGBM model : P=0.99..  R=0.97..  F1=0.983..
```

**Re-score the committed predictions without retraining** (what we report):

```bash
make data && make evaluate-test
```

Retraining with `make all` reproduces the result to the third decimal (e.g. F1 0.9837 vs 0.9835 committed);
LightGBM's floating-point results can differ slightly across machines, so the committed file is the one we report.

**More:**

```bash
make evaluate-late      # link the late batch incrementally and score test + late batch
make evaluate           # dev report: model comparison, ablation, threshold curve, error analysis
make blocking-report    # blocking recall per key (history + dev truth only)
make plans              # EXPLAIN ANALYZE before/after every index + partition pruning
make test               # 87 tests (database tests run in a throwaway schema)
make serve              # API on http://localhost:8000 (OpenAPI docs at /docs)
```

No Docker? Create the database once in your own PostgreSQL, then `make all`:
```bash
psql -U postgres -c "CREATE ROLE pm LOGIN SUPERUSER PASSWORD 'pm'" -c "CREATE DATABASE pm OWNER pm"
```
Troubleshooting: [`docs/runbook.md`](docs/runbook.md).

---

## 2. Workflow

```
 make data                         make load                     make train            make predict / evaluate-test
┌─────────────────────────┐   ┌───────────────────────────┐   ┌──────────────────┐   ┌────────────────────────────┐
│ generate 198k records   │   │ adapters → normalise →    │   │ dev only:        │   │ sealed test:               │
│ (5 sources + late batch)│──▶│ 8 blocking keys → COPY    │──▶│ features →       │──▶│ load (namespaced ids) →    │
│ split by household:     │   │ into PostgreSQL           │   │ rules / logistic │   │ SQL blocking → score →     │
│ dev / SEALED test /     │   │ (history + dev, no labels)│   │ / LightGBM →     │   │ cluster → review queue →   │
│ history + manifest      │   └───────────────────────────┘   │ tune thresholds  │   │ persist → predictions.csv  │
└─────────────────────────┘                                   └──────────────────┘   │ → score vs truth + baseline│
                                                                                     └────────────────────────────┘
 make evaluate-late: late batch → link_incremental (indexed lookups, new records only) → score test + late
 make serve:         /match · /entities/{id} · /review-queue · /review-queue/{id}/resolve · /health · /version
```

| Stage | Command | Code | Output |
|---|---|---|---|
| Generate data | `make data` | `scripts/make_synthetic.py` | `data/raw/generated/` (5 sources, late batch, `truth.csv`) |
| Seal the split | `make data` / `make data-verify` | `scripts/split_data.py` | `data/splits/{dev,test,history,late_dev,late_test}/`, `data/truth/`, [`data/splits/manifest.json`](data/splits/manifest.json) |
| Schema | `make migrate` | `sql/001`–`003`, `sql/005_email.sql` | tables, constraints, 12 indexes |
| Read + normalise + load | `make load` | `src/pm/ingest/`, `src/pm/normalize/` | `source_record` (~158k rows) |
| Blocking | inside train / predict | `src/pm/blocking/candidates.py` | `candidate_pair` |
| Train (dev only) | `make train` | `src/pm/matching/train.py`, `features.py` | `models/` (git-ignored), `reports/metrics.json` |
| Predict (sealed test) | `make predict` | `src/pm/pipeline.py`, `matching/score.py`, `cluster.py`, `persist/links.py` | `predictions/predictions.csv`, entities, review queue |
| Score | `make evaluate-test` | `src/pm/evaluation/` | `reports/test_metrics.json` |
| Late batch | `make evaluate-late` | `src/pm/persist/incremental.py` | `reports/late_metrics.json` |

---

## 3. Data

All data is **synthetic and seeded**; no real person is used. Full description: **[`DATA.md`](DATA.md)**.

| Set | Records | People | Used for |
|---|---:|---:|---|
| dev | 20,004 | 5,255 | training, tuning, error analysis |
| **sealed test** | **40,004** | **10,527** | final evaluation only |
| history | 137,924 | 36,220 | data-layer evidence; never fitted on |
| late batch | 3,379 | | incremental linking (1,549 in the test split) |

**Five sources, five formats:** clinic CSV (`first/middle/last`, `1990-04-03`), lab CSV (`NAIR, Kavya`,
`03/04/1990`), pharmacy CSV (`Kavya Nair`, `04-03-1990`, abbreviated streets), insurer CSV (UPPERCASE, `03 Apr 1990`,
gender `1/2`), hospital **nested JSON** with ISO date-times and an **extra `email` field**.

**Realistic noise:** typos (12% per name), nicknames, initials only, swapped first/last names, day/month swapped in
dates, wrong birth year, missing fields, sparse walk-in records, people who **moved house** or **changed phone**, and
hard lookalikes: **twins** (same surname, DOB, address, phone; half share a first initial), **families** at one
address (some sons share the father's name), and **namesakes** (same name and birth year, unrelated).

**Sealed split** ([`scripts/split_data.py`](scripts/split_data.py), seed `20261215`): by **household**, so no person
and no twin pair is split between dev and test. Truth lives only in `data/truth/`; source files carry no labels.
`data/splits/manifest.json` stores the SHA-256 of every file, and `make data-verify` proves the test set is the
one we evaluated on. Dev also has [known matching / non-matching pairs](DATA.md#ground-truth)
(34,866 matching, 38,648 same-household non-matching, 34,848 random non-matching).

---

## 4. Approach

### 4.1 Read and normalise (Member 1): `src/pm/ingest/`, `src/pm/normalize/`
- **Adapters** map any column naming to common fields through an alias table (`Given-Name`, `SURNAME`, `D.O.B`,
  `patient.name.given` …); nested JSON is flattened; CSV, JSON lines, Excel and Parquet are read. A new source is one
  alias entry, not new code. Empty, broken or unsupported files fail with a clear message.
- **Normalisation:** names (accents, titles, `LAST, First`, initials), nickname → formal name (`bill` → `william`),
  phonetic codes (metaphone), dates in mixed formats with day-first/month-first inferred **per source**, phones
  (country code, junk numbers), addresses (abbreviations, postcode), member number, email.

### 4.2 Blocking: which pairs to compare (Member 1): `src/pm/blocking/`
Comparing every pair of 198k records is 20 billion comparisons. Instead each record gets **8 blocking keys**; two records
become a candidate pair if they share **any** key. The keys are stored as indexed columns and joined in SQL.

| Key | Built from | Catches |
|---|---|---|
| `bk_lastmeta_by` | surname sound + birth year | surname spelling variants |
| `bk_firstmeta_md` | first-name sound + birth day/month | surname change, wrong birth year |
| `bk_phone` | last 7 phone digits | everything else differs |
| `bk_names` | sorted sounds of first + last | swapped names, nicknames, missing DOB |
| `bk_dob_initials` | DOB (day/month-swap safe) + initials | typos in both names |
| `bk_member` | partial insurance number | names and DOB both noisy |
| `bk_post_initials` | postcode + initials | name typos + wrong birth year |
| `bk_email` | email (hospital source) | duplicates in the 5th source |

**Measured:** recall 97.35% on history + dev; every key finds true pairs that no other key finds. The key set came
from measuring misses: a first design reached 90.7%; the missed pairs showed swaps with nicknames and off-by-one birth
years, and three redesigned keys fixed it ([details](docs/data_model.md#blocking-keys)).

### 4.3 Pair scoring (Member 2): `src/pm/matching/features.py`, `train.py`, `score.py`
- **Features per pair:** Jaro-Winkler / Levenshtein / token-set similarity of names, nickname and phonetic matches,
  swapped-name flags, **name rarity** (`-log(frequency)`: a match on a rare surname is stronger evidence than on a
  common one), DOB exact / day-month swap / year difference, phone, address, postcode, member number, email, gender,
  same-source flag, and how many blocking keys matched.
- **Models:** a hand-weighted **rules baseline**, **logistic regression** and **LightGBM**, trained on dev with
  **entity-grouped** validation so no person appears on both sides of a split. LightGBM is used for predictions.
- **Thresholds** (`t_link`, `t_low`, `t_strong`, max cluster size) are tuned on dev for **pairwise F1 after clustering**
  and saved with the model.

### 4.4 Grouping into entities (Member 2): `src/pm/matching/cluster.py`
Pair decisions can contradict each other (A=B, B=C, A≠C). Records are grouped by connected components over pairs above
`t_link`; **risky components** (too large, a weak internal link, or a contradicting low-scored pair) are re-split with
average-linkage clustering, and **cannot-link rules** keep apart records with conflicting gender + different first
name, or clearly different DOB + different first name. This is what keeps twins and namesakes apart.

### 4.5 Review queue (Member 2 + Member 1)
Pairs in the uncertain band and pairs cut by the rules go to `review_queue` with a **reason built from the model's
feature contributions**, e.g. *"DOB and phone match; last name differs (JW 0.71); different sources"*. A reviewer
accepting an item merges the two entities (with history); rejecting keeps them apart.

### 4.6 Saving results (Member 1): `src/pm/persist/`
Entities, links, scores, review items and an audit trail are written **in one transaction**. The database itself
enforces *one entity per record*. Merge and unmerge are atomic and recorded in `entity_history`.

### 4.7 Late batch (Member 1): `src/pm/persist/incremental.py`
New records are linked **without recomputing anything**: indexed lookups for the new records only, scored, then
*join an existing entity*, *start a new one*, or *go to review*. Existing entities are **never merged automatically**:
measured on the test set + late batch, auto-merging gave F1 0.970 (precision 0.962); review instead gives **0.979**.

---

## 5. Data layer

Full rationale: **[`docs/data_model.md`](docs/data_model.md)**.

**Why PostgreSQL (SQL, not NoSQL).** The system needs equality self-joins on blocking keys, fast single-record
lookups, fuzzy text search, *one entity per record* enforced by the database, and merges that are all-or-nothing.
PostgreSQL does all of these natively (B-tree and `pg_trgm` GIN indexes, keys and constraints, transactions). A
document store adds nothing: the records have a fixed shape, and the original row is still kept as `JSONB`.

**Schema** ([`sql/002_schema.sql`](sql/002_schema.sql)):

| Table | Holds | Key constraints |
|---|---|---|
| `source_record` | every input record, original row (`raw` JSONB), normalised fields, 8 blocking keys, `batch_id` | PK `record_id`; CHECKs on DOB range, gender, phone, member number, email; insert-only |
| `entity` | one row per person | retired (not deleted) when merged away |
| `record_entity_link` | which entity each record belongs to, confidence, method, model version | **PK `record_id` = one entity per record** |
| `candidate_pair` | blocked pairs and their score | `record_id_l < record_id_r` |
| `review_queue` | uncertain pairs with reason and status | unique pair; resolved items never reopened |
| `entity_history` | every create / merge / unmerge / relink | written in the same transaction |

**Indexes, each backed by `EXPLAIN (ANALYZE, BUFFERS)` before and after** on 197,932 rows
([all plans](docs/query_plans/README.md)):

| Index | Query it serves | Before → after |
|---|---|---|
| 8 partial B-trees `ix_sr_bk_*` | candidate lookup per blocking key (`/match`, late batch) | 41–49 ms parallel seq scan → 0.01–0.03 ms index scan |
| `ix_sr_fullname_trgm` (GIN, `pg_trgm`) | fuzzy name search | 190 ms → 11 ms |
| `ix_sr_batch` | records of one load batch | 42 ms → 6 ms |
| `ix_link_entity` | all records of an entity | 2.9 ms → 0.01 ms |
| `ix_review_open` (partial) | oldest open review items | 1.3 ms → 0.02 ms |

Partial indexes (`WHERE key IS NOT NULL`) stay small because many keys are missing. The loader runs `ANALYZE` after
every load: without it, a batch-blocking query planned on stale statistics ran for over 10 minutes.

**Partitioning** (demonstrated on a copy, [plan](docs/query_plans/partitioning.md)): hash partitioning on the main
blocking key reads **1 of 8 partitions** for a lookup on that key (pruning) but all 8 for any other key. Not applied
to the main table, because at ~200k rows the partial indexes already answer in under 0.05 ms; it is the growth path.

---

## 6. Evaluation and error analysis

Full report: **[`docs/evaluation.md`](docs/evaluation.md)**.

**Model comparison** (dev, entity-grouped validation fold):

| Model | PR-AUC | Precision | Recall | Pairwise F1 |
|---|---:|---:|---:|---:|
| Rules baseline | 0.9753 | 0.8902 | 0.9579 | 0.9228 |
| Logistic regression | 0.9987 | 0.9970 | 0.9704 | 0.9835 |
| **LightGBM** | **0.9996** | 0.9970 | 0.9711 | **0.9839** |

The evaluation report also contains an **ablation** (name rarity, swap features, component splitting, cannot-link
rules), a **threshold curve** for `t_link` with review-queue size, **feature importance**, and the **review queue**
analysis. Plots: [`reports/threshold_curve.svg`](reports/threshold_curve.svg),
[`reports/feature_importance.svg`](reports/feature_importance.svg).

**Error analysis** (dev, full evaluation): 37 false merges, 624 missed links.
- **False merges** are mostly **same-household lookalikes** (27 of 37: twins and family members). The field that
  disagrees most often is the first name.
- **Missed links** are mostly records whose **first or last name is heavily altered** (initial only, typo + swap),
  often in sparse records with no DOB or phone; 2.65% of true pairs are never generated by blocking.
- Broken down by source pair and by disagreeing field, with examples, in [`docs/evaluation.md`](docs/evaluation.md#7-error-analysis).

---

## 7. Kickoff requirements

| Requirement | How it is met |
|---|---|
| **A fifth source with a different format and one extra field** | Hospital source: nested JSON lines, ISO date-times, extra `email`. Read by the same adapters (JSON flattening + aliases); `email_exact` is a model feature and `bk_email` a blocking key. |
| **A data-layer change: a new field / query pattern, without a rewrite** | [`sql/005_email.sql`](sql/005_email.sql): `ADD COLUMN IF NOT EXISTS` ×2, a CHECK constraint and one partial index; no existing table, column or index changed. Plan for the new query: 47 ms → 0.01 ms. `make migrate` applies it to an existing database. |
| **A late batch linked incrementally, then re-evaluated** | 1,549 late test records linked by `link_incremental` against stored entities only: F1 0.9790 on test + late (`make evaluate-late`). |

---

## 8. Production basics

| | Where |
|---|---|
| Pinned dependencies | [`requirements.txt`](requirements.txt) (every package `==` a version) |
| No secrets committed | [`.env.example`](.env.example) only; `.env` is git-ignored |
| Automated tests | **87 tests** (`make test`): normalisation, adapters, split rules, blocking (SQL = in-memory), loader, persistence and rollback, incremental linking, features, clustering, metrics, pipeline, API, end-to-end. Database tests run in a throwaway schema. |
| CI | [`.github/workflows/ci.yml`](.github/workflows/ci.yml): PostgreSQL 16 service, schema, `ruff check`, `pytest` on every push and PR |
| Health and version | `GET /health` (database + model loaded), `GET /version` (git commit + model version) |
| Reproducibility | seeded generator and split, `make data-verify` hash check, models versioned by date + commit |
| Runbook | [`docs/runbook.md`](docs/runbook.md): setup, every command, troubleshooting |

---

## 9. API

`make serve` → http://localhost:8000 · interactive docs at `/docs` · reference: **[`docs/api.md`](docs/api.md)**

| Method | Path | Does |
|---|---|---|
| GET | `/health` | database ping + model loaded (`503` if not) |
| GET | `/version` | commit SHA, model version, trained-at |
| POST | `/match` | one patient record in → likely matches with probability, entity ID, blocking keys and reason |
| GET | `/entities/{entity_id}` | all records linked to an entity |
| GET | `/review-queue?status=open&limit=50` | uncertain pairs waiting for a person |
| POST | `/review-queue/{review_id}/resolve` | accept (merges the entities, with history) or reject |

```bash
curl -X POST localhost:8000/match -H "content-type: application/json" \
     -d '{"first_name":"Kavya","last_name":"Nair","dob":"2001-07-09","phone":"9845012345"}'
```
Invalid input (e.g. a malformed date) returns `422` with a clear message, not a crash.

---

## 10. Repository layout and `make` targets

```
├── DATA.md · AI_USAGE.md · README.md · Makefile · requirements.txt · .env.example · Dockerfile · docker-compose.yml
├── config/settings.yaml          tunables (block size cap, thresholds); no secrets
├── scripts/                      make_synthetic.py · split_data.py · capture_plans.py              (Member 1)
├── sql/                          001 extensions · 002 schema · 003 indexes · 005 email migration
│   ├── optional/004_partitioning.sql · queries/ (one file per indexed query)                     (Member 1)
├── src/pm/
│   ├── contracts.py              column contracts between the two halves                         (both)
│   ├── ingest/ normalize/ blocking/ persist/ db.py                                               (Member 1)
│   └── matching/ evaluation/ api/ pipeline.py                                                    (Member 2)
├── tests/                        87 tests
├── data/splits/manifest.json     seed + SHA-256 of every split file (data itself is regenerated)
├── predictions/predictions.csv   sealed-test predictions: record_id, entity_id, confidence
├── reports/                      metrics, test/late metrics, blocking report, plots
└── docs/                         architecture · data_model · api · evaluation · runbook · limitations · query_plans/
```

| Target | Does |
|---|---|
| `make setup` | install pinned dependencies and the package |
| `make db` / `make db-reset` | start (or wipe and restart) PostgreSQL 16 in Docker |
| `make migrate` | apply every `sql/0*.sql` (idempotent) |
| `make data` / `make data-verify` | generate + split the data / check it against the committed manifest |
| `make load` | load history + dev into PostgreSQL |
| `make train` / `make predict` | train on dev / predict the sealed test set |
| `make evaluate-test` / `make evaluate-late` / `make evaluate` | score the sealed test / the late batch / the dev report |
| `make blocking-report` / `make plans` | blocking recall / query plans |
| `make test` / `make lint` / `make serve` | tests / ruff / API |
| **`make all`** | migrate → data → data-verify → load → train → predict → evaluate-test |

---

## 11. Known limitations

Full list: **[`docs/limitations.md`](docs/limitations.md)**.
- **Synthetic data only.** Real registries have noise we did not generate (transliteration variants, errors that
  cluster in one source, shared family contact details), so real-world accuracy will be lower.
- **2.65% of true pairs are never generated by blocking** (mostly sparse, misspelt records) and cannot be recovered.
- **Lookalikes** (same-sex twins or a son with his father's name, sharing surname, DOB, address and phone) cause
  most false merges; uncertain ones go to review, but some are linked automatically.
- **Single PostgreSQL node**; partitioning is demonstrated, not applied. The API has no authentication (local use).

---

## 12. Who built what

We split the work by **ownership**: each member owns one half of the system end to end, including its code, tests,
data-layer parts and documentation. The two halves meet in [`src/pm/contracts.py`](src/pm/contracts.py) (agreed column
names and function signatures), which let us work in parallel and join without rework. Each member committed from
their own GitHub account throughout the hackathon, and every pull request was run end to end by the other member
before merging.

### Member 1: Mahesh ([@Mahesh15206](https://github.com/Mahesh15206)): data, data layer, retrieval

| Area | What I built | Files |
|---|---|---|
| Project setup | Repo skeleton, shared contracts, config, Makefile, Docker Compose, CI workflow | `src/pm/contracts.py`, `Makefile`, `docker-compose.yml`, `.github/workflows/ci.yml` |
| Synthetic data | Seeded generator: 198k records, 5 source formats, households with twins/families/namesakes, old addresses, sparse records, late batch, separate truth | `scripts/make_synthetic.py` |
| **Sealed split** | Household-level dev / test / history split with seed, known dev pairs, SHA-256 manifest and verify mode, **committed before any modelling** | `scripts/split_data.py`, `data/splits/manifest.json` |
| Ingestion | Alias-based adapters for any column naming, nested JSON, Excel; clear errors for bad files | `src/pm/ingest/adapters.py` |
| Normalisation | Names, nicknames, phonetics, multi-format DOB with per-source day/month inference, phone, address, email | `src/pm/normalize/` |
| Blocking | 8 keys designed by measuring missed pairs (90.7% → 97.35% recall), SQL blocking with block-size cap, single-record retrieval with trigram search, blocking report | `src/pm/blocking/` |
| Database | Schema and constraints, 12 indexes, `email` migration, partitioning demo, named queries | `sql/` |
| Loading | `COPY` loader, safe re-runs, **record-ID collision guard** + namespacing helpers, `ANALYZE` after load | `src/pm/ingest/load.py` |
| Persistence | Transactional saving of entities/links/scores/review items, merge, unmerge, review resolution, audit history | `src/pm/persist/links.py` |
| Incremental linking | Late-batch linking without recomputation; review instead of auto-merge (F1 0.970 → 0.979) | `src/pm/persist/incremental.py` |
| Evidence and docs | Before/after query plans on 198k rows, `DATA.md`, data model, runbook, limitations | `scripts/capture_plans.py`, `docs/query_plans/`, `DATA.md`, `docs/data_model.md`, `docs/runbook.md`, `docs/limitations.md` |
| Review of Member 2's PRs | Ran each PR end to end on PostgreSQL; found the test-ID collision (F1 = 0 → 0.992 after the fix), unused tuned thresholds and the late-batch auto-merge problem | PRs #1, #8, #9, #10 |
| Tests | Normalisation, adapters, split rules, SQL blocking, loader, persistence/rollback, incremental linking | `tests/test_normalize.py`, `test_adapters.py`, `test_data_split.py`, `test_blocking.py`, `test_load.py`, `test_persist.py` |

### Member 2: Bhanu Prakash ([@kadudulabhanuprakash](https://github.com/kadudulabhanuprakash)): matching, evaluation, serving

| Area | What I built | Files |
|---|---|---|
| Pair features | String similarities, nickname/phonetic/swap flags, name rarity, DOB/phone/address/member/email signals, pre-parsed per record for speed | `src/pm/matching/features.py` |
| Models | Rules baseline, logistic regression, LightGBM with entity-grouped validation; early stopping on log-loss; threshold tuning on dev | `src/pm/matching/train.py`, `score.py` |
| Clustering | Connected components, risky-component and contradiction-aware splitting, cannot-link rules for lookalikes | `src/pm/matching/cluster.py` |
| Review reasons | Plain-English reasons from LightGBM feature contributions | `src/pm/matching/review.py` |
| Evaluation | Pairwise P/R/F1, PR-AUC, blocking recall, ablation, threshold curve, error analysis by source and field, review-queue metrics, SVG plots, `evaluate-test` and `evaluate-late` | `src/pm/evaluation/`, `reports/` |
| Pipeline | `train`, `predict` (with ID namespacing and tuned thresholds), `evaluate*` commands wiring both halves | `src/pm/pipeline.py` |
| API | FastAPI service: `/health`, `/version`, `/match`, `/entities`, `/review-queue`, resolve; input validation; original IDs in responses | `src/pm/api/app.py` |
| Results | Sealed-test predictions file and metrics, late-batch evaluation | `predictions/predictions.csv`, `reports/test_metrics.json`, `reports/late_metrics.json` |
| Docs | Architecture, API reference, evaluation report | `docs/architecture.md`, `docs/api.md`, `docs/evaluation.md` |
| Tests | Features, clustering, metrics, training and review, pipeline, API, end-to-end with PostgreSQL | `tests/test_features.py`, `test_cluster.py`, `test_metrics.py`, `test_train_and_review.py`, `test_pipeline_m2.py`, `test_api.py`, `test_end_to_end.py` |

**Shared:** `src/pm/contracts.py`, `config/settings.yaml`, this README, `AI_USAGE.md`.
Full history: [commits on `main`](https://github.com/Mahesh15206/Patient-Record-Matching/commits/main).

---

## 13. AI usage

Both members used AI coding agents (Member 1: Claude; Member 2: Antigravity) to plan, write and review code. Every
change was checked by running it: tests, lint, PostgreSQL CI, query plans and metrics on real runs. **[`AI_USAGE.md`](AI_USAGE.md)**
describes how we worked with the agents and 9 concrete cases where the agent was wrong and how we caught each one, for example:
- the first blocking keys missed 9% of true matches (caught by measuring recall per key and inspecting missed pairs);
- the loader silently dropped test records that reused dev IDs, giving **F1 = 0** (caught by an end-to-end test);
- a prediction run hung for 10 minutes on a stale query plan (caught with `pg_stat_activity` and `EXPLAIN`);
- LightGBM early stopping halted at the first tree, giving F1 = 0 (caught by a pipeline test);
- `/match` returned internal namespaced IDs (caught by inspecting API output).

---

## 14. Documentation index

| Document | Contents |
|---|---|
| [`DATA.md`](DATA.md) | generation method and licence, size, sources and fields, noise, known gaps, how the sealed test set was split |
| [`docs/architecture.md`](docs/architecture.md) | components and data flow |
| [`docs/data_model.md`](docs/data_model.md) | why PostgreSQL, schema, blocking keys, indexes, partitioning, adapting to change |
| [`docs/query_plans/`](docs/query_plans/README.md) | `EXPLAIN ANALYZE` before/after for every index, partition pruning |
| [`docs/api.md`](docs/api.md) | endpoints with request and response examples |
| [`docs/evaluation.md`](docs/evaluation.md) | model comparison, sealed test, late batch, ablation, threshold curve, feature importance, error analysis, review queue |
| [`docs/runbook.md`](docs/runbook.md) | setup, every command, troubleshooting |
| [`docs/limitations.md`](docs/limitations.md) | known limitations |
| [`AI_USAGE.md`](AI_USAGE.md) | AI tools, how we worked with them, and where they were wrong |
