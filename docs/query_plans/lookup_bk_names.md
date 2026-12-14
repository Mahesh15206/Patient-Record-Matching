# lookup_bk_names

Index: `ix_sr_bk_names` · sample value: `0MPSN|ARJN` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_names = %(value)s
```

## Before (index dropped): 47.91 ms

```
Gather  (cost=1000.00..15512.49 rows=17 width=12) (actual time=6.288..47.859 rows=45 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=7 width=12) (actual time=14.428..40.196 rows=15 loops=3)
        Filter: (bk_names = '0MPSN|ARJN'::text)
        Rows Removed by Filter: 58980
        Buffers: shared hit=13589
Planning Time: 0.120 ms
Execution Time: 47.888 ms
```

## After (with index): 0.03 ms

```
Bitmap Heap Scan on source_record  (cost=4.43..70.84 rows=17 width=12) (actual time=0.005..0.018 rows=45 loops=1)
  Recheck Cond: (bk_names = '0MPSN|ARJN'::text)
  Heap Blocks: exact=34
  Buffers: shared hit=36
  ->  Bitmap Index Scan on ix_sr_bk_names  (cost=0.00..4.42 rows=17 width=0) (actual time=0.003..0.003 rows=45 loops=1)
        Index Cond: (bk_names = '0MPSN|ARJN'::text)
        Buffers: shared hit=2
Planning Time: 0.020 ms
Execution Time: 0.023 ms
```
