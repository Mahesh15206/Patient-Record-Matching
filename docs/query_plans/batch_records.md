# batch_records

Index: `ix_sr_batch` · sample value: `late-demo` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE batch_id = %(value)s
```

## Before (index dropped): 38.99 ms

```
Seq Scan on source_record  (cost=0.00..15801.30 rows=1640 width=12) (actual time=7.452..31.821 rows=1697 loops=1)
  Filter: (batch_id = 'late-demo'::text)
  Rows Removed by Filter: 175287
  Buffers: shared hit=13589
Planning Time: 0.070 ms
Execution Time: 31.892 ms
```

## After (with index): 0.31 ms

```
Index Scan using ix_sr_batch on source_record  (cost=0.29..812.95 rows=1640 width=12) (actual time=0.006..0.215 rows=1697 loops=1)
  Index Cond: (batch_id = 'late-demo'::text)
  Buffers: shared hit=146
Planning Time: 0.023 ms
Execution Time: 0.282 ms
```
