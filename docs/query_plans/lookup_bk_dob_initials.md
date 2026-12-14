# lookup_bk_dob_initials

Index: `ix_sr_bk_dob_initials` · sample value: `1967-08-15|dt` · median of 5 runs

```sql
SELECT record_id FROM source_record WHERE bk_dob_initials = %(value)s
```

## Before (index dropped): 49.05 ms

```
Gather  (cost=1000.00..18194.30 rows=4 width=20) (actual time=18.334..49.151 rows=4 loops=1)
  Workers Planned: 2
  Workers Launched: 2
  Buffers: shared hit=5818 read=10345 written=74
  ->  Parallel Seq Scan on source_record  (cost=0.00..17193.90 rows=2 width=20) (actual time=21.363..40.802 rows=1 loops=3)
        Filter: (bk_dob_initials = '1967-08-15|dt'::text)
        Rows Removed by Filter: 65976
        Buffers: shared hit=5818 read=10345 written=74
Planning Time: 0.080 ms
Execution Time: 49.170 ms
```

## After (with index): 0.03 ms

```
Index Scan using ix_sr_bk_dob_initials on source_record  (cost=0.42..20.49 rows=4 width=20) (actual time=0.011..0.014 rows=4 loops=1)
  Index Cond: (bk_dob_initials = '1967-08-15|dt'::text)
  Buffers: shared hit=7
Planning Time: 0.052 ms
Execution Time: 0.021 ms
```
