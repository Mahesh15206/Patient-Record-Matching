# lookup_bk_post_initials

Index: `ix_sr_bk_post_initials` · sample value: `110010|gp` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_post_initials = %(value)s
```

## Before (index dropped): 60.68 ms

```
Gather  (cost=1000.00..15511.19 rows=4 width=12) (actual time=21.483..62.918 rows=3 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=2 width=12) (actual time=40.061..50.938 rows=1 loops=3)
        Filter: (bk_post_initials = '110010|gp'::text)
        Rows Removed by Filter: 58994
        Buffers: shared hit=13589
Planning Time: 0.092 ms
Execution Time: 62.937 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_sr_bk_post_initials on source_record  (cost=0.42..20.49 rows=4 width=12) (actual time=0.004..0.005 rows=3 loops=1)
  Index Cond: (bk_post_initials = '110010|gp'::text)
  Buffers: shared hit=6
Planning Time: 0.022 ms
Execution Time: 0.008 ms
```
