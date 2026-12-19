"""Consolidated daily price fetcher via the OpenBB SDK (nasdaq provider).

Fetches historical OHLCV for a list of tickers and writes one row per
(ticker, ts) into index_prices. Idempotent: DELETEs its (ticker, ts) rows
before INSERT, so re-runs overwrite cleanly; commits one calendar year at a
time (same discipline as yfinance-fetcher).

This is the OpenBB-based replacement for the yfinance price fetchers for the
US equities/indices covered by OpenBB's nasdaq provider. Global indices, FX
pairs and futures (^FTSE, GC=F, USDINR=X, ...) are NOT covered by the nasdaq
provider and still require yfinance or a paid OpenBB provider (Polygon /
Bloomberg) with an API key — those fetchers keep yfinance until a provider
and key are provisioned.

Env:
  PGHOST, PGUSER, PGPASSWORD, PGDATABASE   (defaults suit the in-cluster DB)
  TICKERS         comma-separated ticker list (default: a small US set)
  FETCH_START     YYYY-MM-DD (wins over FETCH_PERIOD if set)
  FETCH_PERIOD    lookback string, default "5d"
Exit 0 unless zero rows were written (signals CronJob failure).
"""

import os
import sys
from datetime import date

import pandas as pd
import psycopg

from openbb_core.app.command_runner import CommandRunner
from openbb.package.nasdaq_equity import ROUTER_nasdaq_equity

from sessions import closed_bars  # manifests/_common/sessions.py, copied into the image

DEFAULT_TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL",
    "TSLA", "META", "BRK.B", "AVGO", "TSM",
]


def fetch_latest() -> dict:
    """Return {ticker: [(ts, open, high, low, close, volume), ...]}."""
    start = os.environ.get("FETCH_START")
    span = {"start_date": start} if start else {}
    end = os.environ.get("FETCH_END")
    if end:
        span["end_date"] = end
    tickers = [t.strip().upper() for t in os.environ.get(
        "TICKERS", ",".join(DEFAULT_TICKERS)).split(",") if t.strip()]
    cr = CommandRunner()
    router = ROUTER_nasdaq_equity(command_runner=cr)
    rows = {}
    for ticker in tickers:
        try:
            result = router.historical(symbol=ticker, **span)
        except Exception as exc:  # noqa: BLE001 - per-ticker failure must not kill the batch
            print(f"WARN {ticker} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            print(f"WARN no data for {ticker}", flush=True)
            continue
        out = []
        for row in result.results:
            d = row.date
            if isinstance(d, date):
                ts = pd.Timestamp(d)
            else:
                ts = pd.Timestamp(d).date() if hasattr(d, "date") else pd.Timestamp(d)
            ts = ts.to_pydatetime()

            def num(col):
                val = getattr(row, col, None)
                return None if val is None or pd.isna(val) else float(val)

            vol = getattr(row, "volume", None)
            out.append((
                ts,
                num("open"),
                num("high"),
                num("low"),
                num("close"),
                None if vol is None or pd.isna(vol) else int(vol),
            ))
        kept = closed_bars(ticker, out)
        if len(kept) < len(out):
            print(f"{ticker}: skipped {len(out) - len(kept)} open-session bar(s)", flush=True)
        if kept:
            rows[ticker] = kept
        else:
            print(f"WARN {ticker}: no closed bars in the window", flush=True)
    return rows


def year_batches(rows: dict) -> list:
    """[(year, [(ticker, ts, o, h, l, c, v), ...])] oldest year first."""
    years = {}
    for ticker, bars in rows.items():
        for (ts, o, h, low, c, v) in bars:
            years.setdefault(ts.year, []).append((ticker, ts, o, h, low, c, v))
    return sorted(years.items())


def write_rows(rows: dict) -> int:
    conn = psycopg.connect(
        host=os.environ.get("PGHOST", "timescaledb.market-data.svc.cluster.local"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ["PGPASSWORD"],
        dbname=os.environ.get("PGDATABASE", "postgres"),
    )
    written = 0
    for year, batch in year_batches(rows):
        stamps = [bar[1] for bar in batch]
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM index_prices p "
                    "USING unnest(%s::text[], %s::timestamptz[]) AS k(ticker, ts) "
                    "WHERE p.ticker = k.ticker AND p.ts = k.ts "
                    "AND p.ts >= %s AND p.ts <= %s",
                    ([bar[0] for bar in batch], stamps, min(stamps), max(stamps)),
                )
                cur.executemany(
                    "INSERT INTO index_prices "
                    "(ticker, ts, open, high, low, close, volume) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    batch,
                )
        written += len(batch)
        if os.environ.get("BACKFILL", "0") == "1":
            print(f"committed {year}: {len(batch)} rows", flush=True)
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)}/{len([t for t in os.environ.get('TICKERS', ','.join(DEFAULT_TICKERS)).split(',') if t.strip()])} tickers", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into index_prices", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("fetch-data", main))
