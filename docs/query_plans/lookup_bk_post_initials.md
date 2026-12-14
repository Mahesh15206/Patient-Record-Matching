# lookup_bk_post_initials

Index: `ix_sr_bk_post_initials` · sample value: `588798|mr` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_post_initials = %(value)s
```

## Before (index dropped): 45.30 ms

```
Gather  (cost=1000.00..18194.30 rows=4 width=20) (actual time=1.213..45.133 rows=2 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=6781 read=9382 written=61
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=2 width=20) (actual time=13.457..35.997 rows=1 loops=3)
        Filter: (bk_post_initials = '588798|mr'::text)
        Rows Removed by Filter: 65977
        Buffers: shared hit=6781 read=9382 written=61
Planning Time: 0.095 ms
Execution Time: 45.152 ms
```

## After (with index): 0.03 ms

```
Index Scan using ix_sr_bk_post_initials on source_record  (cost=0.42..20.49 rows=4 width=20) (actual time=0.013..0.015 rows=2 loops=1)
  Index Cond: (bk_post_initials = '588798|mr'::text)
  Buffers: shared hit=5
Planning Time: 0.067 ms
Execution Time: 0.025 ms
```
