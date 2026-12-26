"""Daily CFTC Commitments of Traders (COT) fetcher via OpenBB SDK (cftc provider, no API key).

Fetches COT non-commercial positioning for key futures markets and writes
idempotent DELETE+INSERT rows into capital_flows (flow_type='cftc_cot',
direction='long'|'short', segment=<contract_market_name>, ts=<report_date>).
Runs 23:35 PT on minipc (local/marketdata-openbb). CFTC data is free, no API key.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE, CFTC_WEEKS (default 52).
Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.cftc import ROUTER_cftc

from mdjob import run_main

# Verified CFTC contract market codes:
# 067651 = WTI Crude, 088691 = Gold, 13874A = E-Mini S&P 500,
# 002602 = Corn, 023651 = Henry Hub Natural Gas
MARKET_CODES = ["067651", "088691", "13874A", "002602", "023651"]
WEEKS_KEEP = int(os.environ.get("CFTC_WEEKS", "52"))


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
        recent = result.results[-WEEKS_KEEP:] if WEEKS_KEEP > 0 else result.results
        for row in recent:
            rdate = getattr(row, "date", None) or getattr(row, "report_date", None)
            if rdate is None:
                continue
            ts = rdate.isoformat() if isinstance(rdate, date) else str(rdate)[:10]
            segment = (
                getattr(row, "contract_market_name", None)
                or getattr(row, "commodity", None)
                or code
            )
            segment = str(segment).strip() or code
            for ptype, attrs in (
                ("long", ("non_commercial_positions_long_all", "non_comm_positions_long", "asset_manager_positions_long")),
                ("short", ("non_commercial_positions_short_all", "non_comm_positions_short", "asset_manager_positions_short")),
            ):
                val = None
                for attr in attrs:
                    val = getattr(row, attr, None)
                    if val is not None:
                        break
                if val is None:
                    continue
                try:
                    amount = float(val)
                except (TypeError, ValueError):
                    continue
                rows[(code, ts, ptype)] = (code, ts, ptype, amount, segment)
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
            for (_code, _ts, _ptype), (_c, t, pt, amount, segment) in rows.items():
                ftype = f"cftc_cot_{pt}"
                cur.execute(
                    "DELETE FROM capital_flows "
                    "WHERE flow_type = %s AND segment = %s AND ts = %s",
                    (ftype, segment, t),
                )
                cur.execute(
                    "INSERT INTO capital_flows "
                    "(flow_type, direction, ts, amount, segment) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (ftype, pt, t, amount, segment),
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
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into capital_flows", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(run_main("cftc-fetcher", main))
