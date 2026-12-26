"""Daily TMX equity quotes fetcher via OpenBB SDK (tmx provider, no API key).

Fetches TMX (Toronto Stock Exchange) equity quotes for Canadian symbols
and writes one row per (symbol, ts) into index_prices.
Idempotent DELETE+INSERT per (ticker, ts). Runs 00:10 PT.
TMX data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date, timezone

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.tmx import ROUTER_tmx

from mdjob import run_main

# Major Canadian tickers on TSX.
SYMBOLS = ["SHOP", "TD", "RY", "ENB", "CNQ", "SU", "CP", "CN", "BMO", "BAM"]


def fetch_latest() -> dict:
    """Return {(symbol, ts): (symbol, ts, open, high, low, close, volume)}."""
    cr = CommandRunner()
    router = ROUTER_tmx(command_runner=cr)
    equity_router = router.equity
    rows = {}
    for symbol in SYMBOLS:
        try:
            result = equity_router.quote(symbol=symbol)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN {symbol} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for quote in result.results:
            sym = getattr(quote, "symbol", symbol) or symbol
            close = getattr(quote, "close", None)
            if close is None:
                continue
            ts = date.today()
            t_str = ts.isoformat()
            key = (sym, t_str)
            rows[key] = (
                sym,
                t_str,
                getattr(quote, "open", None),
                getattr(quote, "high", None),
                getattr(quote, "low", None),
                float(close),
                getattr(quote, "volume", None),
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
                    (s, ts),
                )
                cur.execute(
                    "INSERT INTO index_prices "
                    "(ticker, ts, open, high, low, close, volume) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (s, ts, o, h, l, c, v),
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
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into index_prices", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("tmx-fetcher", main))
