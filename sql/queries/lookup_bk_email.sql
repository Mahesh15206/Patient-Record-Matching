-- candidate retrieval for one record by email (index ix_sr_bk_email, added by migration 005)
SELECT record_id FROM source_record WHERE bk_email = %(value)s
