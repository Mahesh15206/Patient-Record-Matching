# Named queries

The queries the system runs most, one file each. `scripts/capture_plans.py` runs each one with
`EXPLAIN (ANALYZE, BUFFERS)` with its index dropped (inside a rolled-back transaction) and with
the index in place, and writes the plans to `docs/query_plans/`.

| File | Used by | Index |
|---|---|---|
| `lookup_bk_lastmeta_by.sql` … `lookup_bk_post_initials.sql`, `lookup_bk_email.sql` | `candidates_for_record` (API `/match`, incremental linking) | `ix_sr_bk_*` (partial B-tree) |
| `fuzzy_name.sql` | `candidates_for_record` trigram part | `ix_sr_fullname_trgm` (GIN, pg_trgm) |
| `batch_records.sql` | batch-scoped blocking | `ix_sr_batch` |
| `entity_records.sql` | `entity_records` (API `/entities/{id}`), merges | `ix_link_entity` |
| `open_reviews.sql` | `list_review` (API `/review-queue`) | `ix_review_open` (partial) |

Parameters use psycopg's `%(name)s` style.
