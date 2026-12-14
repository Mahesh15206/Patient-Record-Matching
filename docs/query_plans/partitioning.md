# Partitioning demo: hash on bk_lastmeta_by (8 partitions)

Created by `sql/optional/004_partitioning.sql` (a copy of `source_record`; the main table is not partitioned at this scale).

## Query on the partition key: 1 of 8 partitions scanned (pruning)

```
Bitmap Heap Scan on source_record_part_2 source_record_part (actual time=0.021..0.050 rows=25 loops=1)
  Recheck Cond: (bk_lastmeta_by = 'MT|1947'::text)
  Heap Blocks: exact=16
  ->  Bitmap Index Scan on source_record_part_2_bk_lastmeta_by_idx (actual time=0.015..0.015 rows=25 loops=1)
        Index Cond: (bk_lastmeta_by = 'MT|1947'::text)
Planning Time: 0.365 ms
Execution Time: 0.061 ms
```

## Query on another key (phone): 8 of 8 partitions scanned (no pruning)

```
Append (actual time=0.024..0.054 rows=6 loops=1)
  ->  Bitmap Heap Scan on source_record_part_0 source_record_part_1 (actual time=0.008..0.008 rows=0 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        ->  Bitmap Index Scan on source_record_part_0_bk_phone_idx (actual time=0.007..0.007 rows=0 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_1 source_record_part_2 (actual time=0.006..0.006 rows=0 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        ->  Bitmap Index Scan on source_record_part_1_bk_phone_idx (actual time=0.005..0.005 rows=0 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_2 source_record_part_3 (actual time=0.010..0.012 rows=5 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        Heap Blocks: exact=3
        ->  Bitmap Index Scan on source_record_part_2_bk_phone_idx (actual time=0.007..0.007 rows=5 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_3 source_record_part_4 (actual time=0.005..0.005 rows=0 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        ->  Bitmap Index Scan on source_record_part_3_bk_phone_idx (actual time=0.005..0.005 rows=0 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_4 source_record_part_5 (actual time=0.004..0.005 rows=0 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        ->  Bitmap Index Scan on source_record_part_4_bk_phone_idx (actual time=0.004..0.005 rows=0 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_5 source_record_part_6 (actual time=0.005..0.005 rows=0 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        ->  Bitmap Index Scan on source_record_part_5_bk_phone_idx (actual time=0.004..0.004 rows=0 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_6 source_record_part_7 (actual time=0.004..0.004 rows=0 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        ->  Bitmap Index Scan on source_record_part_6_bk_phone_idx (actual time=0.004..0.004 rows=0 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
  ->  Bitmap Heap Scan on source_record_part_7 source_record_part_8 (actual time=0.007..0.007 rows=1 loops=1)
        Recheck Cond: (bk_phone = '6600539'::text)
        Heap Blocks: exact=1
        ->  Bitmap Index Scan on source_record_part_7_bk_phone_idx (actual time=0.005..0.005 rows=1 loops=1)
              Index Cond: (bk_phone = '6600539'::text)
Planning Time: 0.751 ms
Execution Time: 0.088 ms
```
