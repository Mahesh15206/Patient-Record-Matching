# fuzzy_name

Index: `ix_sr_fullname_trgm` · sample value: `xit k chad` · median of 5 runs

```sql
SELECT record_id, similarity(full_name, %(value)s) AS sim
FROM source_record
WHERE full_name %% %(value)s
ORDER BY sim DESC
LIMIT 50
```

## Before (index dropped): 190.22 ms

```
Limit  (cost=18194.06..18195.93 rows=16 width=24) (actual time=189.341..189.878 rows=32 loops=1)
  Buffers: shared hit=7817 read=8420
  ->  Gather Merge  (cost=18194.06..18195.93 rows=16 width=24) (actual time=189.339..189.871 rows=32 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=7817 read=8420
        ->  Sort  (cost=17194.04..17194.06 rows=8 width=24) (actual time=181.981..181.983 rows=11 loops=3)
              Sort Key: (similarity(full_name, 'xit k chad'::text)) DESC
              Sort Method: quicksort  Memory: 25kB
              Buffers: shared hit=7817 read=8420
              Worker 0:  Sort Method: quicksort  Memory: 25kB
              Worker 1:  Sort Method: quicksort  Memory: 25kB
              ->  Parallel Seq Scan on source_record  (cost=0.00..17193.92 rows=8 width=24) (actual time=10.477..181.898 rows=11 loops=3)
                    Filter: (full_name % 'xit k chad'::text)
                    Rows Removed by Filter: 65967
                    Buffers: shared hit=7743 read=8420
Planning Time: 0.466 ms
Execution Time: 189.903 ms
```

## After (with index): 10.66 ms

```
Limit  (cost=1419.70..1419.75 rows=19 width=24) (actual time=10.521..10.528 rows=32 loops=1)
  Buffers: shared hit=1246
  ->  Sort  (cost=1419.70..1419.75 rows=19 width=24) (actual time=10.516..10.519 rows=32 loops=1)
        Sort Key: (similarity(full_name, 'xit k chad'::text)) DESC
        Sort Method: quicksort  Memory: 27kB
        Buffers: shared hit=1246
        ->  Bitmap Heap Scan on source_record  (cost=1344.96..1419.30 rows=19 width=24) (actual time=7.536..10.500 rows=32 loops=1)
              Recheck Cond: (full_name % 'xit k chad'::text)
              Rows Removed by Index Recheck: 1174
              Heap Blocks: exact=865
              Buffers: shared hit=1246
              ->  Bitmap Index Scan on ix_sr_fullname_trgm  (cost=0.00..1344.96 rows=19 width=0) (actual time=7.338..7.338 rows=1206 loops=1)
                    Index Cond: (full_name % 'xit k chad'::text)
                    Buffers: shared hit=381
Planning:
  Buffers: shared hit=1
Planning Time: 0.460 ms
Execution Time: 10.548 ms
```
