# lookup_bk_phone

Index: `ix_sr_bk_phone` · sample value: `0012309` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_phone = %(value)s
```

## Before (index dropped): 51.83 ms

```
Gather  (cost=1000.00..15511.09 rows=3 width=12) (actual time=4.492..47.058 rows=3 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=1 width=12) (actual time=22.335..36.297 rows=1 loops=3)
        Filter: (bk_phone = '0012309'::text)
        Rows Removed by Filter: 58994
        Buffers: shared hit=13589
Planning Time: 0.075 ms
Execution Time: 47.074 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_sr_bk_phone on source_record  (cost=0.29..16.35 rows=3 width=12) (actual time=0.003..0.004 rows=3 loops=1)
  Index Cond: (bk_phone = '0012309'::text)
  Buffers: shared hit=5
Planning Time: 0.016 ms
Execution Time: 0.006 ms
```
