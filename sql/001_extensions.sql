CREATE EXTENSION IF NOT EXISTS pg_trgm;        -- trigram similarity + GIN index for fuzzy names
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;  -- dmetaphone / levenshtein for ad-hoc SQL checks
