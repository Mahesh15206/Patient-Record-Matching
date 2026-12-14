# Query plans: before and after each index

Data: 176,984 rows in `source_record`. Median execution time of 5 runs, from `EXPLAIN (ANALYZE, BUFFERS)`. 'Before' drops the index inside a transaction that is rolled back. Regenerate with `make plans`.

| Query | Index | Before (ms) | After (ms) | Speed-up | Plan before → after |
|---|---|---:|---:|---:|---|
| [lookup_bk_lastmeta_by](lookup_bk_lastmeta_by.md) | `ix_sr_bk_lastmeta_by` | 47.72 | 0.02 | 2272.2× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_bk_lastmeta_by |
| [lookup_bk_firstmeta_md](lookup_bk_firstmeta_md.md) | `ix_sr_bk_firstmeta_md` | 48.15 | 0.03 | 1719.8× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_bk_firstmeta_md |
| [lookup_bk_phone](lookup_bk_phone.md) | `ix_sr_bk_phone` | 51.83 | 0.01 | 6478.9× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_phone |
| [lookup_bk_names](lookup_bk_names.md) | `ix_sr_bk_names` | 47.91 | 0.03 | 1596.9× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_bk_names |
| [lookup_bk_dob_initials](lookup_bk_dob_initials.md) | `ix_sr_bk_dob_initials` | 50.53 | 0.01 | 5052.8× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_dob_initials |
| [lookup_bk_member](lookup_bk_member.md) | `ix_sr_bk_member` | 58.93 | 0.01 | 5892.6× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_member |
| [lookup_bk_post_initials](lookup_bk_post_initials.md) | `ix_sr_bk_post_initials` | 60.68 | 0.01 | 6068.2× | Parallel Seq Scan on source_record → Index Scan on ix_sr_bk_post_initials |
| [fuzzy_name](fuzzy_name.md) | `ix_sr_fullname_trgm` | 287.83 | 13.72 | 21.0× | Parallel Seq Scan on source_record → Bitmap Index Scan on ix_sr_fullname_trgm |
| [batch_records](batch_records.md) | `ix_sr_batch` | 38.99 | 0.31 | 126.2× | Seq Scan on source_record → Index Scan on ix_sr_batch |
| [entity_records](entity_records.md) | `ix_link_entity` | 10.44 | 0.02 | 652.5× | Seq Scan on record_entity_link → Index Scan on ix_link_entity |
| [open_reviews](open_reviews.md) | `ix_review_open` | 17.69 | 0.04 | 453.5× | Parallel Seq Scan on review_queue → Index Scan on ix_review_open |

Partition pruning: see [partitioning.md](partitioning.md).
