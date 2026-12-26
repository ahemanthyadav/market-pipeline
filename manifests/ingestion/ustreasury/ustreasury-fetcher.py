"""Daily US Treasury debt-to-the-penny fetcher via OpenBB SDK (ustreasury provider, no API key).

Fetches US Treasury total public debt outstanding and writes one row per
(ts) into bond_yields with instrument='total_public_debt'.
Idempotent DELETE+INSERT per (instrument, ts). Runs 00:45 PT.
Treasury data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.ustreasury import ROUTER_ustreasury

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(ts): (ts, total_debt)}."""
    cr = CommandRunner()
    router = ROUTER_ustreasury(command_runner=cr)
    rows = {}
    try:
        result = router.debt_to_penny()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN US Treasury debt_to_penny failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        rdate = getattr(row, "date", None)
        val = getattr(row, "total_public_debt_outstanding", None)
        if rdate is None or val is None:
            continue
        if isinstance(rdate, date):
            t_str = rdate.isoformat()
        else:
            t_str = str(rdate)[:10]
        try:
            total_debt = float(val)
        except (TypeError, ValueError):
            continue
        key = t_str
        rows[key] = (t_str, total_debt)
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
            for ts, (t, total_debt) in rows.items():
                cur.execute(
                    "DELETE FROM bond_yields WHERE instrument = %s AND ts = %s",
                    ("total_public_debt", t),
                )
                cur.execute(
                    "INSERT INTO bond_yields (instrument, ts, yield) "
                    "VALUES (%s, %s, %s)",
                    ("total_public_debt", t, total_debt),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} Treasury debt rows", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into bond_yields", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("ustreasury-fetcher", main))
