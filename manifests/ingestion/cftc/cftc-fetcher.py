"""Daily CFTC Commitments of Traders (COT) fetcher via OpenBB SDK (cftc provider, no API key).

Fetches COT positions for key futures markets and writes one row per
(market_code, ts, position_type) into capital_flows. Idempotent DELETE+INSERT
per (flow_type, direction, segment, ts). Runs 23:35 PT. CFTC data is free,
no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.cftc import ROUTER_cftc

from mdjob import run_main

# CFTC contract market codes for key futures markets.
# 088691 = WTI Crude Oil, 023661 = Gold, 089691 = Natural Gas, 085691 = Corn
MARKET_CODES = ["088691", "023661", "089691", "085691"]


def fetch_latest() -> dict:
    """Return {(code, ts, ptype): (code, ts, ptype, amount, segment)}."""
    cr = CommandRunner()
    router = ROUTER_cftc(command_runner=cr)
    rows = {}
    for code in MARKET_CODES:
        try:
            result = router.cot(code=code)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN {code} failed: {exc}", flush=True)
            continue
        if not result or not result.results:
            continue
        for row in result.results:
            rdate = getattr(row, "date", None) or getattr(row, "report_date", None)
            if rdate is None:
                continue
            if isinstance(rdate, date):
                ts = rdate.isoformat()
            else:
                ts = str(rdate)[:10]
            segment = getattr(row, "cftc_contract_market_code_quotes", code) or code
            # Non-commercial (speculator) long/short positions.
            for ptype, attr in (("long", "non_comm_positions_long"),
                                ("short", "non_comm_positions_short")):
                val = getattr(row, attr, None)
                if val is None:
                    # Fall back to asset_manager positions if available
                    val = getattr(row, f"asset_manager_positions_{ptype}", None)
                if val is None:
                    continue
                try:
                    amount = float(val)
                except (TypeError, ValueError):
                    continue
                key = (code, ts, ptype)
                rows[key] = (code, ts, ptype, amount, segment)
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
            for (code, ts, ptype), (c, t, pt, amount, segment) in rows.items():
                cur.execute(
                    "DELETE FROM capital_flows "
                    "WHERE flow_type = %s AND direction = %s AND segment = %s AND ts = %s",
                    ("cftc_cot", pt, segment, t),
                )
                cur.execute(
                    "INSERT INTO capital_flows "
                    "(flow_type, direction, ts, amount, segment) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    ("cftc_cot", pt, t, amount, segment),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} COT rows/{len(MARKET_CODES)} markets", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into capital_flows", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("cftc-fetcher", main))
