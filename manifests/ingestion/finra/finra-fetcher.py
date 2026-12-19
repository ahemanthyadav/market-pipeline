"""Daily FINRA equity fetcher via OpenBB SDK (finra provider, no API key).

Fetches FINRA equity security profiles and writes one row per
(symbol, ts) into stock_fundamentals with metric='finra_profile'.
Idempotent DELETE+INSERT per (symbol, ts, metric, source).
Runs 23:40 PT. FINRA data is free, no API key required.

Note: FINRA equity lookups can be unreliable; the job logs WARN and
succeeds on partial coverage, fails only if zero rows written.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.finra import ROUTER_finra

from mdjob import run_main

# Major US tickers to fetch FINRA profiles for.
TICKERS = ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "META", "NVDA", "JPM", "V", "JNJ"]


def fetch_latest() -> dict:
    """Return {(symbol, ts): (symbol, ts, value, filing_published_at)}."""
    cr = CommandRunner()
    router = ROUTER_finra(command_runner=cr)
    equity_router = router.equity
    rows = {}
    for ticker in TICKERS:
        try:
            result = equity_router.profile(symbol=ticker)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN {ticker} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for profile in result.results:
            # Use latest_action_date or today as the ts.
            ts = getattr(profile, "updated_date", None) or getattr(
                profile, "report_date", None
            )
            if ts is None:
                continue
            if isinstance(ts, date):
                t_str = ts.isoformat()
            else:
                t_str = str(ts)[:10]
            key = (ticker, t_str)
            rows[key] = (ticker, t_str, 1, t_str)
    return rows


def write_rows(rows: dict) -> int:
    conn = psycopg.connect(
        host=os.environ.get("PGHOST", "timescaledb.market-data.svc.cluster.local"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ["PGPASSWORD"],
        dbname=os.environ.get("PGDATABASE", "postgres"),
    )
    written = 0
    with conn:
        with conn.cursor() as cur:
            for (symbol, ts), (s, t, value, fp_date) in rows.items():
                cur.execute(
                    "DELETE FROM stock_fundamentals "
                    "WHERE symbol = %s AND ts = %s AND metric = %s AND source = %s",
                    (s, t, "finra_profile", "finra"),
                )
                cur.execute(
                    "INSERT INTO stock_fundamentals "
                    "(symbol, ts, metric, value, source, filing_published_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (s, t, "finra_profile", value, "finra", fp_date),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)}/{len(TICKERS)} tickers", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into stock_fundamentals", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("finra-fetcher", main))
