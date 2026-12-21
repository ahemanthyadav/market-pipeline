"""Daily SDMX interest-rate fetcher via the sdmx1 library.

Fetches reference interest rates from ECB, IMF and OECD via the unified
sdmx1 interface and writes one row per (rate_name, ts) into interest_rates.
Idempotent DELETE+INSERT per (rate_name, ts). Runs 00:15 PT.
SDMX sources are free, no API key required.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys

import psycopg
import sdmx1

from mdjob import run_main

SOURCES = [
    "ECB",
    "IMF",
    "OECD",
]


def fetch_latest() -> dict:
    """Return {(rate_name, ts): (rate_name, ts, value)}."""
    rows = {}
    for source in SOURCES:
        try:
            client = sdmx1.Client(source=source)
            data = client.get_data()
        except Exception as exc:  # noqa: BLE001 - per-source failure must not kill the batch
            print(f"WARN {source} failed: {exc}", flush=True)
            continue
        if not data:
            print(f"WARN no data for {source}", flush=True)
            continue
        for obs in data:
            rate_name = (
                getattr(obs, "rate_name", None)
                or getattr(obs, "series", None)
                or getattr(obs, "key", None)
            )
            ts = getattr(obs, "ts", None) or getattr(obs, "time_period", None)
            value = getattr(obs, "value", None)
            if rate_name is None or ts is None or value is None:
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            ts_str = str(ts)[:10]
            key = (str(rate_name), ts_str)
            rows[key] = (str(rate_name), ts_str, value)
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
            for (rate_name, ts), (rn, t, value) in rows.items():
                cur.execute(
                    "DELETE FROM interest_rates WHERE rate_name = %s AND ts = %s",
                    (rn, t),
                )
                cur.execute(
                    "INSERT INTO interest_rates (rate_name, ts, value) "
                    "VALUES (%s, %s, %s)",
                    (rn, t, value),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} SDMX rate series", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into interest_rates", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("sdmx-fetcher", main))
