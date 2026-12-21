"""Daily ECB exchange rates fetcher via OpenBB SDK (ecb provider, no API key).

Fetches ECB exchange rate history for EUR/USD and writes one row per
(pair, ts) into fx_rates. Idempotent DELETE+INSERT per (pair, ts).
Runs 23:55 PT. ECB data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.ecb import ROUTER_ecb

from mdjob import run_main

SYMBOLS = ["EURUSD", "EURGBP", "EURJPY", "EURCHF", "EURCAD"]


def fetch_latest() -> dict:
    """Return {(pair, ts): (pair, ts, rate)}."""
    cr = CommandRunner()
    router = ROUTER_ecb(command_runner=cr)
    rows = {}
    for symbol in SYMBOLS:
        try:
            result = router.exchange_rates(symbol=symbol)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN {symbol} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for rate_row in result.results:
            rdate = getattr(rate_row, "date", None)
            close = getattr(rate_row, "close", None)
            if rdate is None or close is None:
                continue
            if isinstance(rdate, date):
                t_str = rdate.isoformat()
            else:
                t_str = str(rdate)[:10]
            try:
                rate = float(close)
            except (TypeError, ValueError):
                continue
            key = (symbol, t_str)
            rows[key] = (symbol, t_str, rate)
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
            for (pair, ts), (p, t, rate) in rows.items():
                cur.execute(
                    "DELETE FROM fx_rates WHERE pair = %s AND ts = %s",
                    (p, t),
                )
                cur.execute(
                    "INSERT INTO fx_rates (pair, ts, rate) VALUES (%s, %s, %s)",
                    (p, t, rate),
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
    print(f"wrote {written} rows into fx_rates", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("ecb-fetcher", main))
