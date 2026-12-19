"""Daily Fama-French factors fetcher via OpenBB SDK (famafrench provider, no API key).

Fetches Fama-French factor returns and writes one row per
(factor, ts) into interest_rates with instrument=factor.
Idempotent DELETE+INSERT per (instrument, ts). Runs 00:15 PT.
Fama-French data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.famafrench import ROUTER_famafrench

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(factor, ts): (factor, ts, value)}."""
    cr = CommandRunner()
    router = ROUTER_famafrench(command_runner=cr)
    rows = {}
    try:
        result = router.factors()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN Fama-French factors failed: {exc}", flush=True)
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
        # Factor columns from the data: mkt_rf, smb, hml, rmw, cma, mom, rf
        for field in ("mkt_rf", "smb", "hml", "rmw", "cma", "mom", "rf"):
            val = getattr(row, field, None)
            if val is None:
                continue
            try:
                value = float(val)
            except (TypeError, ValueError):
                continue
            key = (field, t_str)
            rows[key] = (field, t_str, value)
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
            for (factor, ts), (f, t, value) in rows.items():
                cur.execute(
                    "DELETE FROM interest_rates WHERE rate_name = %s AND ts = %s",
                    (f, t),
                )
                cur.execute(
                    "INSERT INTO interest_rates (rate_name, ts, value) "
                    "VALUES (%s, %s, %s)",
                    (f, t, value),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} Fama-French factor series", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into interest_rates", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("famafrench-fetcher", main))
