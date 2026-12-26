"""Daily JODI oil production fetcher via OpenBB SDK (jodi provider, no API key).

Fetches JODI monthly crude oil production by country and writes the most recent
JODI_MONTHS (default 24) months as idempotent DELETE+INSERT rows into
commodity_prices (commodity='jodi_oil_<country>', ts='YYYY-MM-01').
Runs 00:05 PT on minipc (local/marketdata-openbb). JODI data is free, no API key.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE, JODI_MONTHS (default 24).
Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date, timedelta

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.jodi import ROUTER_jodi

from mdjob import run_main

MONTHS_KEEP = int(os.environ.get("JODI_MONTHS", "24"))


def fetch_latest() -> dict:
    """Return {(commodity, ts): (commodity, ts, production)}."""
    cr = CommandRunner()
    router = ROUTER_jodi(command_runner=cr)
    oil_router = router.oil
    rows = {}
    cutoff = (date.today() - timedelta(days=MONTHS_KEEP * 31)).isoformat() if MONTHS_KEEP > 0 else ""
    try:
        result = oil_router.production()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN JODI oil production failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        data = row.model_dump() if hasattr(row, "model_dump") else dict(row)
        rdate = data.get("date") or data.get("period")
        if rdate is None:
            continue
        t_str = rdate.isoformat() if isinstance(rdate, date) else str(rdate)[:10]
        if cutoff and t_str < cutoff:
            continue
        for field, val in data.items():
            if field in ("date", "period") or val is None:
                continue
            try:
                production = float(val)
            except (TypeError, ValueError):
                continue
            commodity = f"jodi_oil_{field}"
            rows[(commodity, t_str)] = (commodity, t_str, production)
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
            for (_commodity, _ts), (c, t, production) in rows.items():
                cur.execute(
                    "DELETE FROM commodity_prices WHERE commodity = %s AND ts = %s",
                    (c, t),
                )
                cur.execute(
                    "INSERT INTO commodity_prices (commodity, ts, price) "
                    "VALUES (%s, %s, %s)",
                    (c, t, production),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} JODI oil production rows (last {MONTHS_KEEP}m)", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    try:
        from mdjob import set_rows_written
        set_rows_written(written)
    except Exception:
        pass
    print(f"wrote {written} rows into commodity_prices", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(run_main("jodi-fetcher", main))
