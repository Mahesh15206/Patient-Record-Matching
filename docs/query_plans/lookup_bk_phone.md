# lookup_bk_phone

Index: `ix_sr_bk_phone` · sample value: `0013188` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_phone = %(value)s
```

## Before (index dropped): 40.83 ms

```
Gather  (cost=1000.00..18194.30 rows=4 width=20) (actual time=11.163..38.922 rows=8 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=4851 read=11312 written=96
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=2 width=20) (actual time=16.314..32.473 rows=3 loops=3)
        Filter: (bk_phone = '0013188'::text)
        Rows Removed by Filter: 65975
        Buffers: shared hit=4851 read=11312 written=96
Planning Time: 0.115 ms
Execution Time: 38.941 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_sr_bk_phone on source_record  (cost=0.29..20.36 rows=4 width=20) (actual time=0.003..0.005 rows=8 loops=1)
  Index Cond: (bk_phone = '0013188'::text)
  Buffers: shared hit=7
Planning Time: 0.019 ms
Execution Time: 0.007 ms
```
