# Partitioning demo: hash on bk_lastmeta_by (8 partitions)

Created by `sql/optional/004_partitioning.sql` (a copy of `source_record`; the main table is not partitioned at this scale).

## Query on the partition key: 1 of 8 partitions scanned (pruning)

```
Bitmap Heap Scan on source_record_part_4 source_record_part (actual time=0.016..0.021 rows=5 loops=1)
  Recheck Cond: (bk_lastmeta_by = 'YHNN|1943'::text)
  Heap Blocks: exact=3
  ->  Bitmap Index Scan on source_record_part_4_bk_lastmeta_by_idx (actual time=0.009..0.009 rows=5 loops=1)
        Index Cond: (bk_lastmeta_by = 'YHNN|1943'::text)
Planning Time: 0.332 ms
Execution Time: 0.029 ms
```

## Query on another key (phone): 8 of 8 partitions scanned (no pruning)

```
Append (actual time=0.018..0.063 rows=4 loops=1)
  ->  Bitmap Heap Scan on source_record_part_0 source_record_part_1 (actual time=0.018..0.021 rows=3 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        Heap Blocks: exact=2
        ->  Bitmap Index Scan on source_record_part_0_bk_phone_idx (actual time=0.010..0.010 rows=3 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_1 source_record_part_2 (actual time=0.006..0.007 rows=0 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        ->  Bitmap Index Scan on source_record_part_1_bk_phone_idx (actual time=0.006..0.006 rows=0 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_2 source_record_part_3 (actual time=0.005..0.005 rows=0 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        ->  Bitmap Index Scan on source_record_part_2_bk_phone_idx (actual time=0.005..0.005 rows=0 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_3 source_record_part_4 (actual time=0.006..0.006 rows=0 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        ->  Bitmap Index Scan on source_record_part_3_bk_phone_idx (actual time=0.005..0.005 rows=0 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_4 source_record_part_5 (actual time=0.007..0.007 rows=1 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        Heap Blocks: exact=1
        ->  Bitmap Index Scan on source_record_part_4_bk_phone_idx (actual time=0.006..0.006 rows=1 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_5 source_record_part_6 (actual time=0.006..0.006 rows=0 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        ->  Bitmap Index Scan on source_record_part_5_bk_phone_idx (actual time=0.006..0.006 rows=0 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_6 source_record_part_7 (actual time=0.005..0.005 rows=0 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        ->  Bitmap Index Scan on source_record_part_6_bk_phone_idx (actual time=0.004..0.004 rows=0 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
  ->  Bitmap Heap Scan on source_record_part_7 source_record_part_8 (actual time=0.004..0.004 rows=0 loops=1)
        Recheck Cond: (bk_phone = '3696046'::text)
        ->  Bitmap Index Scan on source_record_part_7_bk_phone_idx (actual time=0.004..0.004 rows=0 loops=1)
              Index Cond: (bk_phone = '3696046'::text)
Planning Time: 0.980 ms
Execution Time: 0.091 ms
```
