-- candidate retrieval for one record by bk_member (index ix_sr_bk_member)
SELECT record_id FROM source_record WHERE bk_member = %(value)s
