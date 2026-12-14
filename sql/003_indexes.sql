-- Every index here must be used by a query in sql/queries/ and backed by a before/after plan in docs/query_plans/.
-- Partial indexes skip NULL keys, which keeps them small.

CREATE INDEX IF NOT EXISTS ix_sr_bk_lastmeta_by   ON source_record (bk_lastmeta_by)   WHERE bk_lastmeta_by IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_firstmeta_dob ON source_record (bk_firstmeta_dob) WHERE bk_firstmeta_dob IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_phone         ON source_record (bk_phone)         WHERE bk_phone IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_tokens_by     ON source_record (bk_tokens_by)     WHERE bk_tokens_by IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_member        ON source_record (bk_member)        WHERE bk_member IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_fullname_trgm    ON source_record USING GIN (full_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_sr_batch            ON source_record (batch_id);
CREATE INDEX IF NOT EXISTS ix_link_entity         ON record_entity_link (entity_id);
CREATE INDEX IF NOT EXISTS ix_review_open         ON review_queue (created_at) WHERE status = 'open';
