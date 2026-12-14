# lookup_bk_lastmeta_by

Index: `ix_sr_bk_lastmeta_by` · sample value: `0MPSN|1942` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_lastmeta_by = %(value)s
```

## Before (index dropped): 47.72 ms

```
Gather  (cost=1000.00..15512.49 rows=17 width=12) (actual time=5.745..49.870 rows=23 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=7 width=12) (actual time=9.595..37.504 rows=8 loops=3)
        Filter: (bk_lastmeta_by = '0MPSN|1942'::text)
        Rows Removed by Filter: 58987
        Buffers: shared hit=13589
Planning Time: 0.094 ms
Execution Time: 49.891 ms
```

## After (with index): 0.02 ms

```
Bitmap Heap Scan on source_record  (cost=4.43..70.84 rows=17 width=12) (actual time=0.006..0.012 rows=23 loops=1)
  Recheck Cond: (bk_lastmeta_by = '0MPSN|1942'::text)
  Heap Blocks: exact=19
  Buffers: shared hit=21
  ->  Bitmap Index Scan on ix_sr_bk_lastmeta_by  (cost=0.00..4.42 rows=17 width=0) (actual time=0.003..0.003 rows=23 loops=1)
        Index Cond: (bk_lastmeta_by = '0MPSN|1942'::text)
        Buffers: shared hit=2
Planning Time: 0.021 ms
Execution Time: 0.016 ms
```
