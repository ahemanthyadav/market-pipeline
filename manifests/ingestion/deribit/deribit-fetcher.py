"""Daily Deribit crypto index fetcher via OpenBB SDK (deribit provider, no API key).

Fetches Deribit crypto index history (btc_usd, eth_usd, sol_usd) and aggregates
the returned 1-minute ticks into pure-daily UTC OHLC bars (AGENTS.md rule 4:
index_prices stays pure-daily). Idempotent DELETE+INSERT per (ticker, ts).
Runs 00:25 PT on minipc (local/marketdata-openbb).

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from collections import defaultdict
from datetime import date, datetime

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.deribit import ROUTER_deribit

from mdjob import run_main

SYMBOLS = ["btc_usd", "eth_usd", "sol_usd"]


def fetch_latest() -> dict:
    """Return {(ticker, day_iso): (ticker, day_iso, open, high, low, close, None)}."""
    cr = CommandRunner()
    router = ROUTER_deribit(command_runner=cr)
    index_router = router.index
    buckets: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)

    for sym in SYMBOLS:
        try:
            result = index_router.historical(symbol=sym)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN Deribit {sym} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for row in result.results:
            idx_name = getattr(row, "index_name", None) or sym
            rdate = getattr(row, "date", None)
            price = getattr(row, "price", None)
            if rdate is None or price is None:
                continue
            if isinstance(rdate, datetime):
                day_iso = rdate.date().isoformat()
                sort_key = rdate.isoformat()
            elif isinstance(rdate, date):
                day_iso = rdate.isoformat()
                sort_key = day_iso
            else:
                sort_key = str(rdate)
                day_iso = sort_key[:10]
            try:
                val = float(price)
            except (TypeError, ValueError):
                continue
            buckets[(str(idx_name).upper(), day_iso)].append((sort_key, val))

    rows = {}
    for (ticker, day_iso), pts in buckets.items():
        pts.sort(key=lambda x: x[0])
        vals = [p[1] for p in pts]
        rows[(ticker, day_iso)] = (
            ticker,
            day_iso,
            vals[0],       # open
            max(vals),     # high
            min(vals),     # low
            vals[-1],      # close
            None,          # volume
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
            for (_symbol, _ts), (s, t, o, h, l, c, v) in rows.items():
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
    print(f"fetched {len(rows)} daily Deribit index bars", flush=True)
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
    sys.exit(run_main("deribit-fetcher", main))
