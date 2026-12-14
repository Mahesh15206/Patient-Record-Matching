# fuzzy_name

Index: `ix_sr_fullname_trgm` · sample value: `nisa devi deshpande` · median of 5 runs

```sql
SELECT record_id, similarity(full_name, %(value)s) AS sim
FROM source_record
WHERE full_name %% %(value)s
ORDER BY sim DESC
LIMIT 50
```

## Before (index dropped): 287.83 ms

```
Limit  (cost=15510.93..15512.56 rows=14 width=16) (actual time=269.507..275.344 rows=50 loops=1)
  Buffers: shared hit=13665
  ->  Gather Merge  (cost=15510.93..15512.56 rows=14 width=16) (actual time=269.505..275.335 rows=50 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=13665
        ->  Sort  (cost=14510.91..14510.92 rows=7 width=16) (actual time=264.601..264.606 rows=39 loops=3)
              Sort Key: (similarity(full_name, 'nisa devi deshpande'::text)) DESC
              Sort Method: quicksort  Memory: 29kB
              Buffers: shared hit=13665
              Worker 0:  Sort Method: quicksort  Memory: 28kB
              Worker 1:  Sort Method: quicksort  Memory: 27kB
              ->  Parallel Seq Scan on source_record  (cost=0.00..14510.81 rows=7 width=16) (actual time=2.074..264.482 rows=60 loops=3)
                    Filter: (full_name % 'nisa devi deshpande'::text)
                    Rows Removed by Filter: 58935
                    Buffers: shared hit=13589
Planning Time: 0.715 ms
Execution Time: 275.374 ms
```

## After (with index): 13.72 ms

```
Limit  (cost=490.60..490.65 rows=17 width=16) (actual time=13.923..13.930 rows=50 loops=1)
  Buffers: shared hit=1868
  ->  Sort  (cost=490.60..490.65 rows=17 width=16) (actual time=13.921..13.925 rows=50 loops=1)
        Sort Key: (similarity(full_name, 'nisa devi deshpande'::text)) DESC
        Sort Method: top-N heapsort  Memory: 30kB
        Buffers: shared hit=1868
        ->  Bitmap Heap Scan on source_record  (cost=423.80..490.26 rows=17 width=16) (actual time=6.326..13.857 rows=180 loops=1)
              Recheck Cond: (full_name % 'nisa devi deshpande'::text)
              Rows Removed by Index Recheck: 2234
              Heap Blocks: exact=1695
              Buffers: shared hit=1868
              ->  Bitmap Index Scan on ix_sr_fullname_trgm  (cost=0.00..423.80 rows=17 width=0) (actual time=6.127..6.128 rows=2414 loops=1)
                    Index Cond: (full_name % 'nisa devi deshpande'::text)
                    Buffers: shared hit=173
Planning:
  Buffers: shared hit=1
Planning Time: 0.568 ms
Execution Time: 13.954 ms
```
