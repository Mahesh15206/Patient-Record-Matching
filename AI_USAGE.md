# AI usage

## Tools used
- Member 1: Claude (planning, code generation, review), run against a local PostgreSQL with tests after every step.
- Member 2: Antigravity coding agent (pair features, LightGBM pipeline, clustering, FastAPI, evaluation, tests), verified locally with `pytest`, `ruff`, synthetic benchmarks, and GitHub Actions PostgreSQL CI.

## Where the agent was wrong and how we caught it

### Member 1 (data layer)
1. **Blocking keys missed 9% of true matches.** The agent's first set of keys looked reasonable but reached only
   90.7% recall on labelled data. We measured recall per key, printed the missed pairs, and saw two patterns
   (swapped names with a nickname or typo; birth year off by one). We replaced three keys with year-free,
   swap- and nickname-tolerant versions: 98.2% (97.35% on the final, harder data).
2. **Wrong claim in the docs about the query plan.** The agent wrote that the full-table candidate join uses
   hash joins and not the blocking indexes. We ran `EXPLAIN` on the actual query: it uses an index-only scan
   and an index scan on `ix_sr_bk_phone`. The doc was corrected to match the plan.
3. **Plan script reported "9 of 8 partitions scanned".** The impossible number exposed a regex that counted
   PostgreSQL's table aliases as extra partitions. Fixed to count only the table after `Scan ... on`.
4. **Test data hit its own junk filter.** The phone number used in tests (9876543210) was on the agent's list of
   junk numbers, so the test failed; we changed the fixture, keeping the junk filter.
5. **Synthetic generator crashed on 29 February** when shifting a birth year; found on the first full run.
6. **Loader silently dropped test records that reused dev ids.** The agent made re-loading idempotent by skipping
   existing `record_id`s. Reviewing PR #1 end to end, we predicted on a test file whose ids restart at 1: 0 records
   loaded, 0 candidate pairs, F1 = 0.0. The loader now compares content and fails loudly on a real collision
   (`tests/test_load.py`), and offers `namespace_ids` / `strip_namespace`; with namespaced ids the same test set scores F1 0.992.
7. **Labels were written into the source files.** The agent's first generator put `true_entity_id` in every source
   CSV. Reading the Track E brief (truth must be a separate file used only for evaluation) showed this was a
   leakage risk: any code reading a source folder could see the answer. The generator now writes a separate
   `truth.csv`, a test checks the source files contain no entity ids, and `make blocking-report` refuses to read
   the sealed test truth.
8. **The data was too easy.** After the first full run on the new data, the model had precision 1.0 on dev: no
   lookalike was ever merged by mistake. Inspecting the generator showed twins always had unrelated first names
   and namesakes never shared a birth year. We made half the twins share a first initial, some sons share the
   father's name, namesakes share the birth year, and 4% of records sparse. Precision dropped below 1.0 and the
   model now makes real, analysable mistakes (dev: rules F1 0.961, LightGBM 0.987; sealed test LightGBM 0.980).
9. **Predict hung for over 10 minutes after loading the 40k test records.** The agent suspected the model;
   `pg_stat_activity` showed a single blocking `INSERT` running, and `EXPLAIN` with fresh statistics showed a
   good plan: the query had been planned with stale statistics just before autovacuum's ANALYZE ran. The loader
   now runs `ANALYZE` in the same transaction; predict takes ~1 minute.
10. **Incremental linking merged existing patients too eagerly.** The agent's design auto-merged two existing
    entities when one late record matched both above `t_strong`. Reviewing PR #10's `make evaluate-late`, precision
    fell from 0.991 (test) to 0.962 (test + late batch): 67 automatic merges. Re-running with merging disabled gave
    F1 0.979 vs 0.970 at the same recall, so those were mostly lookalikes. Such cases now go to the review queue;
    `tests/test_persist.py` checks the two entities stay apart until a reviewer accepts the merge.

### Member 2 (matching & serving)
1. **LightGBM early stopping on `average_precision` halted at tree #1 (F1 = 0.0).** On a small entity-grouped validation split, ranking AP hit `1.0` on the very first tree, so early stopping stopped before probabilities separated above `t_link = 0.65` (all scores stayed in `0.52–0.58`). Caught by `test_pipeline_m2.py`; fixed by monitoring `binary_logloss` during early stopping (`src/pm/matching/train.py`).
2. **Assumed wrong `candidates_for_record` schema and used `_idx` in `itertuples()`.** The initial `/match` handler expected `[record_id_l, record_id_r, matched_keys]` instead of Member 1's `[record_id, matched_keys]` and passed `_idx` through `itertuples()`, which drops leading-underscore namedtuple fields. Caught by `test_api.py` and contract inspection; fixed with `_to_candidate_pairs` and `src_idx` (`src/pm/api/app.py`).
3. **Repeated per-pair date parsing and un-filtered clustering loops.** `build_features` and `cluster` initially parsed `dob` and `record_date` on every candidate pair instead of once per record, and ran `cannot-link` checks on pairs below `t_link`. Profiling a 10k-pair batch exposed the overhead; pre-parsing once per record and pre-filtering below `min(t_low, t_link)` cut 10k-pair feature build time to `0.356s`.
4. **All-NaN column warnings in logistic baseline and SVG lint failures.** When an optional column (`record_date_gap_days`) was completely missing on small fixtures, `SimpleImputer` warned and skipped it; multi-line SVG strings triggered Ruff `ISC004`. Caught by `pytest` and `ruff check`; fixed with median/zero pre-fill and parenthesized string literals.
5. **`/match` returned internal load namespaces on test records.** `run_predict` prefixes incoming test `record_id`s with `namespace_ids` (e.g. `test-...@clinic:C0000010`) before loading into `source_record`, and `app.py` returned those stored IDs verbatim. Caught by inspecting `/match` output against namespaced test loads; fixed by applying `strip_namespace` to response `record_id`s in `/match`, `/entities/{entity_id}`, and `/review-queue` while keeping stored IDs intact (`src/pm/api/app.py`, `tests/test_api.py`).
