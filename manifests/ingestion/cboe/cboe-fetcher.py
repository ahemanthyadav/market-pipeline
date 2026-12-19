"""Daily CBOE index historical fetcher via OpenBB SDK (cboe provider, no API key).

Fetches CBOE index historical data for key indices (VIX, etc.) and writes
one row per (symbol, ts) into index_prices. Idempotent DELETE+INSERT per
(ticker, ts). Runs 00:20 PT. CBOE data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.cboe import ROUTER_cboe

from mdjob import run_main

SYMBOLS = ["VIX", "VXN", "RVX"]


def fetch_latest() -> dict:
    """Return {(symbol, ts): (symbol, ts, open, high, low, close, volume)}."""
    cr = CommandRunner()
    router = ROUTER_cboe(command_runner=cr)
    index_router = router.index
    rows = {}
    for symbol in SYMBOLS:
        try:
            result = index_router.historical(symbol=symbol)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN {symbol} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for row in result.results:
            sym = getattr(row, "symbol", symbol) or symbol
            rdate = getattr(row, "date", None)
            if rdate is None:
                continue
            if isinstance(rdate, date):
                t_str = rdate.isoformat()
            else:
                t_str = str(rdate)[:10]
            close = getattr(row, "close", None)
            if close is None:
                continue
            key = (sym, t_str)
            rows[key] = (
                sym,
                t_str,
                getattr(row, "open", None),
                getattr(row, "high", None),
                getattr(row, "low", None),
                float(close),
                getattr(row, "volume", None),
            )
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
            for (symbol, ts), (s, t, o, h, l, c, v) in rows.items():
                cur.execute(
                    "DELETE FROM index_prices WHERE ticker = %s AND ts = %s",
                    (s, t),
                )
                cur.execute(
                    "INSERT INTO index_prices "
                    "(ticker, ts, open, high, low, close, volume) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (s, t, o, h, l, c, v),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)}/{len(SYMBOLS)} symbols", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into index_prices", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("cboe-fetcher", main))
