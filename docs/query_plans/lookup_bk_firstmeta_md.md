# lookup_bk_firstmeta_md

Index: `ix_sr_bk_firstmeta_md` · sample value: `0MS|06-05` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_firstmeta_md = %(value)s
```

## Before (index dropped): 48.15 ms

```
Gather  (cost=1000.00..15511.39 rows=6 width=12) (actual time=2.130..47.580 rows=10 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=2 width=12) (actual time=13.531..37.173 rows=3 loops=3)
        Filter: (bk_firstmeta_md = '0MS|06-05'::text)
        Rows Removed by Filter: 58991
        Buffers: shared hit=13589
Planning Time: 0.117 ms
Execution Time: 47.606 ms
```

## After (with index): 0.03 ms

```
Bitmap Heap Scan on source_record  (cost=4.47..28.16 rows=6 width=12) (actual time=0.010..0.016 rows=10 loops=1)
  Recheck Cond: (bk_firstmeta_md = '0MS|06-05'::text)
  Heap Blocks: exact=8
  Buffers: shared hit=11
  ->  Bitmap Index Scan on ix_sr_bk_firstmeta_md  (cost=0.00..4.46 rows=6 width=0) (actual time=0.007..0.007 rows=10 loops=1)
        Index Cond: (bk_firstmeta_md = '0MS|06-05'::text)
        Buffers: shared hit=3
Planning Time: 0.048 ms
Execution Time: 0.023 ms
```
