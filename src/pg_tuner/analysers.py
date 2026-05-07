"""Read-only Postgres tuning analysers.

Each analyser takes a DB-API connection and returns ranked findings.
Analysers NEVER mutate -- they query pg_stat_* and pg_class.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any


@dataclass
class Query:
    rank: int
    query: str
    calls: int
    total_exec_time_ms: float
    mean_exec_time_ms: float
    rows: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Top queries by total_exec_time -- pg_stat_statements required.
# ---------------------------------------------------------------------------
SQL_TOP_BY_TOTAL_TIME = """
SELECT
  query,
  calls,
  total_exec_time AS total_exec_time_ms,
  mean_exec_time  AS mean_exec_time_ms,
  rows
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT %s;
"""


def top_queries_by_cost(conn, limit: int = 10) -> list[Query]:
    """Return the top N queries ranked by total exec time.

    Requires the pg_stat_statements extension. If the extension isn't
    installed, raise -- caller should handle gracefully.
    """
    out: list[Query] = []
    with conn.cursor() as cur:
        cur.execute(SQL_TOP_BY_TOTAL_TIME, (limit,))
        rows = cur.fetchall()
        for i, row in enumerate(rows, start=1):
            query, calls, total_ms, mean_ms, n_rows = row
            out.append(Query(
                rank=i,
                query=(query or "").strip()[:300],
                calls=calls or 0,
                total_exec_time_ms=float(total_ms or 0),
                mean_exec_time_ms=float(mean_ms or 0),
                rows=n_rows or 0,
            ))
    return out


# ---------------------------------------------------------------------------
# Autovacuum stall detection -- tables with dead tuples > 20% live tuples
# AND last_autovacuum > 1 day ago, or never run.
# ---------------------------------------------------------------------------
@dataclass
class AutovacuumStall:
    schema: str
    table: str
    n_live: int
    n_dead: int
    dead_pct: float
    last_autovacuum: str | None
    autovacuum_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SQL_AUTOVACUUM_STALLS = """
SELECT
  schemaname,
  relname,
  n_live_tup,
  n_dead_tup,
  CASE WHEN n_live_tup > 0
       THEN round(100.0 * n_dead_tup / n_live_tup, 2)
       ELSE 0 END AS dead_pct,
  last_autovacuum,
  autovacuum_count
FROM pg_stat_user_tables
WHERE n_dead_tup > %s
  AND (n_live_tup = 0 OR n_dead_tup::float / NULLIF(n_live_tup, 0) > %s)
ORDER BY n_dead_tup DESC
LIMIT 30;
"""


def autovacuum_stalls(
    conn,
    min_dead_tuples: int = 1000,
    dead_to_live_ratio: float = 0.2,
) -> list[AutovacuumStall]:
    """Tables with high dead tuple counts that autovacuum isn't reclaiming."""
    out: list[AutovacuumStall] = []
    with conn.cursor() as cur:
        cur.execute(SQL_AUTOVACUUM_STALLS, (min_dead_tuples, dead_to_live_ratio))
        for row in cur.fetchall():
            schema, table, live, dead, pct, last_av, av_count = row
            out.append(AutovacuumStall(
                schema=schema, table=table,
                n_live=live or 0, n_dead=dead or 0,
                dead_pct=float(pct or 0),
                last_autovacuum=str(last_av) if last_av else None,
                autovacuum_count=av_count or 0,
            ))
    return out


# ---------------------------------------------------------------------------
# Index bloat -- indexes that have grown but aren't being scanned
# (idx_scan = 0 over a long period suggests they're dead weight)
# ---------------------------------------------------------------------------
@dataclass
class IndexCandidate:
    schema: str
    table: str
    index: str
    size_bytes: int
    idx_scan: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SQL_UNUSED_INDEXES = """
SELECT
  s.schemaname,
  s.relname,
  s.indexrelname,
  pg_relation_size(s.indexrelid) AS size_bytes,
  s.idx_scan
FROM pg_stat_user_indexes s
WHERE s.idx_scan = %s
  AND pg_relation_size(s.indexrelid) > %s
ORDER BY size_bytes DESC
LIMIT 30;
"""


def unused_indexes(
    conn,
    min_size_bytes: int = 10_000_000,  # 10 MB minimum
) -> list[IndexCandidate]:
    """Indexes never scanned that are taking buffer cache space."""
    out: list[IndexCandidate] = []
    with conn.cursor() as cur:
        cur.execute(SQL_UNUSED_INDEXES, (0, min_size_bytes))
        for row in cur.fetchall():
            schema, table, index, size_bytes, idx_scan = row
            out.append(IndexCandidate(
                schema=schema, table=table, index=index,
                size_bytes=size_bytes or 0, idx_scan=idx_scan or 0,
            ))
    return out
