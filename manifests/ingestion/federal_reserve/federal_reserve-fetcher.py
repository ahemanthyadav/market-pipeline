"""Daily Federal Reserve Treasury rates fetcher via OpenBB SDK (federal_reserve provider, no API key).

Fetches Fed treasury rates and writes one row per (instrument, ts)
into bond_yields with instrument=tenor (e.g. 'year_10').
Idempotent DELETE+INSERT per (instrument, ts). Runs 00:00 PT.
Fed data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.federal_reserve import ROUTER_federal_reserve

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(instrument, ts): (instrument, ts, yield_value)}."""
    cr = CommandRunner()
    router = ROUTER_federal_reserve(command_runner=cr)
    rows = {}
    try:
        result = router.treasury_rates()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN Fed treasury_rates failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        rdate = getattr(row, "date", None)
        if rdate is None:
            continue
        if isinstance(rdate, date):
            t_str = rdate.isoformat()
        else:
            t_str = str(rdate)[:10]
        # Map tenor columns to instrument names.
        tenor_fields = [
            ("year_1", "year_1"), ("year_2", "year_2"), ("year_5", "year_5"),
            ("year_7", "year_7"), ("year_10", "year_10"), ("year_20", "year_20"),
            ("month_1", "month_1"), ("month_2", "month_2"), ("month_3", "month_3"),
            ("month_6", "month_6"), ("week_4", "week_4"),
        ]
        for field, instrument in tenor_fields:
            val = getattr(row, field, None)
            if val is None:
                continue
            try:
                y = float(val)
            except (TypeError, ValueError):
                continue
            key = (instrument, t_str)
            rows[key] = (instrument, t_str, y)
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
            for (instrument, ts), (i, t, y) in rows.items():
                cur.execute(
                    "DELETE FROM bond_yields WHERE instrument = %s AND ts = %s",
                    (i, t),
                )
                cur.execute(
                    "INSERT INTO bond_yields (instrument, ts, yield) "
                    "VALUES (%s, %s, %s)",
                    (i, t, y),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} Fed treasury rate series", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into bond_yields", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("federal-reserve-fetcher", main))
