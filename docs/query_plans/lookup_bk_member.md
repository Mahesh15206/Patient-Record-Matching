# lookup_bk_member

Index: `ix_sr_bk_member` · sample value: `0021` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_member = %(value)s
```

## Before (index dropped): 45.42 ms

```
Gather  (cost=1000.00..18194.20 rows=3 width=20) (actual time=36.164..43.706 rows=1 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=6301 read=9862
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=1 width=20) (actual time=34.722..35.504 rows=0 loops=3)
        Filter: (bk_member = '0021'::text)
        Rows Removed by Filter: 65977
        Buffers: shared hit=6301 read=9862
Planning Time: 0.082 ms
Execution Time: 43.721 ms
```

## After (with index): 0.03 ms

```
Index Scan using ix_sr_bk_member on source_record  (cost=0.42..16.46 rows=3 width=20) (actual time=0.009..0.009 rows=1 loops=1)
  Index Cond: (bk_member = '0021'::text)
  Buffers: shared hit=4
Planning Time: 0.052 ms
Execution Time: 0.015 ms
```
