# lookup_bk_firstmeta_md

Index: `ix_sr_bk_firstmeta_md` · sample value: `JRK|02-01` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_firstmeta_md = %(value)s
```

## Before (index dropped): 45.26 ms

```
Gather  (cost=1000.00..18194.40 rows=5 width=20) (actual time=8.051..42.416 rows=5 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=4368 read=11795 written=92
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=2 width=20) (actual time=24.595..34.276 rows=2 loops=3)
        Filter: (bk_firstmeta_md = 'JRK|02-01'::text)
        Rows Removed by Filter: 65976
        Buffers: shared hit=4368 read=11795 written=92
Planning Time: 0.094 ms
Execution Time: 42.434 ms
```

## After (with index): 0.02 ms

```
Bitmap Heap Scan on source_record  (cost=4.46..24.26 rows=5 width=20) (actual time=0.005..0.007 rows=5 loops=1)
  Recheck Cond: (bk_firstmeta_md = 'JRK|02-01'::text)
  Heap Blocks: exact=4
  Buffers: shared hit=7
  ->  Bitmap Index Scan on ix_sr_bk_firstmeta_md  (cost=0.00..4.46 rows=5 width=0) (actual time=0.003..0.004 rows=5 loops=1)
        Index Cond: (bk_firstmeta_md = 'JRK|02-01'::text)
        Buffers: shared hit=3
Planning Time: 0.026 ms
Execution Time: 0.011 ms
```
