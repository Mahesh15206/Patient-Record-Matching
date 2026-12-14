-- candidate retrieval for one record by bk_phone (index ix_sr_bk_phone)
SELECT record_id FROM source_record WHERE bk_phone = %(value)s
