-- all records of one entity (index ix_link_entity)
SELECT record_id, confidence FROM record_entity_link WHERE entity_id = %(value)s
