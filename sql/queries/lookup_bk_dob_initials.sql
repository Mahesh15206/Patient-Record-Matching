-- candidate retrieval for one record by bk_dob_initials (index ix_sr_bk_dob_initials)
SELECT record_id FROM source_record WHERE bk_dob_initials = %(value)s
