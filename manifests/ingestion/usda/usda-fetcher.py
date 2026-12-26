"""Daily USDA agricultural trade fetcher via OpenBB SDK (usda provider, no API key).

Fetches monthly USDA US agricultural export trade values (Million USD) and writes
idempotent DELETE+INSERT rows into commodity_prices (commodity='usda_ag_<slug>',
ts='YYYY-MM-01'). Runs 00:40 PT on minipc (local/marketdata-openbb).

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys
from datetime import datetime

import psycopg
from openbb_core.app.command_runner import CommandRunner
from openbb.package.usda import ROUTER_usda

from mdjob import run_main

# Key USDA trade columns -> compact commodity keys stored in commodity_prices (Million USD).
COLUMNS = {
    "Agricultural total (Million U.S. dollars)": "usda_ag_total_musd",
    "Major bulk products (Million U.S. dollars)": "usda_ag_bulk_musd",
    "High-value products (Million U.S. dollars)": "usda_ag_high_value_musd",
    "Grains and feeds (Million U.S. dollars)": "usda_ag_grains_musd",
    "Soybeans (Million U.S. dollars)": "usda_ag_soybeans_musd",
    "Corn (Million U.S. dollars)": "usda_ag_corn_musd",
    "Wheat (Million U.S. dollars)": "usda_ag_wheat_musd",
    "Red meats and products (Million U.S. dollars)": "usda_ag_red_meat_musd",
}


def _parse_period(raw) -> str | None:
    """Convert USDA period strings like '2026 October' to ISO date '2026-10-01'."""
    if raw is None:
        return None
    s = str(raw).strip()
    for fmt in ("%Y %B", "%Y %b", "%Y-%m-%d", "%Y-%m"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-01") if fmt != "%Y-%m-%d" else dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def fetch_latest() -> dict:
    """Return {(commodity, ts): (commodity, ts, value)}."""
    cr = CommandRunner()
    router = ROUTER_usda(command_runner=cr)
    rows = {}
    try:
        result = router.agricultural_trade()
    except Exception as exc:  # noqa: BLE001
        print(f"WARN USDA agricultural_trade failed: {exc}", flush=True)
        return rows
    if not result or not result.results:
        return rows
    for row in result.results:
        data = row.model_dump() if hasattr(row, "model_dump") else dict(row)
        t_str = _parse_period(data.get("period"))
        if not t_str:
            continue
        for col, slug in COLUMNS.items():
            val = data.get(col)
            if val is None:
                continue
            try:
                num = float(val)
            except (TypeError, ValueError):
                continue
            rows[(slug, t_str)] = (slug, t_str, num)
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
            for (_commodity, _ts), (c, t, value) in rows.items():
                cur.execute(
                    "DELETE FROM commodity_prices WHERE commodity = %s AND ts = %s",
                    (c, t),
                )
                cur.execute(
                    "INSERT INTO commodity_prices (commodity, ts, price) "
                    "VALUES (%s, %s, %s)",
                    (c, t, value),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} USDA agricultural trade rows", flush=True)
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
    sys.exit(run_main("usda-fetcher", main))
