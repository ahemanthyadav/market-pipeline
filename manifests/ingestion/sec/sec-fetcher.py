"""Daily SEC EDGAR filings fetcher via OpenBB SDK (sec provider, no API key).

Fetches recent company filings for a set of major US tickers and writes one
row per (symbol, filing_date) into stock_fundamentals with metric='sec_filing'
and value=1 (filing count per day). Idempotent DELETE+INSERT per (symbol, ts).
Runs 23:30 PT. SEC EDGAR is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.sec import ROUTER_sec

from mdjob import run_main

# Major US tickers to fetch SEC filings for.
TICKERS = ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "META", "NVDA", "JPM", "V", "JNJ"]


def fetch_latest() -> dict:
    """Return {(symbol, ts): (symbol, ts, value, filing_published_at)}."""
    cr = CommandRunner()
    router = ROUTER_sec(command_runner=cr)
    rows = {}
    for ticker in TICKERS:
        try:
            result = router.company_filings(ticker=ticker, limit=10)
        except Exception as exc:  # noqa: BLE001 - per-ticker failure must not kill the batch
            print(f"WARN {ticker} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for filing in result.results:
            fdate = getattr(filing, "filing_date", None)
            if fdate is None:
                continue
            if isinstance(fdate, date):
                ts = fdate
            else:
                ts = str(fdate)[:10]
            fp_date = getattr(filing, "filing_published_at", fdate)
            if isinstance(fp_date, date):
                fp_date = fp_date.isoformat()
            else:
                fp_date = str(fp_date)[:10] if fp_date else None
            key = (ticker, str(ts)[:10])
            rows[key] = (ticker, str(ts)[:10], 1, fp_date)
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
                    (s, t, "sec_filing", "sec"),
                )
                cur.execute(
                    "INSERT INTO stock_fundamentals "
                    "(symbol, ts, metric, value, source, filing_published_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (s, t, "sec_filing", value, "sec", fp_date),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} filings/{len(TICKERS)} tickers", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into stock_fundamentals", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("sec-fetcher", main))
