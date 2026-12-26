"""Daily BLS CPI by category fetcher via OpenBB SDK (bls provider, no API key).

Fetches BLS CPI data by category and writes one row per
(category, ts) into interest_rates with instrument=category.
Idempotent DELETE+INSERT per (instrument, ts). Runs 00:30 PT.
BLS data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.bls import ROUTER_bls

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(category, ts): (category, ts, value)}."""
    cr = CommandRunner()
    router = ROUTER_bls(command_runner=cr)
    cpi_router = router.cpi
    rows = {}
    try:
        result = cpi_router.by_category()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN BLS CPI by_category failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        category = getattr(row, "category", None)
        val = getattr(row, "change_12m", None)
        if category is None or val is None:
            continue
        # BLS by_category returns latest values without explicit dates;
        # use today's date as the observation date.
        t_str = date.today().isoformat()
        try:
            value = float(val)
        except (TypeError, ValueError):
            continue
        key = (category, t_str)
        rows[key] = (category, t_str, value)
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
            for (category, ts), (c, t, value) in rows.items():
                cur.execute(
                    "DELETE FROM interest_rates WHERE rate_name = %s AND ts = %s",
                    (c, t),
                )
                cur.execute(
                    "INSERT INTO interest_rates (rate_name, ts, value) "
                    "VALUES (%s, %s, %s)",
                    (c, t, value),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} BLS CPI categories", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into interest_rates", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("bls-fetcher", main))
