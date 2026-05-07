# Pattern #1 — Rank queries by total cost first

The single highest-leverage move when inheriting a slow Postgres.

## Context

You're paged because a database is slow. You SSH in, run `top`, see CPU
pegged, and you're tempted to start guessing — increase `shared_buffers`,
add a connection pooler, scale up. **Don't.**

The slowness almost always traces to **a small number of queries
consuming a large fraction of the budget**. Pareto applies brutally
in production Postgres: 3-5 queries account for 80%+ of the load. Your
job is to find them, then fix them.

## How

Postgres ships an extension called `pg_stat_statements` that tracks
cumulative execution stats per parameterized query. **Enable it in
production**:

```ini
# postgresql.conf
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.max = 10000
pg_stat_statements.track = top
```

Restart, then in any database:

```sql
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
```

Wait some hours of production traffic, then ask:

```sql
SELECT
  query,
  calls,
  total_exec_time / 1000 AS total_sec,
  mean_exec_time AS mean_ms,
  rows
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 10;
```

Or use the bundled tool:

```bash
pgtune query-cost --dsn "$PG_DSN" --top 10
```

Output:

```
| rank | calls | total (s) | mean (ms) | rows | query                              |
|------|-------|-----------|-----------|------|------------------------------------|
| 1    | 2,134 | 4,820     | 2,259     | 1.2M | SELECT * FROM events WHERE ts > $1 |
```

## Decision tree

For each top query:

| Symptom | Action |
|---|---|
| `mean_ms` high + `calls` low + `rows` huge | Probably a missing index — look at `WHERE` columns |
| `mean_ms` high + `calls` high + `rows` small | Bad join, full scan, or missing covering index |
| `mean_ms` low + `calls` very high | Cache the result upstream OR move to read replica |
| Repeats with different parameter shapes | The app is generating ad-hoc SQL — push to a parametrized query |

## What NOT to do at this step

- Don't tune `shared_buffers` yet. You don't have the data.
- Don't add a connection pooler. Connection saturation is a symptom, not the disease.
- Don't `EXPLAIN ANALYZE` everything — that's slow on prod and you've already got the rank.

## When this fails

`pg_stat_statements` resets on Postgres restart. If your DB restarts
frequently, the report is incomplete. Reset deliberately after a
controlled tuning change to measure the delta:

```sql
SELECT pg_stat_statements_reset();
```

## Related

- Pattern #2 — Autovacuum stall detection (if writes outpace cleanup)
- Pattern #3 — Index bloat and unused indexes
