"""Daily OECD CPI fetcher via OpenBB SDK (oecd provider, no API key).

Fetches OECD consumer price index data and writes one row per
(country_code, ts) into interest_rates with instrument=country_code.
Idempotent DELETE+INSERT per (instrument, ts). Runs 23:50 PT.
OECD data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.oecd import ROUTER_oecd

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(country_code, ts): (country_code, ts, value)}."""
    cr = CommandRunner()
    router = ROUTER_oecd(command_runner=cr)
    rows = {}
    try:
        result = router.cpi()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN OECD cpi failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        cc = getattr(row, "country_code", None)
        rdate = getattr(row, "date", None)
        val = getattr(row, "value", None)
        if cc is None or rdate is None or val is None:
            continue
        if isinstance(rdate, date):
            t_str = rdate.isoformat()
        else:
            t_str = str(rdate)[:10]
        try:
            value = float(val)
        except (TypeError, ValueError):
            continue
        key = (cc, t_str)
        rows[key] = (cc, t_str, value)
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
            for (cc, ts), (c, t, value) in rows.items():
                cur.execute(
                    "DELETE FROM interest_rates "
                    "WHERE rate_name = %s AND ts = %s",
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
    print(f"fetched {len(rows)} OECD CPI series", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into interest_rates", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("oecd-fetcher", main))
