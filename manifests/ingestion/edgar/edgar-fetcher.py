"""Daily SEC EDGAR filing fetcher via the edgartools library.

Fetches recent SEC EDGAR filings (10-K, 10-Q, 13F, insider forms) for a
default watchlist of CIKs and writes one row per (flow_type, segment, ts)
into capital_flows. Idempotent DELETE+INSERT per (flow_type, segment, ts).
Runs 00:45 PT. EDGAR is free, no API key required (Subject to SEC rate limits).

A dedicated EDGAR filing store does not yet exist in the schema. pipeline_rw
has DML only, so this fetcher writes into the existing capital_flows table
(flow_type = form type, direction = 'filing', ts = filing date,
segment = CIK, amount = NULL). A proper filing store (e.g. a new
edgar_filings hypertable) requires a postgres superuser DDL change and is
documented as a prerequisite — it is NOT created here.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Exit 1 only if zero rows written.
"""

import os
import sys

import psycopg
import edgartools as edgar

from mdjob import run_main

# Default watchlist of CIKs to poll for recent filings.
CIKS = [
    "0000320193",  # Apple
    "0000789019",  # Microsoft
    "0001045810",  # NVIDIA
    "0001652044",  # Alphabet
    "0001326801",  # Amazon
]

FORMS = ["10-K", "10-Q", "13F-HR", "13F-NT", "FORM 4", "FORM 144"]


def fetch_latest() -> dict:
    """Return {(flow_type, segment, ts): (flow_type, direction, ts, amount, segment)}."""
    rows = {}
    for cik in CIKS:
        try:
            filings = edgar.get_filings(cik=cik, form=FORMS)
        except Exception as exc:  # noqa: BLE001 - per-CIK failure must not kill the batch
            print(f"WARN CIK {cik} failed: {exc}", flush=True)
            continue
        if not filings:
            print(f"WARN no filings for CIK {cik}", flush=True)
            continue
        for f in filings:
            form = getattr(f, "form", None) or getattr(f, "form_type", None)
            ts = (
                getattr(f, "filing_date", None)
                or getattr(f, "date_filed", None)
                or getattr(f, "ts", None)
            )
            if form is None or ts is None:
                continue
            ts_str = str(ts)[:10]
            key = (str(form), str(cik), ts_str)
            rows[key] = (str(form), "filing", ts_str, None, str(cik))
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
            for (flow_type, segment, ts), (ft, direction, t, amount, seg) in rows.items():
                cur.execute(
                    "DELETE FROM capital_flows "
                    "WHERE flow_type = %s AND segment = %s AND ts = %s",
                    (ft, seg, t),
                )
                cur.execute(
                    "INSERT INTO capital_flows "
                    "(flow_type, direction, ts, amount, segment) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (ft, direction, t, amount, seg),
                )
                written += 1
    conn.close()
    return written


def main() -> int:
    rows = fetch_latest()
    print(f"fetched {len(rows)} EDGAR filing rows", flush=True)
    if not rows:
        print("ERROR: zero rows fetched", flush=True)
        return 1
    written = write_rows(rows)
    print(f"wrote {written} rows into capital_flows", flush=True)
    return 0


if __name__ == "__main__":
    from mdjob import run_main   # one job_runs row per execution; never fails the job
    sys.exit(run_main("edgar-fetcher", main))
