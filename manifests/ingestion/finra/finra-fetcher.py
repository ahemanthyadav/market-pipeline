"""Daily FINRA short-interest fetcher via OpenBB SDK (finra provider, no API key).

Fetches bi-weekly FINRA short interest (current_short_position, days_to_cover)
for key US equities and writes idempotent DELETE+INSERT rows into
stock_fundamentals with source='finra'. Runs 23:40 PT on minipc
(local/marketdata-openbb). FINRA data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE, FINRA_PERIODS (default 12).
Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.finra import ROUTER_finra

from mdjob import run_main

TICKERS = ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "META", "NVDA", "JPM", "V", "JNJ"]
PERIODS_KEEP = int(os.environ.get("FINRA_PERIODS", "12"))


def fetch_latest() -> dict:
    """Return {(symbol, ts, metric): (symbol, ts, metric, value, filing_published_at)}."""
    cr = CommandRunner()
    router = ROUTER_finra(command_runner=cr)
    shorts_router = router.equity.shorts
    rows = {}
    for ticker in TICKERS:
        try:
            result = shorts_router.short_interest(symbol=ticker)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN {ticker} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        recent = result.results[-PERIODS_KEEP:] if PERIODS_KEEP > 0 else result.results
        for item in recent:
            sdate = getattr(item, "settlement_date", None)
            if sdate is None:
                continue
            t_str = sdate.isoformat() if isinstance(sdate, date) else str(sdate)[:10]
            for metric, attr in (
                ("finra_short_position", "current_short_position"),
                ("finra_days_to_cover", "days_to_cover"),
            ):
                val = getattr(item, attr, None)
                if val is None:
                    continue
                try:
                    num = float(val)
                except (TypeError, ValueError):
                    continue
                rows[(ticker, t_str, metric)] = (ticker, t_str, metric, num, t_str)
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
            for (_symbol, _ts, _metric), (s, t, metric, value, fp_date) in rows.items():
                cur.execute(
                    "DELETE FROM stock_fundamentals "
                    "WHERE symbol = %s AND ts = %s AND metric = %s AND source = %s",
                    (s, t, metric, "finra"),
                )
                cur.execute(
                    "INSERT INTO stock_fundamentals "
                    "(symbol, ts, metric, value, source, filing_published_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (s, t, metric, value, "finra", fp_date),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} FINRA short-interest rows/{len(TICKERS)} tickers", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into stock_fundamentals", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(run_main("finra-fetcher", main))
