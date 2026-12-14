# Query plans: before and after each index

Data: 197,932 rows in `source_record`. Median execution time of 5 runs, from `EXPLAIN (ANALYZE, BUFFERS)`. 'Before' drops the index inside a transaction that is rolled back. Regenerate with `make plans`.

| Query | Index | Before (ms) | After (ms) | Speed-up | Plan before → after |
|---|---|---:|---:|---:|---|
| [lookup_bk_lastmeta_by](lookup_bk_lastmeta_by.md) | `ix_sr_bk_lastmeta_by` | 41.10 | 0.01 | 3736.1× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_bk_lastmeta_by |
| [lookup_bk_firstmeta_md](lookup_bk_firstmeta_md.md) | `ix_sr_bk_firstmeta_md` | 45.26 | 0.02 | 2155.3× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_bk_firstmeta_md |
| [lookup_bk_phone](lookup_bk_phone.md) | `ix_sr_bk_phone` | 40.83 | 0.01 | 4536.7× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_phone |
| [lookup_bk_names](lookup_bk_names.md) | `ix_sr_bk_names` | 42.45 | 0.01 | 3537.9× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_bk_names |
| [lookup_bk_dob_initials](lookup_bk_dob_initials.md) | `ix_sr_bk_dob_initials` | 49.05 | 0.03 | 1582.4× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_dob_initials |
| [lookup_bk_member](lookup_bk_member.md) | `ix_sr_bk_member` | 45.42 | 0.03 | 1746.8× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_member |
| [lookup_bk_post_initials](lookup_bk_post_initials.md) | `ix_sr_bk_post_initials` | 45.30 | 0.03 | 1617.7× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_post_initials |
| [lookup_bk_email](lookup_bk_email.md) | `ix_sr_bk_email` | 46.57 | 0.01 | 5821.4× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_email |
| [fuzzy_name](fuzzy_name.md) | `ix_sr_fullname_trgm` | 190.22 | 10.66 | 17.8× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_fullname_trgm |
| [batch_records](batch_records.md) | `ix_sr_batch` | 42.12 | 5.64 | 7.5× | Seq Scan on source_record → Bitmap Index Scan on ix_sr_batch |
| [entity_records](entity_records.md) | `ix_link_entity` | 2.90 | 0.01 | 322.1× | Seq Scan on record_entity_link → Index Scan on ix_link_entity |
| [open_reviews](open_reviews.md) | `ix_review_open` | 1.31 | 0.02 | 54.6× | Seq Scan on review_queue → Index Scan on ix_review_open |

Partition pruning: see [partitioning.md](partitioning.md).
