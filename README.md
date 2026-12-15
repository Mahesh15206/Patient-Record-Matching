# Patient Record Matching

Links patient records from several source systems into one entity per person, with a review queue for uncertain cases and a PostgreSQL data layer.

## Quick start

```bash
cp .env.example .env
make setup      # pinned dependencies + package
make db         # PostgreSQL 16 in Docker; schema and indexes load on first start
make test
```

Try the data layer on synthetic data now:
```bash
make data              # ~198k synthetic records, 5 sources + late batch, sealed dev/test split (see DATA.md)
make load               # history + dev into PostgreSQL (no labels)
make blocking-report    # recall of blocking against the labels
make plans              # EXPLAIN ANALYZE before/after every index
```

**Full pipeline in one command** (after PostgreSQL is running: `make db` with Docker, or your own PostgreSQL 16+ with `DATABASE_URL` in `.env`):

```bash
make all    # migrate -> data (generate + sealed split) -> data-verify -> load -> train (dev only) -> predict (sealed test) -> evaluate-test
```

Then optionally `make evaluate-late` (late batch, incremental linking), `make evaluate` (dev report) and `make plans` (query plans).

To re-score the **committed** `predictions/predictions.csv` without retraining: `make data && make evaluate-test`.
Retraining with `make all` reproduces the result to the third decimal (e.g. F1 0.9837 vs 0.9835 committed);
LightGBM's floating-point results can differ slightly across machines, so the committed file is the one we report.

## Repository layout

| Path | Owner | Purpose |
|---|---|---|
| `src/pm/contracts.py` | both | Column contracts between the two halves |
| `src/pm/ingest`, `normalize`, `blocking`, `persist`, `sql/` | Member 1 | Data layer, normalisation, blocking, persistence |
| `src/pm/matching`, `evaluation`, `api`, `pipeline.py` | Member 2 | Features, model, clustering, evaluation, API |

## Approach
1. **Ingest & blocking (Member 1):** Source adapters normalize heterogeneous schemas, clean names/DOBs/phones/addresses, compute 8 blocking keys, load `source_record` via `COPY`, and generate candidate pairs in indexed SQL.
2. **Pairwise scoring (Member 2):** `build_features` computes string similarities (Jaro-Winkler, Levenshtein, token-set), nickname/phonetic/swap flags, corpus name rarity (`-log(freq)`), and DOB/phone/address/member/email signals. Models (`rules`, `logistic`, `lightgbm`) are trained with entity-grouped validation (`GroupKFold` / `GroupShuffleSplit`) so no patient leaks across splits.
3. **Clustering & review (Member 2):** Connected components over `prob >= t_link` are checked with hard cannot-link guardrails (gender conflict + different first name; >1-digit DOB diff + different first name) and risky components are re-split with average-linkage agglomerative clustering. Uncertain and cut pairs go to `review_queue` with plain-English reasons (`pred_contrib`).
4. **Persistence & serving:** Assignments, scores, review items, and `entity_history` persist in one PostgreSQL transaction; `link_incremental` links late batches without recomputing history. FastAPI serves `/health`, `/version`, `/match`, `/entities/{id}`, `/review-queue`, and `/review-queue/{review_id}/resolve`. See [`docs/architecture.md`](docs/architecture.md) and [`docs/api.md`](docs/api.md).

## Results

All training and threshold tuning used **dev only** (`data/splits/dev`, `data/truth/dev_truth.csv`); the `40,004`-record test split (`data/splits/test`) was sealed by [`scripts/split_data.py`](scripts/split_data.py) (seed `20261215`) before modelling.

### Dev set (`20,004` records, `5,255` entities — `reports/metrics.json`)

| Model / Stage | Pair PR-AUC | Precision | Recall | Pairwise F1 |
|---|---:|---:|---:|---:|
| Rules baseline (val fold) | 0.9753 | 0.8902 | 0.9579 | 0.9228 |
| Logistic regression (val fold) | 0.9987 | 0.9970 | 0.9704 | 0.9835 |
| LightGBM (val fold) | 0.9996 | 0.9970 | 0.9711 | **0.9839** |
| LightGBM (full dev evaluation) | 0.9999 | 0.9989 | 0.9821 | **0.9904** |

### Sealed test (`40,004` records — `reports/test_metrics.json`, `predictions/predictions.csv`)

| Model | Precision | Recall | Pairwise F1 |
|---|---:|---:|---:|
| Rules baseline | 0.6268 | 0.9536 | 0.7564 |
| LightGBM | 0.9892 | 0.9779 | **0.9835** |

### Sealed test + late batch (`1,549` late records, `41,553` total — `reports/late_metrics.json`)

| Scope | Precision | Recall | Pairwise F1 |
|---|---:|---:|---:|
| Test only after late batch | 0.9892 | 0.9779 | 0.9835 |
| Test + late batch (`link_incremental`) | 0.9798 | 0.9782 | **0.9790** |

Late-batch decision counts (`1,549` records): `new_entity = 862`, `joined_existing = 548`, `joined_existing_review = 139`. The incremental linker sends multi-entity matches to `review_queue` instead of auto-merging existing entities (see [`docs/data_model.md`](docs/data_model.md)).

### How to reproduce

```bash
make data data-verify migrate load train predict evaluate-test evaluate-late
```

Details, ablation, threshold curve, and error analysis: [`docs/evaluation.md`](docs/evaluation.md).

## Data layer

PostgreSQL 16: an immutable `source_record` table (original row kept as JSONB), `entity`,
`record_entity_link` (primary key on `record_id`, so a record belongs to exactly one entity), `candidate_pair`,
`review_queue` and an `entity_history` audit trail. All writes are transactional.

- **Data:** ~198k synthetic records from 5 differently formatted sources, with twins, families, namesakes, old
  addresses and sparse records; split by household into dev (20k), **sealed test (40k)** and history, with a seed
  and a committed manifest of file hashes. Details: [`DATA.md`](DATA.md).
- **Blocking:** 8 keys computed during normalisation, joined in SQL. On history + dev (158k records): **97.35% of
  true matching pairs found** while comparing 0.03% of all pairs (4.1M instead of 12.5B).
- **Indexes:** partial B-tree per blocking key + a `pg_trgm` GIN index for fuzzy names. Lookups go from ~50 ms
  (sequential scan) to ~0.02 ms; fuzzy name search from 190 ms to 11 ms. Plans: [`docs/query_plans`](docs/query_plans/README.md).
- **Partitioning:** hash on the main blocking key, demonstrated with partition pruning (1 of 8 partitions read).
- **Why SQL, the full schema, and the trade-offs:** [`docs/data_model.md`](docs/data_model.md). How to run and fix things: [`docs/runbook.md`](docs/runbook.md).

## Known limitations

Full list: [`docs/limitations.md`](docs/limitations.md).

- Records missed by all 8 blocking keys (2.65% of true pairs on history + dev) cannot be recovered by the pair classifier.
- Same-sex twins or family members sharing a surname, DOB, phone, and address with missing `member_no_partial` remain ambiguous without additional identifiers.
- Single-node PostgreSQL is assumed; horizontal sharding is not configured, though hash partitioning (`sql/optional/004_partitioning.sql`) supports scaling on one node.

## Who built what
| Member | GitHub | Owns |
|---|---|---|
| Member 1 | [@Mahesh15206](https://github.com/Mahesh15206) | Source adapters, normalisation, blocking (Python keys + SQL), PostgreSQL schema/indexes/partitioning, persistence + incremental linking, query-plan evidence, Docker/CI, `docs/data_model.md`, `docs/runbook.md` |
| Member 2 | [@kadudulabhanuprakash](https://github.com/kadudulabhanuprakash) | Pair features & name rarity, entity-grouped training (`rules`/`logistic`/`lightgbm`), clustering + cannot-link + review reasons, evaluation/ablation/error analysis, FastAPI service, pipeline wiring, `docs/architecture.md`, `docs/api.md`, `docs/evaluation.md` |

## AI usage
See `AI_USAGE.md`.
