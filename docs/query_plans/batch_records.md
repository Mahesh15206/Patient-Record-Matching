# batch_records

Index: `ix_sr_batch` · sample value: `load-20261214T201702039069` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE batch_id = %(value)s
```

## Before (index dropped): 42.12 ms

```
Seq Scan on source_record  (cost=0.00..18637.15 rows=20750 width=20) (actual time=22.836..44.334 rows=20004 loops=1)
  Filter: (batch_id = 'load-20261214T201702039069'::text)
  Rows Removed by Filter: 177928
  Buffers: shared hit=8462 read=7701 written=25
Planning Time: 0.080 ms
Execution Time: 45.303 ms
```

## After (with index): 5.64 ms

```
Bitmap Heap Scan on source_record  (cost=241.23..17526.91 rows=20750 width=20) (actual time=0.563..4.906 rows=20004 loops=1)
  Recheck Cond: (batch_id = 'load-20261214T201702039069'::text)
  Heap Blocks: exact=1643
  Buffers: shared hit=1661
  ->  Bitmap Index Scan on ix_sr_batch  (cost=0.00..236.04 rows=20750 width=0) (actual time=0.399..0.399 rows=20004 loops=1)
        Index Cond: (batch_id = 'load-20261214T201702039069'::text)
        Buffers: shared hit=18
Planning Time: 0.083 ms
Execution Time: 5.688 ms
```
