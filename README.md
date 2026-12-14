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

Full pipeline (once implemented): `make all`, or `make predict INPUT=<csv> OUTPUT=predictions/predictions.csv`.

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

## Data model, indexes and query plans
See `docs/data_model.md` (to be written).

## Known limitations
_To be written._

## Who built what
| Member | GitHub | Owns |
|---|---|---|
| Member 1 | [@Mahesh15206](https://github.com/Mahesh15206) | Data & retrieval |
| Member 2 | _add username_ | Matching & serving |

## AI usage
See `AI_USAGE.md`.
