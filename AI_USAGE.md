# AI usage

## Tools used
- Member 1: Claude (planning, code generation, review), run against a local PostgreSQL with tests after every step.
- Member 2: Antigravity coding agent (pair features, LightGBM pipeline, clustering, FastAPI, evaluation, tests), verified locally with `pytest`, `ruff`, synthetic benchmarks, and GitHub Actions PostgreSQL CI.

## Where the agent was wrong and how we caught it

### Member 1 (data layer)
1. **Blocking keys missed 9% of true matches.** The agent's first set of keys looked reasonable but reached only
   90.7% recall on labelled data. We measured recall per key, printed the missed pairs, and saw two patterns
   (swapped names with a nickname or typo; birth year off by one). We replaced three keys with year-free,
   swap- and nickname-tolerant versions: 98.2%.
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

### Member 2 (matching & serving)
1. **LightGBM early stopping on `average_precision` halted at tree #1 (F1 = 0.0).** On a small entity-grouped validation split, ranking AP hit `1.0` on the very first tree, so early stopping stopped before probabilities separated above `t_link = 0.65` (all scores stayed in `0.52–0.58`). Caught by `test_pipeline_m2.py`; fixed by monitoring `binary_logloss` during early stopping (`src/pm/matching/train.py`).
2. **Assumed wrong `candidates_for_record` schema and used `_idx` in `itertuples()`.** The initial `/match` handler expected `[record_id_l, record_id_r, matched_keys]` instead of Member 1's `[record_id, matched_keys]` and passed `_idx` through `itertuples()`, which drops leading-underscore namedtuple fields. Caught by `test_api.py` and contract inspection; fixed with `_to_candidate_pairs` and `src_idx` (`src/pm/api/app.py`).
3. **Repeated per-pair date parsing and un-filtered clustering loops.** `build_features` and `cluster` initially parsed `dob` and `record_date` on every candidate pair instead of once per record, and ran `cannot-link` checks on pairs below `t_link`. Profiling a 10k-pair batch exposed the overhead; pre-parsing once per record and pre-filtering below `min(t_low, t_link)` cut 10k-pair feature build time to `0.356s`.
4. **All-NaN column warnings in logistic baseline and SVG lint failures.** When an optional column (`record_date_gap_days`) was completely missing on small fixtures, `SimpleImputer` warned and skipped it; multi-line SVG strings triggered Ruff `ISC004`. Caught by `pytest` and `ruff check`; fixed with median/zero pre-fill and parenthesized string literals.
