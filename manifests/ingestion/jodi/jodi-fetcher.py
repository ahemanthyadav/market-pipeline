"""Daily JODI oil production fetcher via OpenBB SDK (jodi provider, no API key).

Fetches JODI oil production by country and writes one row per
(commodity, ts) into commodity_prices with commodity=country.
Idempotent DELETE+INSERT per (commodity, ts). Runs 00:05 PT.
JODI data is free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import date

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.jodi import ROUTER_jodi

from mdjob import run_main


def fetch_latest() -> dict:
    """Return {(country, ts): (country, ts, production)}."""
    cr = CommandRunner()
    router = ROUTER_jodi(command_runner=cr)
    oil_router = router.oil
    rows = {}
    try:
        result = oil_router.production()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN JODI oil production failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        # JODI production rows have country columns as fields with production values.
        # Find the date field first.
        rdate = getattr(row, "date", None) or getattr(row, "period", None)
        if rdate is None:
            continue
        if isinstance(rdate, date):
            t_str = rdate.isoformat()
        else:
            t_str = str(rdate)[:10]
        # Iterate over country fields; skip metadata fields.
        skip_fields = {"date", "period", "model_computed_fields", "model_config",
                       "model_extra", "model_fields", "model_fields_set",
                       "model_post_init", "model_construct", "model_copy",
                       "model_dump", "model_dump_json", "model_json_schema",
                       "model_parametrized_name", "model_rebuild", "validate"}
        for field in dir(row):
            if field in skip_fields or field.startswith("_"):
                continue
            if not field[0].isalpha():
                continue
            val = getattr(row, field, None)
            if val is None:
                continue
            try:
                production = float(val)
            except (TypeError, ValueError):
                continue
            key = (field, t_str)
            rows[key] = (field, t_str, production)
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
            for (commodity, ts), (c, t, production) in rows.items():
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
    print(f"fetched {len(rows)} JODI production rows", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into commodity_prices", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("jodi-fetcher", main))
