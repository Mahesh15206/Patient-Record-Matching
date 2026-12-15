# Architecture — Patient Record Matching (Member 2)

## End-to-End Pipeline

```
raw CSVs/JSONL/Excel ─▶ [M1] adapters ─▶ normalize_df ─▶ load_records ─▶ generate_candidates
                                                                    │
                                                                    ▼
            [M2] build_features ─▶ score_pairs ─▶ cluster (components + split + cannot-link)
                                                        │
                     ┌──────────────────────────────────┴───────────────────────────────┐
                     ▼                                                                  ▼
        [M1] persist_results (one txn)                                     [M2] predictions.csv + FastAPI
```

## Member 2 Design Choices

1. **Entity-grouped validation (`GroupKFold` / `GroupShuffleSplit`)**
   - Records are split by `entity_id`, never by candidate pair.
   - Splitting pairs at random leaks the same patient across train and validation and inflates F1.

2. **Pair Feature Engineering (`src/pm/matching/features.py`)**
   - String similarity (`JaroWinkler`, `Levenshtein`, `token_set_ratio`), nickname canonical match, phonetic match, initial match, and first/last swap detection.
   - Corpus **name rarity** (`-log(freq)`) computed strictly on training records so matching on an uncommon surname carries stronger evidence than `"smith"`.
   - DOB exact, day/month swap match, 1-digit typo detection, phone/address/postcode/member/`email_exact`/source/date-gap/`matched_keys_count` signals, and explicit `*_missing` flags with `NaN` preserved for LightGBM.

3. **Model Suite (`src/pm/matching/train.py`, `score.py`)**
   - Rule baseline (`rules`) for an early submittable baseline and comparison floor.
   - Logistic regression (`logistic`) with median imputation and standardization.
   - LightGBM binary classifier (`lightgbm`) with early stopping on entity-grouped validation and optional isotonic calibration.

4. **Consistent Clustering & Guardrails (`src/pm/matching/cluster.py`, `review.py`)**
   - Connected components over `prob >= t_link`.
   - Risky components (`len > max_cluster_size` or weakest internal edge `< t_strong`) are re-clustered with average-linkage agglomerative clustering (`distance = 1 - prob`, missing pairs = `1.0`) to prevent family/chain merges.
   - Hard **cannot-link rules** prevent merging conflicting known genders (with different first names) or DOBs differing by >1 digit (with different first names, protecting twins/siblings).
   - Uncertain pairs (`t_low <= prob < t_link`), split cuts, and cannot-link blocks are routed to the review queue with human-readable reasons derived from feature signals and LightGBM `pred_contrib`.

5. **Threshold Loading & Test-ID Isolation (`src/pm/pipeline.py`)**
   - `make train` writes `models/model.txt`, `models/model_meta.json` (including tuned clustering `thresholds`), and `models/name_stats.json`.
   - `run_predict` and `run_evaluate` read `thresholds` from `models/model_meta.json` when present and fall back to `config/settings.yaml` (`matching`).
   - `run_predict` prefixes incoming test `record_id`s with `load.namespace_ids(recs, batch_id)` before loading/blocking so test datasets whose IDs restart at `1` never collide with stored dev records, then restores original IDs with `load.strip_namespace(...)` before writing `predictions.csv` (and the FastAPI endpoints `/match`, `/entities/{id}`, and `/review-queue` likewise strip load namespaces from returned `record_id` values).
