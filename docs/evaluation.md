# Evaluation Report

- **Model version:** `20261215-c247816`
- **Pair PR-AUC:** `0.9999`
- **Review queue items:** `773`
- **Split & tuning policy:** All model training and threshold tuning used the dev split (`data/splits/dev`, `data/truth/dev_truth.csv`) only. The 40,004-record test split (`data/splits/test`) was sealed by `scripts/split_data.py` (seed `20261215`) before modelling.

## 1. Blocking

| Metric | Value |
|---|---|
| Blocking recall | 0.9722 |
| Reduction ratio | 0.9995 |
| Candidate pairs | 104285 |
| True pairs | 34866 |

## 2. Clustering Performance (Dev)

| Precision | Recall | F1 |
|---|---|---|
| 0.9989 | 0.9821 | 0.9904 |

### Sealed Test & Late-Batch Evaluation

| Evaluation | Precision | Recall | F1 |
|---|---|---|---|
| Sealed test — Rules baseline (40,004) | 0.6268 | 0.9536 | 0.7564 |
| Sealed test — LightGBM (`predictions.csv`) | 0.9892 | 0.9779 | 0.9835 |
| Sealed test + late batch (`link_incremental`) | 0.9798 | 0.9782 | 0.9790 |

- **Late-batch records (`data/splits/late_test`):** 1549 (decisions: `new_entity=862`, `joined_existing=548`, `joined_existing_review=139`)
- **Test-only metrics after late batch:** P=0.9892, R=0.9779, F1=0.9835
- **Incremental linking rule:** The incremental linker (`pm.persist.incremental.link_incremental`) sends multi-entity matches to `review_queue` instead of auto-merging existing entities (see [`data_model.md`](data_model.md)).

## 3. Model Comparison

| Model | Pair PR-AUC | Pairwise P | Pairwise R | Pairwise F1 |
|---|---|---|---|---|
| rules | 0.9753 | 0.8902 | 0.9579 | 0.9228 |
| logistic | 0.9987 | 0.9970 | 0.9704 | 0.9835 |
| lightgbm | 0.9996 | 0.9970 | 0.9711 | 0.9839 |

## 4. Ablation Study

| Configuration | PR-AUC | Precision | Recall | F1 |
|---|---|---|---|---|
| Base features + connected components | 0.9998 | 1.0000 | 0.9882 | 0.9941 |
| + Name rarity features | 0.9998 | 0.9971 | 0.9872 | 0.9921 |
| + Swap & token-set features | 0.9999 | 0.9971 | 0.9878 | 0.9924 |
| + Risky-component splitting | 0.9999 | 1.0000 | 0.9834 | 0.9916 |
| + Hard cannot-link rules | 0.9999 | 1.0000 | 0.9818 | 0.9908 |

## 5. Threshold Curve (`t_link`)

| `t_link` | Precision | Recall | F1 | Review Queue |
|---|---|---|---|---|
| 0.35 | 0.9977 | 0.9834 | 0.9905 | 806 |
| 0.45 | 0.9983 | 0.9827 | 0.9904 | 862 |
| 0.55 | 0.9984 | 0.9789 | 0.9886 | 776 |
| 0.65 | 0.9985 | 0.9753 | 0.9868 | 727 |
| 0.75 | 0.9986 | 0.9726 | 0.9854 | 714 |
| 0.85 | 0.9993 | 0.9606 | 0.9796 | 975 |

## 6. Top Feature Importance (Gain)

| Feature | Gain |
|---|---|
| `matched_keys_count` | 683109.31 |
| `dob_exact` | 124587.04 |
| `full_token_set_ratio` | 41632.42 |
| `dob_dm_swap_eq` | 39730.53 |
| `birth_year_diff` | 23511.85 |
| `member_exact_or_suffix` | 21610.36 |
| `first_jw` | 21320.77 |
| `phone_exact` | 15299.00 |
| `first_rarity_min` | 10625.51 |
| `last_jw` | 10398.50 |
| `address_token_set_ratio` | 9433.15 |
| `gender_eq` | 8757.49 |

## 7. Error Analysis

- **False merges:** 37 (same-household twins/families: 27, cross-household namesakes: 1)
- **Missed links:** 624

| Source pair | False merges | Missed links |
|---|---|---|
| clinic - clinic | 1 | 33 |
| clinic - hospital | 4 | 28 |
| clinic - insurer | 1 | 46 |
| clinic - lab | 2 | 55 |
| clinic - pharmacy | 3 | 96 |
| hospital - hospital | 5 | 3 |
| hospital - insurer | 4 | 17 |
| hospital - lab | 1 | 32 |
| hospital - pharmacy | 6 | 33 |
| insurer - insurer | 1 | 27 |
| insurer - lab | 3 | 45 |
| insurer - pharmacy | 5 | 55 |
| lab - lab | 0 | 31 |
| lab - pharmacy | 0 | 78 |
| pharmacy - pharmacy | 1 | 45 |

| Disagreeing field | False merges | Missed links |
|---|---|---|
| `address_norm` | 15 | 78 |
| `dob` | 6 | 67 |
| `first_name` | 32 | 413 |
| `gender` | 8 | 47 |
| `last_name` | 11 | 313 |
| `missing_or_ambiguous_fields` | 2 | 85 |
| `phone` | 0 | 16 |

### Sample False Merges

1. `clinic:C0001701` (abdul batta, 1951-07-04, M, 8912599998) vs `pharmacy:RX0021350` (abdel batta, None, M, None) — prob=0.5103242416823721, disagreed=['first_name']
2. `clinic:C0023832` (oza tristan, 1939-03-13, M, 6339812614) vs `lab:L0000836` (tristan oza, None, M, None) — prob=0.6714249920162518, disagreed=['first_name', 'last_name']
3. `clinic:C0023833` (tristan m oza, 1939-03-13, M, 6339812614) vs `lab:L0000836` (tristan oza, None, M, None) — prob=0.4354437147489253, disagreed=['missing_or_ambiguous_fields']
4. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `clinic:C0047613` (bose vinaya, 1937-04-01, F, 6478507966) — prob=0.9415620614401545, disagreed=['first_name', 'last_name', 'gender']
5. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `hospital:H0027770` (vinaya bose, 1937-04-01, F, None) — prob=0.8939476725774793, disagreed=['first_name', 'gender', 'address_norm']

### Sample Missed Links

1. `clinic:C0000653` (leela lal handa, 1950-06-17, F, 6553872456) vs `clinic:C0000654` (l handa, None, F, None) — prob=None, disagreed=['first_name']
2. `clinic:C0000654` (l handa, None, F, None) vs `clinic:C0000655` (leela lal handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']
3. `clinic:C0000654` (l handa, None, F, None) vs `insurer:M0000500` (leela handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']
4. `clinic:C0000654` (l handa, None, F, None) vs `insurer:M0000501` (lela handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']
5. `clinic:C0000654` (l handa, None, F, None) vs `pharmacy:RX0000596` (leela handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']

## 8. Review Queue Analysis

- **Items routed to review:** 773
- **True matches in queue:** 202
- **False pairs in queue:** 571
- **Queue match rate:** 0.2613

## 9. How to Reproduce

```bash
make data data-verify migrate load train predict evaluate-test evaluate-late
```

Run `make evaluate` afterward to refresh `reports/metrics.json` and this report using dev metrics plus `reports/test_metrics.json` and `reports/late_metrics.json`.
