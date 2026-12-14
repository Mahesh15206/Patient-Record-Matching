# entity_records

Index: `ix_link_entity` · sample value: `845` · median of 5 runs

```sql
SELECT record_id, confidence FROM record_entity_link WHERE entity_id = %(value)s
```

## Before (index dropped): 2.90 ms

```
Seq Scan on record_entity_link  (cost=0.00..1064.05 rows=4 width=39) (actual time=0.031..2.889 rows=5 loops=1)
  Filter: (entity_id = '845'::smallint)
  Rows Removed by Filter: 39999
  Buffers: shared hit=564
Planning Time: 0.033 ms
Execution Time: 2.899 ms
```

## After (with index): 0.01 ms

```
Index Scan using ix_link_entity on record_entity_link  (cost=0.29..15.66 rows=4 width=39) (actual time=0.002..0.003 rows=5 loops=1)
  Index Cond: (entity_id = '845'::smallint)
  Buffers: shared hit=3
Planning Time: 0.014 ms
Execution Time: 0.006 ms
```
