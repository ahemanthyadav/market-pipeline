"""Daily US Congress bills fetcher via OpenBB SDK (uscongress provider, no API key).

Fetches recent US Congress bills and writes one row per (bill_id, ts)
into capital_flows with flow_type='legislation', direction='bill',
segment=bill_id, amount=1 (count). Idempotent DELETE+INSERT per
(flow_type, direction, segment, ts). Runs 00:35 PT.
Congress data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.uscongress import ROUTER_uscongress

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(bill_id, ts): (bill_id, ts, flow_type, direction, amount, segment)}."""
    cr = CommandRunner()
    router = ROUTER_uscongress(command_runner=cr)
    rows = {}
    try:
        result = router.bills()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN US Congress bills failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for bill in result.results:
        bill_id = getattr(bill, "bill_id", None)
        rdate = getattr(bill, "update_date", None) or getattr(
            bill, "latest_action_date", None
        )
        if bill_id is None or rdate is None:
            continue
        if isinstance(rdate, date):
            t_str = rdate.isoformat()
        else:
            t_str = str(rdate)[:10]
        key = (bill_id, t_str)
        rows[key] = (bill_id, t_str, "legislation", "bill", 1, bill_id)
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
            for (bill_id, ts), (b, t, flow_type, direction, amount, segment) in rows.items():
                cur.execute(
                    "DELETE FROM capital_flows "
                    "WHERE flow_type = %s AND direction = %s AND segment = %s AND ts = %s",
                    (flow_type, direction, segment, t),
                )
                cur.execute(
                    "INSERT INTO capital_flows "
                    "(flow_type, direction, ts, amount, segment) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (flow_type, direction, t, amount, segment),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} Congress bills", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into capital_flows", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("uscongress-fetcher", main))
