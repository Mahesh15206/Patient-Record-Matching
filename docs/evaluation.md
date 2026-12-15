# Evaluation Report

- **Model version:** `20261215-62425d6`
- **Pair PR-AUC:** `0.9999`
- **Review queue items:** `786`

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
| 0.9990 | 0.9786 | 0.9887 |

## 3. Model Comparison

| Model | Pair PR-AUC | Pairwise P | Pairwise R | Pairwise F1 |
|---|---|---|---|---|
| rules | 0.9753 | 0.8907 | 0.9570 | 0.9227 |
| logistic | 0.9987 | 0.9956 | 0.9701 | 0.9827 |
| lightgbm | 0.9996 | 0.9919 | 0.9725 | 0.9821 |

## 4. Ablation Study

| Configuration | PR-AUC | Precision | Recall | F1 |
|---|---|---|---|---|
| Base features + connected components | 0.9998 | 1.0000 | 0.9828 | 0.9913 |
| + Name rarity features | 0.9998 | 0.9971 | 0.9858 | 0.9914 |
| + Swap & token-set features | 0.9999 | 1.0000 | 0.9844 | 0.9921 |
| + Risky-component splitting | 0.9999 | 1.0000 | 0.9771 | 0.9884 |
| + Hard cannot-link rules | 0.9999 | 1.0000 | 0.9755 | 0.9876 |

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

- **False merges:** 33 (same-household twins/families: 27, cross-household namesakes: 1)
- **Missed links:** 747

| Source pair | False merges | Missed links |
|---|---|---|
| clinic - clinic | 1 | 38 |
| clinic - hospital | 4 | 35 |
| clinic - insurer | 1 | 54 |
| clinic - lab | 0 | 73 |
| clinic - pharmacy | 2 | 114 |
| hospital - hospital | 5 | 3 |
| hospital - insurer | 4 | 22 |
| hospital - lab | 1 | 40 |
| hospital - pharmacy | 6 | 41 |
| insurer - insurer | 1 | 32 |
| insurer - lab | 2 | 51 |
| insurer - pharmacy | 5 | 66 |
| lab - lab | 0 | 35 |
| lab - pharmacy | 0 | 96 |
| pharmacy - pharmacy | 1 | 47 |

| Disagreeing field | False merges | Missed links |
|---|---|---|
| `address_norm` | 15 | 100 |
| `dob` | 6 | 83 |
| `first_name` | 29 | 463 |
| `gender` | 8 | 52 |
| `last_name` | 9 | 344 |
| `missing_or_ambiguous_fields` | 1 | 139 |
| `phone` | 0 | 22 |

### Sample False Merges

1. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `clinic:C0047613` (bose vinaya, 1937-04-01, F, 6478507966) — prob=0.9415620614401545, disagreed=['first_name', 'last_name', 'gender']
2. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `hospital:H0027770` (vinaya bose, 1937-04-01, F, None) — prob=0.8939476725774793, disagreed=['first_name', 'gender', 'address_norm']
3. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `hospital:H0027771` (vinaya bose, 1937-04-01, F, 6478507966) — prob=0.8980721153676972, disagreed=['first_name', 'gender', 'address_norm']
4. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `pharmacy:RX0043567` (vinaya bose, 1937-04-01, F, 6478507966) — prob=0.9286672422656118, disagreed=['first_name', 'gender', 'address_norm']
5. `clinic:C0047612` (kvaya bose, 1937-04-01, U, 6478507966) vs `pharmacy:RX0043568` (vinaya bse, 1937-01-04, F, None) — prob=0.9694892435341925, disagreed=['first_name', 'last_name', 'dob', 'gender', 'address_norm']

### Sample Missed Links

1. `clinic:C0000653` (leela lal handa, 1950-06-17, F, 6553872456) vs `clinic:C0000654` (l handa, None, F, None) — prob=None, disagreed=['first_name']
2. `clinic:C0000654` (l handa, None, F, None) vs `clinic:C0000655` (leela lal handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']
3. `clinic:C0000654` (l handa, None, F, None) vs `insurer:M0000500` (leela handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']
4. `clinic:C0000654` (l handa, None, F, None) vs `insurer:M0000501` (lela handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']
5. `clinic:C0000654` (l handa, None, F, None) vs `pharmacy:RX0000596` (leela handa, 1950-06-17, F, 6553872456) — prob=None, disagreed=['first_name']

## 8. Review Queue Analysis

- **Items routed to review:** 786
- **True matches in queue:** 310
- **False pairs in queue:** 476
- **Queue match rate:** 0.3944
