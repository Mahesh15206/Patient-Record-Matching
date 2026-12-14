# Patient Record Matching

Links patient records from several source systems into one entity per person, with a review queue for uncertain cases and a PostgreSQL data layer.

> Status: project skeleton. Sections below are filled in as each part lands.

## Quick start

```bash
cp .env.example .env
make setup      # pinned dependencies + package
make db         # PostgreSQL 16 in Docker; schema and indexes load on first start
make test
```

Try the data layer on synthetic data now:
```bash
make synthetic          # ~175k records from 4 differently formatted sources, with true labels
make load DATA=data/raw/synthetic
make blocking-report    # recall of blocking against the labels
make plans              # EXPLAIN ANALYZE before/after every index
```

Full pipeline (once the matching half lands): `make all`, or `make predict INPUT=<csv> OUTPUT=predictions/predictions.csv`.

## Repository layout

| Path | Owner | Purpose |
|---|---|---|
| `src/pm/contracts.py` | both | Column contracts between the two halves |
| `src/pm/ingest`, `normalize`, `blocking`, `persist`, `sql/` | Member 1 | Data layer, normalisation, blocking, persistence |
| `src/pm/matching`, `evaluation`, `api`, `pipeline.py` | Member 2 | Features, model, clustering, evaluation, API |

## Approach
_To be written._

## Results on the dev set
_To be written._

## Data layer

PostgreSQL 16: an immutable `source_record` table (original row kept as JSONB), `entity`,
`record_entity_link` (primary key on `record_id`, so a record belongs to exactly one entity), `candidate_pair`,
`review_queue` and an `entity_history` audit trail. All writes are transactional.

- **Blocking:** 7 keys computed during normalisation, joined in SQL. On 175k synthetic records: **98.2% of true
  matching pairs found** while comparing 0.04% of all pairs (5.7M instead of 15.4B).
- **Indexes:** partial B-tree per blocking key + a `pg_trgm` GIN index for fuzzy names. Lookups go from ~50 ms
  (sequential scan) to ~0.02 ms; fuzzy name search from 288 ms to 14 ms. Plans: [`docs/query_plans`](docs/query_plans/README.md).
- **Partitioning:** hash on the main blocking key, demonstrated with partition pruning (1 of 8 partitions read).
- **Why SQL, the full schema, and the trade-offs:** [`docs/data_model.md`](docs/data_model.md). How to run and fix things: [`docs/runbook.md`](docs/runbook.md).

## Known limitations
_To be written._

## Who built what
| Member | GitHub | Owns |
|---|---|---|
| Member 1 | [@Mahesh15206](https://github.com/Mahesh15206) | Source adapters, normalisation, blocking (Python keys + SQL), PostgreSQL schema/indexes/partitioning, persistence + incremental linking, query-plan evidence, Docker/CI, `docs/data_model.md`, `docs/runbook.md` |
| Member 2 | _add username_ | Matching & serving |

## AI usage
See `AI_USAGE.md`.
