-- candidate retrieval for one record by bk_post_initials (index ix_sr_bk_post_initials)
SELECT record_id FROM source_record WHERE bk_post_initials = %(value)s
