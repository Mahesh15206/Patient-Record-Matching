-- Partitioning design demo (stretch). Not loaded at start-up: run with `make partition-demo`.
--
-- source_record_part is a copy of source_record hash-partitioned on the main blocking key into 8 partitions.
-- * Speeds up: lookups and the self-join on bk_lastmeta_by touch one partition (partition pruning), and
--   the 8 per-partition joins can run in parallel; each partition's index is 1/8 the size.
-- * Costs: lookups on any other key (phone, names, DOB...) must scan all 8 partitions; record_id can no
--   longer be a primary key on its own (a partitioned table's unique keys must include the partition
--   key), so uniqueness is enforced by the loader; true matches whose surnames hash to different
--   partitions are only found by the other keys.
DROP TABLE IF EXISTS source_record_part;

CREATE TABLE source_record_part (LIKE source_record INCLUDING DEFAULTS INCLUDING CONSTRAINTS)
  PARTITION BY HASH (bk_lastmeta_by);

DO $$
BEGIN
  FOR i IN 0..7 LOOP
    EXECUTE format('CREATE TABLE source_record_part_%s PARTITION OF source_record_part
                    FOR VALUES WITH (MODULUS 8, REMAINDER %s)', i, i);
  END LOOP;
END $$;

CREATE INDEX ix_srp_bk_lastmeta_by ON source_record_part (bk_lastmeta_by);
CREATE INDEX ix_srp_bk_phone       ON source_record_part (bk_phone) WHERE bk_phone IS NOT NULL;

INSERT INTO source_record_part SELECT * FROM source_record;
ANALYZE source_record_part;
