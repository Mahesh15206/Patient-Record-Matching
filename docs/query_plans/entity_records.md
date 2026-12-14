# entity_records

Index: `ix_link_entity` · sample value: `551` · median of 5 runs

```sql
SELECT record_id, confidence FROM record_entity_link WHERE entity_id = %(value)s
```

## Before (index dropped): 10.44 ms

```
Seq Scan on record_entity_link  (cost=0.00..4182.09 rows=4 width=16) (actual time=0.035..10.527 rows=4 loops=1)
  Filter: (entity_id = '551'::smallint)
  Rows Removed by Filter: 175283
  Buffers: shared hit=1991
Planning Time: 0.037 ms
Execution Time: 10.539 ms
```

## After (with index): 0.02 ms

```
Index Scan using ix_link_entity on record_entity_link  (cost=0.42..19.71 rows=4 width=16) (actual time=0.006..0.008 rows=4 loops=1)
  Index Cond: (entity_id = '551'::smallint)
  Buffers: shared hit=6
Planning Time: 0.026 ms
Execution Time: 0.012 ms
```
