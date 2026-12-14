-- oldest open review items (partial index ix_review_open)
SELECT review_id, record_id_l, record_id_r, prob, reason
FROM review_queue
WHERE status = 'open'
ORDER BY created_at
LIMIT 50
