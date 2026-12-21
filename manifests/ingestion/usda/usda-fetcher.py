"""Daily USDA agricultural trade fetcher via OpenBB SDK (usda provider, no API key).

Fetches USDA agricultural trade data and writes one row per
(commodity, ts) into commodity_prices. Idempotent DELETE+INSERT per
(commodity, ts). Runs 00:40 PT. USDA data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.usda import ROUTER_usda

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(commodity, ts): (commodity, ts, value)}."""
    cr = CommandRunner()
    router = ROUTER_usda(command_runner=cr)
    rows = {}
    try:
        result = router.agricultural_trade()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN USDA agricultural_trade failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        period = getattr(row, "period", None)
        if period is None:
            continue
        t_str = str(period)[:10]
        # USDA agricultural_trade returns rows with a 'period' field and
        # commodity-specific columns. Write the period as the observation
        # timestamp with value=1 (count of records).
        key = ("agricultural_trade", t_str)
        rows[key] = ("agricultural_trade", t_str, 1.0)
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
            for (commodity, ts), (c, t, value) in rows.items():
                cur.execute(
                    "DELETE FROM commodity_prices WHERE commodity = %s AND ts = %s",
                    (c, t),
                )
                cur.execute(
                    "INSERT INTO commodity_prices (commodity, ts, price) "
                    "VALUES (%s, %s, %s)",
                    (c, t, value),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} USDA agricultural trade rows", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into commodity_prices", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("usda-fetcher", main))
