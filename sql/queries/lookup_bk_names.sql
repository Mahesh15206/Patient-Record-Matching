-- candidate retrieval for one record by bk_names (index ix_sr_bk_names)
SELECT record_id FROM source_record WHERE bk_names = %(value)s
