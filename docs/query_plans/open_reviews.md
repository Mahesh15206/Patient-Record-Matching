# open_reviews

Index: `ix_review_open` · sample value: `None` · median of 5 runs

```sql
SELECT review_id, record_id_l, record_id_r, prob, reason
FROM review_queue
WHERE status = 'open'
ORDER BY created_at
LIMIT 50
```

## Before (index dropped): 17.69 ms

```
Limit  (cost=5456.56..5462.31 rows=50 width=68) (actual time=12.420..15.765 rows=50 loops=1)
  Buffers: shared hit=2837
  ->  Gather Merge  (cost=5456.56..6103.78 rows=5628 width=68) (actual time=12.418..15.756 rows=50 loops=1)
        Workers Planned: 1
        Workers Launched: 1
        Buffers: shared hit=2837
        ->  Sort  (cost=4456.55..4470.62 rows=5628 width=68) (actual time=10.437..10.441 rows=44 loops=2)
              Sort Key: created_at
              Sort Method: top-N heapsort  Memory: 36kB
              Buffers: shared hit=2837
              Worker 0:  Sort Method: top-N heapsort  Memory: 36kB
              ->  Parallel Seq Scan on review_queue  (cost=0.00..4269.59 rows=5628 width=68) (actual time=0.011..9.306 rows=4986 loops=2)
                    Filter: (status = 'open'::text)
                    Rows Removed by Filter: 95014
                    Buffers: shared hit=2799
Planning Time: 0.140 ms
Execution Time: 15.793 ms
```

## After (with index): 0.04 ms

```
Limit  (cost=0.29..60.32 rows=50 width=68) (actual time=0.005..0.027 rows=50 loops=1)
  Buffers: shared hit=52
  ->  Index Scan using ix_review_open on review_queue  (cost=0.29..11487.39 rows=9567 width=68) (actual time=0.005..0.022 rows=50 loops=1)
        Buffers: shared hit=52
Planning Time: 0.025 ms
Execution Time: 0.035 ms
```
