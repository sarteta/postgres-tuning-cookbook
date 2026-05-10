# postgres-tuning-cookbook

[![tests](https://github.com/sarteta/postgres-tuning-cookbook/actions/workflows/tests.yml/badge.svg)](https://github.com/sarteta/postgres-tuning-cookbook/actions/workflows/tests.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) ![Python](https://img.shields.io/badge/python-3.10%2B-blue)

Three patterns and a CLI for the order in which production Postgres
tuning actually pays off:

1. Rank queries by `total_exec_time` and fix the top 3.
2. Find tables autovacuum is failing to reclaim.
3. Drop indexes that are never scanned.

`shared_buffers` math comes after these, not before.

## Install

```bash
pip install postgres-tuning-cookbook
```

## Patterns

| Tool | Pattern doc | When to reach for it |
|---|---|---|
| `pgtune query-cost` | [01-rank-by-cost.md](./patterns/01-rank-by-cost.md) | First touch. Pins the 3 queries to fix. |
| `pgtune autovacuum-stalls` | [02-autovacuum-stalls.md](./patterns/02-autovacuum-stalls.md) | Disk growing, stats stale, dead tuples piling up |
| `pgtune index-bloat` | [03-index-bloat.md](./patterns/03-index-bloat.md) | Writes feel slow, big tables with many indexes |

Each pattern doc has: the SQL behind the tool, a decision tree for
interpreting output, and notes on when the tool's signal is unreliable.

## Example: rank queries

```bash
pgtune query-cost --dsn "$PG_DSN" --top 10
```

```
# Top queries by total_exec_time

| rank | calls  | total (s) | mean (ms) | rows | query                              |
|------|--------|-----------|-----------|------|------------------------------------|
| 1    |  2,134 |  4,820    |  2,259    | 1.2M | SELECT * FROM events WHERE ts > $1 |
| 2    |    847 |  1,910    |  2,256    |   12 | SELECT count(*) FROM users JOIN... |
| 3    | 12,400 |    780    |     63    |    1 | SELECT id FROM sessions WHERE...   |
```

Query #1 is burning 4,820 seconds of CPU/IO. An index on `events(ts)`
typically reclaims 80%+ of that.

## Read-only

The tools only read from `pg_stat_statements`, `pg_stat_user_tables`,
and `pg_stat_user_indexes`. They never run `VACUUM`, `REINDEX`,
`EXPLAIN ANALYZE`, or anything that touches user tables. The output
tells you what to look at; the decision is yours.

## Run the tests

```bash
pip install -e ".[dev]"
pytest -q
```

Tests use a `FakeConn`, so no live Postgres is required to validate the
analysers.

## Background

Built from on-call rotations at SocialNet (clients: Banco Galicia and
Banco Supervielle, ISO 27001 migration), where the slow-Postgres
incidents that mattered were always one of: missing index, autovacuum
falling behind, or unused indexes thrashing buffer cache. The patterns
here are the ones I checked first because the data backed them.

## Sibling repos

- [`postgres-migration-safety`](https://github.com/sarteta/postgres-migration-safety) -- linter for unsafe migrations (CREATE INDEX without CONCURRENTLY etc.)
- [`postgres-incident-toolkit`](https://github.com/sarteta/postgres-incident-toolkit) -- incident response CLI
- [`postgres-production-playbook`](https://github.com/sarteta/postgres-production-playbook) -- diagnostic SQL keyed to symptom
- [`mcp-postgres-doctor`](https://github.com/sarteta/mcp-postgres-doctor) -- same scanners over MCP

MIT (c) 2026 Santiago Arteta
