-- fuzzy name retrieval (index ix_sr_fullname_trgm); run after SELECT set_limit(0.45)
SELECT record_id, similarity(full_name, %(value)s) AS sim
FROM source_record
WHERE full_name %% %(value)s
ORDER BY sim DESC
LIMIT 50
