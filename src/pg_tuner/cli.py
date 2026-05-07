"""pgtune CLI -- query-cost / autovacuum-stalls / index-bloat subcommands."""
from __future__ import annotations

import argparse
import sys

from .analysers import (
    top_queries_by_cost,
    autovacuum_stalls,
    unused_indexes,
)


def _connect(dsn: str):
    try:
        import psycopg
    except ImportError:
        raise SystemExit("psycopg required. `pip install 'psycopg[binary]'`")
    return psycopg.connect(dsn, autocommit=True)


def _cmd_query_cost(args) -> int:
    with _connect(args.dsn) as conn:
        try:
            queries = top_queries_by_cost(conn, limit=args.top)
        except Exception as e:
            print(f"# error -- pg_stat_statements likely missing: {e}",
                  file=sys.stderr)
            return 2

    if not queries:
        print("# no queries returned (empty pg_stat_statements?)")
        return 0

    print("# Top queries by total_exec_time\n")
    print("| rank | calls | total (s) | mean (ms) | rows | query |")
    print("|------|-------|-----------|-----------|------|-------|")
    for q in queries:
        sql = q.query.replace("|", "\\|").replace("\n", " ")[:80]
        print(f"| {q.rank} | {q.calls:,} | "
              f"{q.total_exec_time_ms/1000:.0f} | {q.mean_exec_time_ms:.0f} | "
              f"{q.rows:,} | {sql} |")
    return 0


def _cmd_autovacuum_stalls(args) -> int:
    with _connect(args.dsn) as conn:
        stalls = autovacuum_stalls(conn,
                                    min_dead_tuples=args.min_dead,
                                    dead_to_live_ratio=args.ratio)
    if not stalls:
        print("# no autovacuum stalls detected")
        return 0
    print("# Autovacuum stall candidates\n")
    print("| schema.table | live | dead | dead % | last autovacuum |")
    print("|---|---:|---:|---:|---|")
    for s in stalls:
        print(f"| {s.schema}.{s.table} | {s.n_live:,} | {s.n_dead:,} | "
              f"{s.dead_pct}% | {s.last_autovacuum or 'never'} |")
    return 0


def _cmd_index_bloat(args) -> int:
    with _connect(args.dsn) as conn:
        idx = unused_indexes(conn, min_size_bytes=args.min_size_mb * 1_000_000)
    if not idx:
        print("# no unused indexes above threshold")
        return 0
    print("# Unused indexes (idx_scan = 0)\n")
    print("| schema.table | index | size MB | scans |")
    print("|---|---|---:|---:|")
    for i in idx:
        size_mb = i.size_bytes / 1_000_000
        print(f"| {i.schema}.{i.table} | {i.index} | "
              f"{size_mb:.1f} | {i.idx_scan} |")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pgtune",
                                description="Postgres tuning patterns")
    sub = p.add_subparsers(dest="cmd", required=True)

    qc = sub.add_parser("query-cost", help="Top queries by total_exec_time")
    qc.add_argument("--dsn", required=True)
    qc.add_argument("--top", type=int, default=10)
    qc.set_defaults(func=_cmd_query_cost)

    av = sub.add_parser("autovacuum-stalls",
                        help="Tables autovacuum is failing to reclaim")
    av.add_argument("--dsn", required=True)
    av.add_argument("--min-dead", type=int, default=1000,
                    help="min dead tuples to consider (default 1000)")
    av.add_argument("--ratio", type=float, default=0.2,
                    help="min dead/live ratio (default 0.2 = 20%%)")
    av.set_defaults(func=_cmd_autovacuum_stalls)

    ib = sub.add_parser("index-bloat", help="Indexes never scanned")
    ib.add_argument("--dsn", required=True)
    ib.add_argument("--min-size-mb", type=int, default=10,
                    help="min index size MB to flag (default 10)")
    ib.set_defaults(func=_cmd_index_bloat)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
