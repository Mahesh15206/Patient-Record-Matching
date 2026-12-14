# Known limitations

Measured on the synthetic data described in [`DATA.md`](../DATA.md); numbers refresh with `make blocking-report`
and `make evaluate`.

## Data

- **Synthetic only.** The noise is what we chose to generate (see `DATA.md` → gaps). Real registries have
  transliteration variants, clustered per-source errors and household-shared contact details that are not
  modelled, so real-world accuracy will be lower than the numbers here.
- **Email is thin evidence.** Only the hospital source carries it (14% of records); its blocking key finds 32 true
  pairs no other key finds.

## Blocking (candidate generation)

- **2.65% of true matching pairs are never generated** (recall 97.35% on history + dev). The pair model cannot
  recover them. Most are *sparse records* (name only, no DOB / phone / address) whose name also has a typo or is
  an initial, so only the sorted-name key could catch them and it does not.
- **Very common names are skipped per key.** A block larger than 300 records is ignored for that key; those
  records rely on the other keys.
- **Candidate volume.** History + dev produce 4.1M candidate pairs, mostly from the two name keys; scoring is
  chunked, but a much larger registry would need a tighter cap or a second blocking pass.

## Matching and grouping

- **Lookalikes are the main source of false merges**: twins whose first names share an initial, and a son who
  carries his father's first name at the same address, differ in only one or two fields. Pairs like these are
  routed to the review queue when the score is uncertain, but some are linked automatically.
- **Groups are only as good as the weakest link.** Clustering splits risky components, but a chain of
  individually confident wrong links can still merge two people.
- **Records that differ in every field except a nickname and an old address** (moved house, changed phone,
  nickname used) are often left unlinked: the evidence is genuinely weak.

## Data layer

- **One PostgreSQL node.** Partitioning is demonstrated on a copy (`make plans`), not applied to the main table:
  at ~200k rows a partial B-tree answers every lookup in under 0.05 ms.
- **Every insert maintains 11 indexes** on `source_record` (primary key, 8 blocking keys, trigram, batch). Bulk
  loads of many millions of rows should drop and rebuild them.
- **Planner statistics** are refreshed with `ANALYZE` after every load; without it the first batch-scoped
  blocking query after a large load can pick a plan that runs for over 10 minutes.
- **Record ids are trusted to identify a record.** A record id reused with different content is rejected
  (`RecordIdCollision`); callers loading a second data set must namespace ids (prediction does this).

## Serving

- `/match` scores against stored records only; a record never loaded cannot be returned as a match.
- No authentication or rate limiting on the API (local / demo use).
