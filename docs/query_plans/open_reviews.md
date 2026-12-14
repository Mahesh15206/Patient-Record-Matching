# open_reviews

Index: `ix_review_open` · sample value: `None` · median of 5 runs

```sql
SELECT review_id, record_id_l, record_id_r, prob, reason
FROM review_queue
WHERE status = 'open'
ORDER BY created_at
LIMIT 50
```

## Before (index dropped): 1.31 ms

```
Limit  (cost=250.25..250.37 rows=50 width=141) (actual time=1.172..1.179 rows=50 loops=1)
  Buffers: shared hit=82
  ->  Sort  (cost=250.25..259.45 rows=3680 width=141) (actual time=1.171..1.174 rows=50 loops=1)
        Sort Key: created_at
        Sort Method: top-N heapsort  Memory: 37kB
        Buffers: shared hit=82
        ->  Seq Scan on review_queue  (cost=0.00..128.00 rows=3680 width=141) (actual time=0.003..0.522 rows=3680 loops=1)
              Filter: (status = 'open'::text)
              Buffers: shared hit=82
Planning Time: 0.033 ms
Execution Time: 1.190 ms
```

## After (with index): 0.02 ms

```
Limit  (cost=0.28..2.46 rows=50 width=141) (actual time=0.004..0.014 rows=50 loops=1)
  Buffers: shared hit=4
  ->  Index Scan using ix_review_open on review_queue  (cost=0.28..160.48 rows=3680 width=141) (actual time=0.003..0.010 rows=50 loops=1)
        Buffers: shared hit=4
Planning Time: 0.021 ms
Execution Time: 0.021 ms
```
