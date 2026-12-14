-- Immutable source records: insert only, never updated.
CREATE TABLE IF NOT EXISTS source_record (
  record_id          TEXT PRIMARY KEY,
  source             TEXT NOT NULL,
  batch_id           TEXT NOT NULL,
  raw                JSONB NOT NULL,
  first_name         TEXT,
  middle_name        TEXT,
  last_name          TEXT,
  full_name          TEXT,
  name_tokens_sorted TEXT,
  first_canonical    TEXT,
  first_metaphone    TEXT,
  last_metaphone     TEXT,
  dob                DATE CHECK (dob IS NULL OR dob BETWEEN DATE '1900-01-01' AND CURRENT_DATE),
  dob_ambiguous      BOOLEAN NOT NULL DEFAULT FALSE,
  birth_year         SMALLINT CHECK (birth_year IS NULL OR birth_year BETWEEN 1900 AND 2100),
  gender             CHAR(1) NOT NULL DEFAULT 'U' CHECK (gender IN ('M', 'F', 'U')),
  phone              TEXT CHECK (phone IS NULL OR phone ~ '^[0-9]{7,10}$'),
  address_norm       TEXT,
  postcode           TEXT,
  member_no_partial  TEXT CHECK (member_no_partial IS NULL OR member_no_partial ~ '^[0-9]+$'),
  record_date        DATE,
  bk_lastmeta_by     TEXT,
  bk_firstmeta_md   TEXT,
  bk_phone           TEXT,
  bk_names       TEXT,
  bk_dob_initials        TEXT,
  bk_member          TEXT,
  bk_post_initials      TEXT,
  loaded_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS entity (
  entity_id   BIGSERIAL PRIMARY KEY,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

-- The primary key on record_id enforces: a record belongs to exactly one entity at a time.
CREATE TABLE IF NOT EXISTS record_entity_link (
  record_id      TEXT PRIMARY KEY REFERENCES source_record (record_id),
  entity_id      BIGINT NOT NULL REFERENCES entity (entity_id),
  confidence     REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  method         TEXT NOT NULL CHECK (method IN ('model', 'rule', 'manual', 'singleton')),
  model_version  TEXT NOT NULL,
  linked_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS candidate_pair (
  record_id_l  TEXT NOT NULL REFERENCES source_record (record_id),
  record_id_r  TEXT NOT NULL REFERENCES source_record (record_id),
  matched_key  TEXT NOT NULL,
  prob         REAL CHECK (prob IS NULL OR prob BETWEEN 0 AND 1),
  PRIMARY KEY (record_id_l, record_id_r, matched_key),
  CHECK (record_id_l < record_id_r)
);

CREATE TABLE IF NOT EXISTS review_queue (
  review_id    BIGSERIAL PRIMARY KEY,
  record_id_l  TEXT NOT NULL REFERENCES source_record (record_id),
  record_id_r  TEXT NOT NULL REFERENCES source_record (record_id),
  prob         REAL NOT NULL CHECK (prob BETWEEN 0 AND 1),
  reason       TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'accepted', 'rejected')),
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (record_id_l, record_id_r),
  CHECK (record_id_l < record_id_r)
);

-- Audit trail for every create / merge / unmerge / relink.
CREATE TABLE IF NOT EXISTS entity_history (
  event_id       BIGSERIAL PRIMARY KEY,
  event_type     TEXT NOT NULL CHECK (event_type IN ('create', 'merge', 'unmerge', 'relink')),
  record_id      TEXT REFERENCES source_record (record_id),
  from_entity    BIGINT,
  to_entity      BIGINT,
  model_version  TEXT,
  reason         TEXT,
  at             TIMESTAMPTZ NOT NULL DEFAULT now()
);
