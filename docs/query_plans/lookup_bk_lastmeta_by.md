# lookup_bk_lastmeta_by

Index: `ix_sr_bk_lastmeta_by` · sample value: `0KR|2002` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_lastmeta_by = %(value)s
```

## Before (index dropped): 41.10 ms

```
Gather  (cost=1000.00..18195.00 rows=11 width=20) (actual time=37.374..43.215 rows=2 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=3886 read=12277 written=92
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=5 width=20) (actual time=17.644..33.379 rows=1 loops=3)
        Filter: (bk_lastmeta_by = '0KR|2002'::text)
        Rows Removed by Filter: 65977
        Buffers: shared hit=3886 read=12277 written=92
Planning Time: 0.087 ms
Execution Time: 43.230 ms
```

## After (with index): 0.01 ms

```
Bitmap Heap Scan on source_record  (cost=4.51..47.78 rows=11 width=20) (actual time=0.005..0.005 rows=2 loops=1)
  Recheck Cond: (bk_lastmeta_by = '0KR|2002'::text)
  Heap Blocks: exact=2
  Buffers: shared hit=5
  ->  Bitmap Index Scan on ix_sr_bk_lastmeta_by  (cost=0.00..4.50 rows=11 width=0) (actual time=0.003..0.003 rows=2 loops=1)
        Index Cond: (bk_lastmeta_by = '0KR|2002'::text)
        Buffers: shared hit=3
Planning Time: 0.030 ms
Execution Time: 0.009 ms
```
