# lookup_bk_dob_initials

Index: `ix_sr_bk_dob_initials` · sample value: `1935-04-04|hl` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_dob_initials = %(value)s
```

## Before (index dropped): 50.53 ms

```
Gather  (cost=1000.00..15511.09 rows=3 width=12) (actual time=41.190..51.384 rows=4 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=13589
  ->  Parallel Seq Scan on source_record  (cost=0.00..14510.79 rows=1 width=12) (actual time=27.270..42.134 rows=1 loops=3)
        Filter: (bk_dob_initials = '1935-04-04|hl'::text)
        Rows Removed by Filter: 58993
        Buffers: shared hit=13589
Planning Time: 0.088 ms
Execution Time: 51.400 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_sr_bk_dob_initials on source_record  (cost=0.42..16.47 rows=3 width=12) (actual time=0.004..0.005 rows=4 loops=1)
  Index Cond: (bk_dob_initials = '1935-04-04|hl'::text)
  Buffers: shared hit=7
Planning Time: 0.020 ms
Execution Time: 0.008 ms
```
