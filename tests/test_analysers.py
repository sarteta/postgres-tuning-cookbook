"""Test analysers against fakes -- no live DB needed."""
from pg_tuner.analysers import (
    top_queries_by_cost,
    autovacuum_stalls,
    unused_indexes,
)


class FakeCursor:
    def __init__(self, rows): self._rows = rows
    def execute(self, sql, params=None): pass
    def fetchall(self): return self._rows
    def __enter__(self): return self
    def __exit__(self, *a): pass


class FakeConn:
    def __init__(self, rows): self._r = rows
    def cursor(self): return FakeCursor(self._r)


def test_top_queries_ranks_by_total_time():
    rows = [
        ("SELECT * FROM big_table WHERE x = $1", 1000, 4_800_000.0, 4_800.0, 1_200_000),
        ("SELECT count(*) FROM users", 500, 1_200_000.0, 2_400.0, 1),
        ("SELECT id FROM sessions WHERE token = $1", 12_000, 800_000.0, 67.0, 1),
    ]
    conn = FakeConn(rows)
    out = top_queries_by_cost(conn, limit=10)
    assert len(out) == 3
    assert out[0].rank == 1
    assert out[0].calls == 1000
    assert out[0].total_exec_time_ms == 4_800_000
    assert out[2].calls == 12_000


def test_top_queries_truncates_long_sql():
    long_sql = "SELECT " + ", ".join(f"col{i}" for i in range(100)) + " FROM t"
    rows = [(long_sql, 1, 100.0, 100.0, 1)]
    conn = FakeConn(rows)
    out = top_queries_by_cost(conn)
    assert len(out[0].query) <= 300


def test_autovacuum_stalls_returns_objects():
    import datetime as dt
    rows = [
        ("public", "events", 1_000_000, 250_000, 25.0,
         dt.datetime(2026, 5, 1, 12, 0, 0), 2),
        ("audit", "logs", 500, 5000, 1000.0, None, 0),
    ]
    conn = FakeConn(rows)
    out = autovacuum_stalls(conn)
    assert len(out) == 2
    assert out[0].schema == "public"
    assert out[0].table == "events"
    assert out[0].dead_pct == 25.0
    assert out[1].last_autovacuum is None


def test_unused_indexes_returns_objects():
    rows = [
        ("public", "events", "events_legacy_idx", 50_000_000, 0),
        ("public", "users", "users_email_old_idx", 12_000_000, 0),
    ]
    conn = FakeConn(rows)
    out = unused_indexes(conn)
    assert len(out) == 2
    assert out[0].size_bytes == 50_000_000
    assert out[0].idx_scan == 0
    assert out[0].index == "events_legacy_idx"


def test_unused_indexes_empty():
    conn = FakeConn([])
    assert unused_indexes(conn) == []
