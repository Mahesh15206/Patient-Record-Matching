-- Every index here is used by a query in sql/queries/ and backed by a before/after plan in docs/query_plans/.
-- Partial indexes skip NULL keys (many records lack a phone or member number), which keeps them small.

-- Blocking-key lookups: single-record candidate retrieval (API /match, incremental linking)
CREATE INDEX IF NOT EXISTS ix_sr_bk_lastmeta_by   ON source_record (bk_lastmeta_by)   WHERE bk_lastmeta_by IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_firstmeta_md  ON source_record (bk_firstmeta_md)  WHERE bk_firstmeta_md IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_phone         ON source_record (bk_phone)         WHERE bk_phone IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_names         ON source_record (bk_names)         WHERE bk_names IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_dob_initials  ON source_record (bk_dob_initials)  WHERE bk_dob_initials IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_member        ON source_record (bk_member)        WHERE bk_member IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sr_bk_post_initials ON source_record (bk_post_initials) WHERE bk_post_initials IS NOT NULL;

-- Fuzzy name retrieval: full_name % 'query' (pg_trgm)
CREATE INDEX IF NOT EXISTS ix_sr_fullname_trgm    ON source_record USING GIN (full_name gin_trgm_ops);

-- Batch-scoped blocking and loading checks
CREATE INDEX IF NOT EXISTS ix_sr_batch            ON source_record (batch_id);

-- All records of an entity (API /entities/{id}, merges)
CREATE INDEX IF NOT EXISTS ix_link_entity         ON record_entity_link (entity_id);

-- Open review items, oldest first (API /review-queue)
CREATE INDEX IF NOT EXISTS ix_review_open         ON review_queue (created_at) WHERE status = 'open';
