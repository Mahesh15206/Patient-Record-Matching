-- Kickoff requirement (data-layer change): the 5th source (hospital) brings one extra field, email.
-- Added as a migration on top of 002/003. No existing table, column or index is rewritten; older rows get
-- NULL, which the partial index skips. Safe to re-run.

ALTER TABLE source_record ADD COLUMN IF NOT EXISTS email TEXT;
ALTER TABLE source_record ADD COLUMN IF NOT EXISTS bk_email TEXT;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'source_record_email_check') THEN
    ALTER TABLE source_record ADD CONSTRAINT source_record_email_check
      CHECK (email IS NULL OR email ~ '^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$');
  END IF;
END $$;

-- New query pattern: candidate lookup by email (candidates_for_record, sql/queries/lookup_bk_email.sql)
CREATE INDEX IF NOT EXISTS ix_sr_bk_email ON source_record (bk_email) WHERE bk_email IS NOT NULL;
