# AI usage

## Tools used
- Member 1: Claude (planning, code generation, review), run against a local PostgreSQL with tests after every step.
- Member 2: _…_

## Where the agent was wrong and how we caught it

### Member 1 (data layer)
1. **Blocking keys missed 9% of true matches.** The agent's first set of keys looked reasonable but reached only
   90.7% recall on labelled data. We measured recall per key, printed the missed pairs, and saw two patterns
   (swapped names with a nickname or typo; birth year off by one). We replaced three keys with year-free,
   swap- and nickname-tolerant versions: 98.2%.
2. **Wrong claim in the docs about the query plan.** The agent wrote that the full-table candidate join uses
   hash joins and not the blocking indexes. We ran `EXPLAIN` on the actual query: it uses an index-only scan
   and an index scan on `ix_sr_bk_phone`. The doc was corrected to match the plan.
3. **Plan script reported "9 of 8 partitions scanned".** The impossible number exposed a regex that counted
   PostgreSQL's table aliases as extra partitions. Fixed to count only the table after `Scan ... on`.
4. **Test data hit its own junk filter.** The phone number used in tests (9876543210) was on the agent's list of
   junk numbers, so the test failed; we changed the fixture, keeping the junk filter.
5. **Synthetic generator crashed on 29 February** when shifting a birth year; found on the first full run.

### Member 2
_…_
