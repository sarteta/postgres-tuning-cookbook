# Pattern #3 -- Detect unused indexes wasting buffer cache

Indexes that exist but are never scanned. Each one steals buffer cache
on every write to its table -- for zero read benefit.

## Context

Indexes are not free. Every `INSERT`, `UPDATE`, and `DELETE` on a table
must update every index on that table. An index that no query uses is
pure overhead:

- Every write pays the cost
- Every backup ships its bytes
- It occupies buffer cache that real indexes need
- It blocks `VACUUM` from completing as fast

In old Postgres deployments I've inherited, it was common to find tables
with 8 indexes where only 2 were actually used. Removing the dead 6 cut
write latency by 30%+.

## How

`pg_stat_user_indexes.idx_scan` counts how many times each index has been
used since the last stats reset. An index with `idx_scan = 0` for a
representative window of production traffic is a deletion candidate:

```sql
SELECT
  schemaname,
  relname AS table,
  indexrelname AS index,
  pg_size_pretty(pg_relation_size(indexrelid)) AS size,
  idx_scan
FROM pg_stat_user_indexes
WHERE idx_scan = 0
  AND pg_relation_size(indexrelid) > 10 * 1024 * 1024  -- > 10 MB
ORDER BY pg_relation_size(indexrelid) DESC
LIMIT 30;
```

Or:

```bash
pgtune index-bloat --dsn "$PG_DSN" --min-size-mb 10
```

Output:

```
| schema.table      | index                  | size MB | scans |
|-------------------|------------------------|---------|-------|
| public.events     | events_legacy_idx      | 50.0    | 0     |
| public.users      | users_email_old_idx    | 12.0    | 0     |
```

## Decision tree

| Pattern | Likely cause | Action |
|---|---|---|
| Index name has `_old`, `_legacy`, `_v1` | Migration debt | Drop after confirming no app references it by name |
| Index on column nobody filters by | Speculative -- built "in case" | Drop |
| `idx_scan = 0` BUT used by a unique constraint | Required for integrity | Keep -- `idx_scan` doesn't count constraint enforcement |
| `idx_scan = 0` for < 24h | Stats too fresh | Wait, re-run after a full traffic cycle |

## Required: confirm before dropping

Two checks before any `DROP INDEX`:

1. **Confirm `pg_stat_user_indexes` has been collecting long enough.**
   Check `pg_postmaster_start_time()` -- if Postgres restarted yesterday,
   `idx_scan` only reflects yesterday's traffic.
2. **Search the application codebase for the index name.** Some ORMs
   reference indexes by name in query hints. Rare, but it bites.

```sql
SELECT pg_postmaster_start_time();
```

If the cluster has been up for 7+ days of typical traffic, stats are
trustworthy. Less than 24h, you're guessing.

## Drop concurrently

When you do drop, use `DROP INDEX CONCURRENTLY` -- a regular `DROP INDEX`
takes an `ACCESS EXCLUSIVE` lock on the table:

```sql
DROP INDEX CONCURRENTLY public.events_legacy_idx;
```

`CONCURRENTLY` waits for transactions to drain rather than blocking them.
Slower wall-clock but zero impact on production.

## Reset to measure delta

After dropping a batch of indexes, reset stats and re-measure write
latency a week later:

```sql
SELECT pg_stat_reset();
```

If the reduction in average INSERT/UPDATE time is what you expected,
your model of "this index was overhead" was correct. If not, you may
have dropped indexes used by infrequent but important queries -- restore
from your migration history.

## When this fails

`pg_stat_user_indexes.idx_scan` does NOT increment for:

- Constraint enforcement (PRIMARY KEY, UNIQUE)
- Foreign key validation lookups (in some Postgres versions)

So an index with `idx_scan = 0` that backs a `UNIQUE` constraint is
still doing real work. Cross-check with `pg_index.indisunique` and
`pg_constraint`:

```sql
SELECT i.indexrelid::regclass, i.indisunique, c.conname
FROM pg_index i
LEFT JOIN pg_constraint c ON c.conindid = i.indexrelid
WHERE i.indexrelid::regclass::text = 'public.events_legacy_idx';
```

## Related

- Pattern #1 -- Rank queries by total cost
- Pattern #2 -- Autovacuum stall detection
