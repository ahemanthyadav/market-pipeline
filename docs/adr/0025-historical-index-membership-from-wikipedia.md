# 0025. Historical S&P 500 membership from Wikipedia's changes table; NSE deferred

- Date: 2026-10-26
- Status: accepted

## Context
EV-1 (evidence roadmap Phase 0) is the blocking item for every US price-signal result: the
2026-10 EV-0 run showed low-vol/low-beta coming out with the *wrong sign* because today's
constituents include firms that were volatile small winners before joining — survivorship
bias baked into the sample. Fixing it needs point-in-time index membership. Candidate
sources: S&P DJI's official change history (press releases only, no bulk file, commercial
products license the data), CRSP/Compustat (paid), scraping press releases (fragile), or
Wikipedia's maintained tables. For the Nifty 500, NSE publishes reconstitution circulars
as PDFs, scattered across press pages.

## Decision
1. **US from Wikipedia**: the `constituents` table ("List of S&P 500 companies" — current
   members with their own "Date added") plus the `changes` table ("Historical components
   of the S&P 500" — effective date / added / removed, ~400 rows). `membership_history.py`
   (screener toolkit) rebuilds `index_membership` intervals monthly from both; the whole
   (SP500, wikipedia) slice is replaced per run, so upstream corrections land automatically.
2. **Interval semantics**: `removed IS NULL` = current member; `added = 1900-01-01` =
   "member since before the records". Backtests must clip to the window the source covers.
3. **India deferred, decision recorded**: NSE circulars are unstructured PDFs — a separate
   session with its own parsing approach. `universe_membership_snapshots` (accruing since
   2026-10-18) builds the forward history for both universes in the meantime, and EV-1's
   blocking effect was on *US* signals.

## Consequences
- US EV-0 runs can select point-in-time members (join `index_membership` on the signal
  date) from roughly 2012 comprehensively, selected changes back to 1976. The pre-2012
  thinness is a known limit, recorded here; it still removes the bias from the decade the
  harness actually tests.
- Wikipedia is a community source: the loader validates row counts (refuses implausibly
  small tables) and cross-checks the reconstructed current set against
  `universe_constituents` (drift > 10 symbols fails the run) before replacing anything.
- Ticker spellings are normalized to the universe's Yahoo form (`BRK.B` → `BRK-B`), so
  joins against `stock_prices`/`universe_constituents` need no mapping table.
- If a better bulk source ever lands (e.g. licensed CRSP), `source` keys the slice — load
  it alongside and compare before switching.

## Amendment (2026-12-26): India NIFTY 500 loader & reconstitution circular runbook

`manifests/stock-screener/scripts/nifty_membership.py` (tested in `tests/test_membership_history.py`)
adds the companion India loader (`universe='NIFTY500'`, `source='nse_reconstitution'`).
On 2026-12-26, seeding from `ind_nifty500list.csv` + the 11 weekly `universe_membership_snapshots`
(`--from-snapshots`) wrote **502** point-in-time intervals (`current=500`, `events=5`, `dangling=0`,
`drift=4`). Pre-2026-10 history unlocks once historical NSE semi-annual reconstitution circulars
(effective end of March & September) are supplied to `--circulars-dir`.

### 1. Collecting circulars & supported formats
Place files in a local folder (e.g. `out/nse-circulars/`, gitignored; 10 semi-annual circulars ≈ 5 years)
downloaded from NiftyIndices Press Releases / NSE Circulars (searching `"Replacement of stocks"` / `"NIFTY 500"`).
`load_circular_dir()` reads every file in sorted order:

1. **Normalized `.csv` (recommended — zero ambiguity):**
   ```csv
   effective_date,action,symbol
   2025-03-28,excluded,OLDCO
   2025-03-28,included,NEWCO
   ```
   `action` accepts `add`/`added`/`included`/`inclusion`/`in` and `remove`/`removed`/`excluded`/`exclusion`/`out`.
   Bare NSE symbols auto-suffix `.NS`; demerger `DUMMY*` placeholders are skipped.
2. **Extracted `.txt` / `.md`** (e.g. `pdftotext -layout circular.pdf circular.txt`):
   Must include an `effective from <Date>` / `Effective date: <Date>` line and a `NIFTY 500` section
   followed by paired `Excluded   Included` columns or separate `Excluded` / `Included` blocks.
3. **Raw `.pdf`:** parsed via `pypdf` (`PdfReader`). Note that `pypdf` is **not** installed in
   `local/marketdata-data` (`manifests/images/data/requirements.lock`), so run PDFs from the
   Admin Workstation (with `pypdf` or `pdftotext -layout`) or convert to `.csv`/`.txt`.

### 2. Dry-run, load & verify (Admin Workstation + port-forward)
Always combine `--circulars-dir` with `--from-snapshots` so pre-2026-10 circulars merge cleanly
with post-2026-10 weekly snapshots:

```bash
export KUBECONFIG=~/.kube/pi-cluster.yaml
# Terminal 1:
kubectl -n market-data port-forward svc/timescaledb 15432:5432

# Terminal 2: dry-run (checks events, dangling == 0, drift <= 25; writes nothing)
PW=$(kubectl -n market-data get secret pipeline-db-rw -o jsonpath='{.data.password}' | base64 -d)
PYTHONPATH=manifests/_common PGHOST=127.0.0.1 PGPORT=15432 PGUSER=pipeline_rw PGPASSWORD="$PW" PGDATABASE=postgres \
  python3 manifests/stock-screener/scripts/nifty_membership.py \
  --circulars-dir out/nse-circulars --from-snapshots --dry-run

# Load idempotently (replaces universe='NIFTY500', source='nse_reconstitution' and logs job_runs)
PYTHONPATH=manifests/_common PGHOST=127.0.0.1 PGPORT=15432 PGUSER=pipeline_rw PGPASSWORD="$PW" PGDATABASE=postgres \
  python3 manifests/stock-screener/scripts/nifty_membership.py \
  --circulars-dir out/nse-circulars --from-snapshots
```

Check `dangling=0` (non-zero indicates a ticker rename like `ZOMATO`→`ETERNAL` or a missing
ad-hoc delisting circular) and verify DB intervals:

```bash
PW_PG=$(kubectl -n market-data get secret timescaledb-auth -o jsonpath='{.data.password}' | base64 -d)
kubectl -n market-data exec timescaledb-0 -- env PGPASSWORD="$PW_PG" psql -U postgres -d postgres -c "
SELECT universe, source, count(*) AS intervals, min(added), max(added),
       count(*) FILTER (WHERE removed IS NOT NULL) AS exited_names
FROM index_membership GROUP BY 1, 2 ORDER BY 1, 2;"
```

### 3. Backfill exited-symbol prices & re-run EV-0 PIT
Pre-2026-10 excluded symbols not currently in `universe_constituents` will lack bars in `stock_prices`
until backfilled. Identify missing exited symbols:

```sql
SELECT DISTINCT symbol FROM index_membership
 WHERE universe = 'NIFTY500' AND removed IS NOT NULL
EXCEPT
SELECT DISTINCT symbol FROM stock_prices;
```

Backfill available Yahoo history (`stock_prices.py` `mode=max`), then re-run EV-0 point-in-time
validation on India (`composite_v2` + IIM-A 4F alpha):

```bash
export PSQL_CMD="kubectl -n market-data exec -i timescaledb-0 -- env PGPASSWORD=$PW_PG psql -U postgres -d postgres"
python3 ops-tools/ev0.py export
python3 ops-tools/ev0.py run-pit
```
