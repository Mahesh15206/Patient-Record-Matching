# Runbook

## Set up (fresh clone)

Needs Python 3.10+, Docker (or a local PostgreSQL 16 with `pg_trgm`), Git, `make`.

```bash
cp .env.example .env          # Windows: copy .env.example .env
make setup                    # pinned dependencies + the `pm` package (editable)
make db                       # PostgreSQL 16 in Docker; sql/001-003 run on first start
make test                     # unit tests; database tests run in a throwaway schema
```

No Docker? Create a database and run the SQL files yourself, then set `DATABASE_URL` in `.env`:
```bash
psql -U postgres -c "CREATE ROLE pm LOGIN SUPERUSER PASSWORD 'pm'" -c "CREATE DATABASE pm OWNER pm"
for f in sql/0*.sql; do psql postgresql://pm:pm@localhost:5432/pm -f "$f"; done
```

## Run

| Step | Command | Output |
|---|---|---|
| Generate + split the data (seeded) | `make data` | `data/raw/generated/`, `data/splits/{dev,test,history,late_dev,late_test}/`, `data/truth/` |
| Check the split is the committed one | `make data-verify` | compares every file hash with `data/splits/manifest.json` |
| Apply schema migrations to an existing database | `make migrate` | runs `sql/0*.sql` (idempotent), e.g. `005_email.sql` |
| Load + normalise | `make load` (history + dev) or `python -m pm.pipeline load --input <folder-or-file>` | rows in `source_record` |
| Blocking quality | `make blocking-report` | `reports/blocking.json` (recall on history + dev truth, reduction ratio, per key) |
| Query-plan evidence | `make plans` | `docs/query_plans/*.md` |
| Train / predict / evaluate | `make train`, `make predict INPUT=... OUTPUT=...`, `make evaluate` | see `docs/evaluation.md` |
| API | `make serve` → http://localhost:8000/docs | |

Loading is idempotent: re-running `make load` on the same files skips records already stored. A record id that is
already stored with *different* content stops the load with a clear error and writes nothing.

## Late batch

```python
from pm import db
from pm.ingest.run import read_and_normalize
from pm.persist.incremental import link_incremental
records = read_and_normalize("data/raw/late_batch")
with db.connect() as conn:
    result = link_incremental(conn, records, scorer, model_version)   # scorer from pm.matching
```
Only the new records are blocked, scored and linked (decision per record in `result["decision"]`).

## Troubleshoot

| Symptom | Fix |
|---|---|
| `Cannot reach PostgreSQL` | `make db`; check `DATABASE_URL` in `.env`; `docker compose ps` |
| Schema changed but tables are old | `make db-reset` (wipes the database volume), or `make migrate` to add new columns/indexes in place |
| `function set_limit does not exist` / `operator does not exist: text % text` | `pg_trgm` missing: run `sql/001_extensions.sql` |
| Database tests are skipped | PostgreSQL is not running or `DATABASE_URL` is unset; unit tests still run |
| `record_id(s) already exist with different content` | a second data set reuses ids (e.g. test ids restart at 1). The loader refuses rather than silently dropping records. Load it with `namespace_ids(records, batch_id)` (predict does this) or into a fresh database (`make db-reset`) |
| A blocking or predict step hangs for minutes right after a big load | stale planner statistics; the loader runs `ANALYZE` itself, but after manual inserts run `ANALYZE source_record;` |
| `make data-verify` reports a MISMATCH | the generator or split code changed after the split was sealed; do not retrain on a new split without saying so in `DATA.md` |
| Port 5432 in use | stop the local PostgreSQL, or change the port in `docker-compose.yml` and `.env` |
| Few candidate pairs / low blocking recall on new data | check `make blocking-report` per key; inspect a sample of `data/interim/records.parquet` for fields the adapters did not map (logged as "ignoring unmapped columns") |
| `make` missing on Windows | run the command from the Makefile directly, e.g. `python -m pm.pipeline load --input data/raw` |
