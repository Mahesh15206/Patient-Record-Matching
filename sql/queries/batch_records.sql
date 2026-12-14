-- records of one load batch (index ix_sr_batch)
SELECT record_id FROM source_record WHERE batch_id = %(value)s
