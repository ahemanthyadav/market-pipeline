"""Daily Deribit index fetcher via OpenBB SDK (deribit provider, no API key).

Fetches Deribit crypto index historical data and writes one row per
(index_name, ts) into index_prices with ticker=index_name.
Idempotent DELETE+INSERT per (ticker, ts). Runs 00:25 PT.
Deribit data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.deribit import ROUTER_deribit

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(index_name, ts): (index_name, ts, open, high, low, close, volume)}."""
    cr = CommandRunner()
    router = ROUTER_deribit(command_runner=cr)
    index_router = router.index
    rows = {}
    try:
        result = index_router.historical()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN Deribit index historical failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        index_name = getattr(row, "index_name", None)
        rdate = getattr(row, "date", None)
        close = getattr(row, "price", None)
        if index_name is None or rdate is None or close is None:
            continue
        if isinstance(rdate, date):
            t_str = rdate.isoformat()
        else:
            t_str = str(rdate)[:10]
        try:
            close_val = float(close)
        except (TypeError, ValueError):
            continue
        key = (index_name, t_str)
        rows[key] = (
            index_name,
            t_str,
            None,  # open
            None,  # high
            None,  # low
            close_val,
            None,  # volume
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
    print(f"fetched {len(rows)} Deribit indices", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into index_prices", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("deribit-fetcher", main))
