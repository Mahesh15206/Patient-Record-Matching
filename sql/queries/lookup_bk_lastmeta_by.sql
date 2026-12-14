-- candidate retrieval for one record by bk_lastmeta_by (index ix_sr_bk_lastmeta_by)
SELECT record_id FROM source_record WHERE bk_lastmeta_by = %(value)s
