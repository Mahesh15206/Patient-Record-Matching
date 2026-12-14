# lookup_bk_member

Index: `ix_sr_bk_member` · sample value: `0018` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_member = %(value)s
```

## Before (index dropped): 58.93 ms

```
Gather  (cost=1000.00..15510.99 rows=2 width=12) (actual time=29.651..60.976 rows=1 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=1 width=12) (actual time=40.886..48.252 rows=0 loops=3)
        Filter: (bk_member = '0018'::text)
        Rows Removed by Filter: 58994
        Buffers: shared hit=13589
Planning Time: 0.094 ms
Execution Time: 60.993 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_sr_bk_member on source_record  (cost=0.29..12.31 rows=2 width=12) (actual time=0.003..0.010 rows=1 loops=1)
  Index Cond: (bk_member = '0018'::text)
  Buffers: shared hit=3
Planning Time: 0.039 ms
Execution Time: 0.014 ms
```
