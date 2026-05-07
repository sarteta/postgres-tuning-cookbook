# Pattern #2 -- Detect tables autovacuum can't keep up with

The second-most-common cause of mysterious slowness, and the one
that creeps up on you over weeks before it bites.

## Context

Postgres MVCC means every `UPDATE` and `DELETE` leaves dead tuples behind.
Autovacuum normally cleans them up. But when write rate is high enough --
or `autovacuum_vacuum_scale_factor` is left at the 0.2 default on a 100M
row table -- autovacuum falls behind. Symptoms:

- Disk usage growing faster than data growth justifies
- Query plans degrading because the planner has stale stats
- `pg_stat_user_tables.n_dead_tup` growing unbounded
- Random `IO:DataFileRead` waits during what should be index hits

By the time someone notices, the bloated table is 3× its real size and
every query against it is reading garbage pages.

## How

Query `pg_stat_user_tables` for tables with high dead tuple counts
relative to live tuples:

```sql
SELECT
  schemaname,
  relname,
  n_live_tup,
  n_dead_tup,
  round(100.0 * n_dead_tup / NULLIF(n_live_tup, 0), 2) AS dead_pct,
  last_autovacuum,
  autovacuum_count
FROM pg_stat_user_tables
WHERE n_dead_tup > 1000
  AND n_dead_tup::float / NULLIF(n_live_tup, 0) > 0.2
ORDER BY n_dead_tup DESC
LIMIT 30;
```

Or:

```bash
pgtune autovacuum-stalls --dsn "$PG_DSN" --min-dead 1000 --ratio 0.2
```

Output:

```
| schema.table       | live      | dead    | dead % | last autovacuum     |
|--------------------|-----------|---------|--------|---------------------|
| public.events      | 1,000,000 | 250,000 | 25%    | 2026-05-01 12:00:00 |
| audit.logs         | 500       | 5,000   | 1000%  | never               |
```

## Decision tree

| Pattern | What's happening | Action |
|---|---|---|
| `dead_pct > 50%` AND `last_autovacuum` recent | Autovacuum runs but can't catch up | Lower `autovacuum_vacuum_scale_factor` for that table |
| `dead_pct > 50%` AND `last_autovacuum` is null/old | Autovacuum is blocked or disabled | Check `autovacuum_enabled` storage param + long-running transactions |
| Single table dominates | Hot table -- write storm | Tune the table's autovacuum settings, don't touch global |
| Many tables flagged | Global autovacuum is starved | Increase `autovacuum_max_workers`, lower `autovacuum_naptime` |

## Per-table tuning (safer than global)

For a hot table, set per-table autovacuum thresholds instead of changing
global config:

```sql
ALTER TABLE events SET (
  autovacuum_vacuum_scale_factor = 0.05,   -- vacuum at 5% dead instead of 20%
  autovacuum_vacuum_cost_limit = 1000      -- give it more I/O budget
);
```

Why per-table: changing global `autovacuum_vacuum_scale_factor` to 0.05
means *every* table now vacuums at 5%, which can cause unrelated
performance issues. Per-table is surgical.

## What blocks autovacuum

Autovacuum on a table can be silently blocked by:

- A long-running transaction (autovacuum can't reclaim tuples newer than
  the oldest transaction's snapshot)
- A long-held `ACCESS EXCLUSIVE` lock from `ALTER TABLE` or `REINDEX`
- The table having `autovacuum_enabled = false` set as a storage option

Find the oldest transaction holding things back:

```sql
SELECT pid, age(backend_xmin), state, query
FROM pg_stat_activity
WHERE backend_xmin IS NOT NULL
ORDER BY age(backend_xmin) DESC
LIMIT 5;
```

## When this fails

`pg_stat_user_tables.n_dead_tup` is an estimate. After a manual
`VACUUM`, the counter can lag for a few minutes. If you've just
manually vacuumed and the report still shows dead tuples -- wait, then
re-run.

## Related

- Pattern #1 -- Rank queries by total cost (do this first)
- Pattern #3 -- Index bloat and unused indexes
