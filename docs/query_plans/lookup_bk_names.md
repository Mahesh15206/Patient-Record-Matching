# lookup_bk_names

Index: `ix_sr_bk_names` · sample value: `KRX|MN` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_names = %(value)s
```

## Before (index dropped): 42.45 ms

```
Gather  (cost=1000.00..18194.60 rows=7 width=20) (actual time=15.175..41.040 rows=7 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=5336 read=10827 written=96
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=3 width=20) (actual time=17.179..33.598 rows=2 loops=3)
        Filter: (bk_names = 'KRX|MN'::text)
        Rows Removed by Filter: 65975
        Buffers: shared hit=5336 read=10827 written=96
Planning Time: 0.144 ms
Execution Time: 41.065 ms
```

## After (with index): 0.01 ms

```
Bitmap Heap Scan on source_record  (cost=4.47..32.12 rows=7 width=20) (actual time=0.005..0.007 rows=7 loops=1)
  Recheck Cond: (bk_names = 'KRX|MN'::text)
  Heap Blocks: exact=4
  Buffers: shared hit=7
  ->  Bitmap Index Scan on ix_sr_bk_names  (cost=0.00..4.47 rows=7 width=0) (actual time=0.003..0.003 rows=7 loops=1)
        Index Cond: (bk_names = 'KRX|MN'::text)
        Buffers: shared hit=3
Planning Time: 0.027 ms
Execution Time: 0.011 ms
```
