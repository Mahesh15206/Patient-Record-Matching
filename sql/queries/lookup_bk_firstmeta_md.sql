-- candidate retrieval for one record by bk_firstmeta_md (index ix_sr_bk_firstmeta_md)
SELECT record_id FROM source_record WHERE bk_firstmeta_md = %(value)s
