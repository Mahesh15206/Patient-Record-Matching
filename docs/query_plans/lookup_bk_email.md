# lookup_bk_email

Index: `ix_sr_bk_email` · sample value: `adevi420@outlook.com` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_email = %(value)s
```

## Before (index dropped): 46.57 ms

```
Gather  (cost=1000.00..18194.00 rows=1 width=20) (actual time=12.594..46.043 rows=1 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=7262 read=8901 written=89
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=1 width=20) (actual time=27.794..37.260 rows=0 loops=3)
        Filter: (bk_email = 'adevi420@outlook.com'::text)
        Rows Removed by Filter: 65977
        Buffers: shared hit=7262 read=8901 written=89
Planning Time: 0.084 ms
Execution Time: 46.061 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_sr_bk_email on source_record  (cost=0.29..8.30 rows=1 width=20) (actual time=0.003..0.003 rows=1 loops=1)
  Index Cond: (bk_email = 'adevi420@outlook.com'::text)
  Buffers: shared hit=3
Planning Time: 0.019 ms
Execution Time: 0.005 ms
```
