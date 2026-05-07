# postgres-tuning-cookbook

Production Postgres tuning patterns — distilled from 4 years operating
Postgres at banking-grade load (Banco Galicia + Banco Supervielle, ISO
27001) and supporting on-call rotations.

If you're an SRE/DBA who inherited a slow Postgres in production, this
cookbook gives you the order of operations that actually moves needles:
**rank cost first, fix the top 3 queries, then go after autovacuum
bloat, then tune planner constants — in that order.** Most "Postgres
tuning" guides flip this and waste days on `shared_buffers` math while
a `SEQ SCAN` on a 50M row table eats the I/O budget.

## What's here

```
patterns/         Markdown deep-dives — production lessons
src/pg_tuner/     Working CLI tools (one per pattern)
tests/            Tests with FakeConn — no live DB needed to pass
```

| Tool | Pattern | Use when |
|---|---|---|
| `pgtune query-cost` | [Rank queries by total cost](./patterns/01-rank-by-cost.md) | First thing every time. Tells you the 3 queries to fix. |
| `pgtune autovacuum-stalls` | [Find tables autovacuum can't keep up with](./patterns/02-autovacuum-stalls.md) | Disk filling unexpectedly, stale stats |
| `pgtune index-bloat` | [Detect bloated indexes wasting buffer cache](./patterns/03-index-bloat.md) | Slow random reads, big indexes |

## Quick start

```bash
pip install postgres-tuning-cookbook
# or:
pip install git+https://github.com/sarteta/postgres-tuning-cookbook

# Top 10 most expensive queries, ranked by total_exec_time
pgtune query-cost \
  --dsn "postgresql://oncall:***@db-prod.internal:5432/app" \
  --top 10
```

Output:

```
# Top queries by total_exec_time

| rank | calls | total (s) | mean (ms) | rows | query                                      |
|------|-------|-----------|-----------|------|--------------------------------------------|
| 1    | 2,134 | 4,820     | 2,259     | 1.2M | SELECT * FROM events WHERE ts > $1 ORDER...|
| 2    |   847 | 1,910     | 2,256     |   12 | SELECT count(*) FROM users JOIN events ... |
| 3    |12,400 |   780     |    63     |    1 | SELECT id FROM sessions WHERE token = $1   |
...
```

That report tells you exactly what to fix. **Query #1 is consuming
4.8k seconds of CPU/IO** — adding an index on `events(ts)` would likely
reclaim 80%+ of that.

## Why it's different from the typical Postgres tuning guide

Most guides start with:

1. Measure server resources.
2. Tune `shared_buffers`, `work_mem`, `effective_cache_size`.
3. Adjust `random_page_cost`.

**That's the wrong order.** I've never been on-call for a Postgres
performance incident where the answer was "shared_buffers". The answer
was always one of:

1. A query is missing an index. (95% of cases)
2. Autovacuum is being out-paced by writes. (4%)
3. Connection pool is saturated. (1%)

This cookbook walks the right order. Patterns are concrete: each one
has a tool you can run, an example output, and a clear "if this then
that" decision tree.

## Sibling projects

- [`postgres-incident-toolkit`](https://github.com/sarteta/postgres-incident-toolkit) — incident response CLI (long queries, lock waits, replication lag)
- [`mcp-postgres-doctor`](https://github.com/sarteta/mcp-postgres-doctor) — same scanners exposed as MCP tools so a Claude session can run them mid-conversation
- [`postgres-production-playbook`](https://github.com/sarteta/postgres-production-playbook) — diagnostic SQL queries indexed by symptom

## Safety

All tools are **read-only**. They query `pg_stat_statements`, `pg_stat_user_tables`, `pg_stat_user_indexes`, `pg_class`. They will not run `VACUUM`, `REINDEX`, or `EXPLAIN ANALYZE` on your tables — they tell you which queries to look at, you decide.

## License

MIT (c) 2026 Santiago Arteta
