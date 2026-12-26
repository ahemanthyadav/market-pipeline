"""Prediction scorecard (prediction-validation plan, schema 18) — daily job.

Two passes in one run:
1. SNAPSHOT: write today's claims write-once-per-day (DELETE+INSERT only
   today's rows): kind 'screener_rank' (value=rank, aux=composite) for every
   eligible scored symbol, and kind 'valuation_upside' (value=upside_pct,
   aux=fair_value) for every valued symbol. `close` stores the ADJUSTED close
   at snapshot (a record of what was seen; NOT the return base — see RESOLVE).
2. RESOLVE: for every snapshot whose horizon (30/91/182 calendar days) has
   elapsed and that has no outcome row yet, compute the realized adjusted
   forward return and the universe benchmark's return over the same window,
   then INSERT ... ON CONFLICT DO NOTHING (outcomes are write-once).
   The base price is re-read from stock_prices at the snapshot date, NOT taken
   from the snapshot row: adj_close is rewritten backwards on every later split
   or dividend, so a stored absolute level is on a different basis from the
   target bar and would book the adjustment itself as a return (a 2:1 split
   = a fake -50 %). Base and target read in the same run share one basis. The
   stored snapshot close is only the fallback when the base bar is gone.

Prices: stock_prices.adj_close at the latest bar <= the target date (markets
close on weekends; the nearest prior bar is the correct fill). Benchmarks:
index_prices close for ^GSPC / ^CRSLDX (no adjusted series; index levels).
Scheduled after stock-screener (02:15) and stock-valuation (02:10).
"""
from datetime import datetime, timedelta, timezone

import entry_signal
from mdjob import connect, job_run

HORIZONS = (30, 91, 182)
# NIFTYMICROCAP250 benchmarks against the broad Indian market: Yahoo serves no
# history for NIFTY_MICROCAP250.NS (verified 2026-10-27 — one bar), and
# beating the investable broad index is the honest excess-return question.
BENCH = {"SP500": "^GSPC", "NIFTY500": "^CRSLDX", "SP400": "^SP400",
         "SP600": "^SP600", "NIFTYMICROCAP250": "^CRSLDX"}

SNAP_SCORES_SQL = """
    SELECT s.symbol, s.universe, s.rank::float, s.composite, p.adj_close
    FROM stock_scores s
    JOIN LATERAL (
        SELECT adj_close FROM stock_prices
        WHERE symbol = s.symbol AND ts >= s.ts - interval '10 days' AND ts <= s.ts
        ORDER BY ts DESC LIMIT 1) p ON TRUE
    WHERE s.ts = %s AND s.eligible AND s.rank IS NOT NULL
"""

SNAP_VAL_SQL = """
    SELECT v.symbol, v.universe, v.upside_pct, v.fair_value, p.adj_close
    FROM stock_valuations v
    JOIN LATERAL (
        SELECT adj_close FROM stock_prices
        WHERE symbol = v.symbol AND ts >= v.ts - interval '10 days' AND ts <= v.ts
        ORDER BY ts DESC LIMIT 1) p ON TRUE
    WHERE v.ts = %s AND v.fair_value IS NOT NULL
"""

# Phase 2 (/ideas scorecard tracking): inputs for entry_signal.score_universe()
# at valuation run date %s; every hypertable scan is bounded relative to %s (rule 9).
SNAP_ENTRY_SQL = """
    SELECT c.symbol, v.universe, coalesce(c.sector, '_default'),
           coalesce(p.close, v.close), p.adj_close, v.fair_value, v.methods,
           s.value_score, s.quality_score, s.momentum_score, s.eligible,
           m.piotroski_f_score, m.piotroski_f_tested, m.altman_zone, m.operating_accruals,
           d.sma200, d.sma50, d.ret_12_1
    FROM stock_valuations v
    JOIN universe_constituents c ON c.symbol = v.symbol AND c.universe = v.universe
    LEFT JOIN LATERAL (
        SELECT close, adj_close FROM stock_prices
        WHERE symbol = v.symbol AND ts >= v.ts - interval '10 days' AND ts <= v.ts
        ORDER BY ts DESC LIMIT 1) p ON TRUE
    LEFT JOIN LATERAL (
        SELECT value_score, quality_score, momentum_score, eligible FROM stock_scores
        WHERE symbol = v.symbol AND universe = v.universe
          AND ts >= v.ts - interval '7 days' AND ts <= v.ts
        ORDER BY ts DESC LIMIT 1) s ON TRUE
    LEFT JOIN LATERAL (
        SELECT piotroski_f_score, piotroski_f_tested, altman_zone, operating_accruals
        FROM stock_scientific_metrics
        WHERE symbol = v.symbol AND ts >= v.ts - interval '10 days' AND ts <= v.ts
        ORDER BY ts DESC LIMIT 1) m ON TRUE
    LEFT JOIN LATERAL (
        SELECT max(value) FILTER (WHERE metric = 'sma200_ratio') AS sma200,
               max(value) FILTER (WHERE metric = 'sma50_ratio') AS sma50,
               max(value) FILTER (WHERE metric = 'ret_12_1') AS ret_12_1
        FROM (
            SELECT DISTINCT ON (metric) metric, value
            FROM stock_metrics_daily
            WHERE symbol = v.symbol
              AND metric IN ('sma200_ratio', 'sma50_ratio', 'ret_12_1')
              AND ts >= v.ts - interval '10 days' AND ts <= v.ts
            ORDER BY metric, ts DESC
        ) t) d ON TRUE
    WHERE v.ts = %s AND v.fair_value IS NOT NULL
"""

DUE_SQL = """
    SELECT s.kind, s.symbol, s.universe, s.ts, s.close, h.horizon
    FROM prediction_snapshots s
    CROSS JOIN (SELECT unnest(%s::int[]) AS horizon) h
    LEFT JOIN prediction_outcomes o
      ON o.kind = s.kind AND o.symbol = s.symbol AND o.ts = s.ts
     AND o.horizon_days = h.horizon
    WHERE o.symbol IS NULL AND s.close IS NOT NULL AND s.close > 0
      AND s.ts + h.horizon * interval '1 day' <= %s
"""

PX_AT_SQL = """
    SELECT adj_close FROM stock_prices
    WHERE symbol = %s AND ts >= %s - interval '10 days' AND ts <= %s
    ORDER BY ts DESC LIMIT 1
"""

BENCH_AT_SQL = """
    SELECT close FROM index_prices
    WHERE ticker = %s AND ts >= %s - interval '10 days' AND ts <= %s
    ORDER BY ts DESC LIMIT 1
"""


LATEST_TS_SQL = "SELECT max(ts) FROM {table} WHERE ts >= now() - interval '4 days'"

# F11: find recent run dates (last 7 days) that have source rows but no
# prediction_snapshots yet, plus always include the latest run date so today's
# snapshot stays idempotent.
MISSING_TS_SQL = """
    SELECT DISTINCT s.ts
    FROM {table} s
    WHERE s.ts >= now() - interval '7 days'
      AND NOT EXISTS (
          SELECT 1 FROM prediction_snapshots ps
          WHERE ps.kind = %s AND ps.ts = s.ts
      )
    ORDER BY s.ts
"""


def snapshot(conn):
    """Snapshot each source at its latest run day AND backfill any missed days
    within the last 7 days (F11: recovers automatically from a skipped nightly
    run without touching already-recorded write-once snapshot days)."""
    rows = []
    with conn.cursor() as cur:
        for kind, table, sql in (
                ("screener_rank", "stock_scores", SNAP_SCORES_SQL),
                ("valuation_upside", "stock_valuations", SNAP_VAL_SQL)):
            cur.execute(LATEST_TS_SQL.format(table=table))
            latest = cur.fetchone()[0]
            dates = []
            if latest is not None:
                dates.append(latest)
            else:
                print(f"WARN no fresh {table} rows — {kind} latest skipped", flush=True)
            cur.execute(MISSING_TS_SQL.format(table=table), (kind,))
            for (missed_ts,) in cur.fetchall():
                if missed_ts is not None and missed_ts not in dates:
                    dates.append(missed_ts)
            for ts in sorted(dates):
                cur.execute(sql, (ts,))
                rows += [(kind, s, u, ts, v, a, c) for s, u, v, a, c in cur.fetchall()]
        # Phase 2 (/ideas): snapshot daily entry_signal (blended score + BUY/HOLD/SELL code)
        # per universe at the latest valuation date and any missed date in the last 7 days.
        cur.execute(LATEST_TS_SQL.format(table="stock_valuations"))
        latest_val = cur.fetchone()[0]
        entry_dates = [latest_val] if latest_val is not None else []
        cur.execute(MISSING_TS_SQL.format(table="stock_valuations"), ("entry_signal",))
        for (missed_ts,) in cur.fetchall():
            if missed_ts is not None and missed_ts not in entry_dates:
                entry_dates.append(missed_ts)
        for ts in sorted(entry_dates):
            cur.execute(SNAP_ENTRY_SQL, (ts,))
            by_uni = {}
            for rec in cur.fetchall():
                by_uni.setdefault(rec[1], []).append(rec)
            for uni_rows in by_uni.values():
                for s, u, sc, vc, adj in entry_signal.score_universe(uni_rows):
                    rows.append(("entry_signal", s, u, ts, sc, vc, adj))
    if not rows:
        return 0
    with conn.transaction():
        with conn.cursor() as cur:
            for kind, ts in {(r[0], r[3]) for r in rows}:
                cur.execute("DELETE FROM prediction_snapshots "
                            "WHERE kind = %s AND ts = %s", (kind, ts))
            cur.executemany(
                "INSERT INTO prediction_snapshots "
                "(kind, symbol, universe, ts, value, aux, close) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)", rows)
    return len(rows)


def rebased(cur, px_cache, sym, ts, stored):
    """The snapshot-date adj_close on TODAY's adjustment basis (stored value only
    as the fallback when no bar survives near the snapshot date)."""
    key = (sym, ts)
    if key not in px_cache:
        cur.execute(PX_AT_SQL, (sym, ts, ts))
        row = cur.fetchone()
        px_cache[key] = row[0] if row else None
    return px_cache[key] if px_cache[key] else stored


def resolve(conn, today):
    with conn.cursor() as cur:
        cur.execute(DUE_SQL, (list(HORIZONS), today))
        due = cur.fetchall()
    if not due:
        return 0
    out, px_cache, bench_cache = [], {}, {}
    with conn.cursor() as cur:
        for kind, sym, uni, ts, base, horizon in due:
            target = ts + timedelta(days=horizon)
            key = (sym, target)
            if key not in px_cache:
                cur.execute(PX_AT_SQL, (sym, target, target))
                row = cur.fetchone()
                px_cache[key] = row[0] if row else None
            px = px_cache[key]
            if px is None:
                continue  # delisted or no bar yet near the target; retry tomorrow
            base = rebased(cur, px_cache, sym, ts, base)
            if not base or base <= 0:
                continue
            bench = BENCH.get(uni)
            bkey = (bench, ts, target)
            if bkey not in bench_cache:
                cur.execute(BENCH_AT_SQL, (bench, ts, ts))
                b0 = cur.fetchone()
                cur.execute(BENCH_AT_SQL, (bench, target, target))
                b1 = cur.fetchone()
                bench_cache[bkey] = (b1[0] / b0[0] - 1.0) if b0 and b1 and b0[0] else None
            out.append((kind, sym, ts, horizon, px / base - 1.0, bench_cache[bkey]))
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO prediction_outcomes "
                "(kind, symbol, ts, horizon_days, realized_ret, bench_ret) "
                "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", out)
    return len(out)


def main() -> int:
    with job_run("prediction-tracker") as run:
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0,
                                                   microsecond=0)
        conn = connect()
        try:
            snapped = snapshot(conn)
            resolved = resolve(conn, today)
        finally:
            conn.close()
        run.rows = snapped + resolved
        print(f"PREDICTIONS-OK snapshots={snapped} resolved={resolved}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
