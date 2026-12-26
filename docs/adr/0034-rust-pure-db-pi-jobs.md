# 0034. Rust rewrites for heavy pure-DB Raspberry Pi CronJobs

- Date: 2026-12-26
- Status: accepted (all 5 heavy pure-DB daily Pi CronJobs live in Rust on `pi1`/`pi2`/`pi3`: `ta-compute`, `stock-metrics`, `ml3-volatility`, `stock-screener`, `prediction-tracker`)

## Context

The three Raspberry Pi 3B+ workers (`pi1`, `pi2`, `pi3`) each have 905 MiB of usable
RAM and four modest Cortex-A53 cores. Running daily compute-heavy pure-DB jobs in
Python + pandas + scipy (`local/marketdata-data`, 276 MB gzipped / 970.9 MiB unpacked)
caused three recurring pain points:

1. **Memory pressure:** `stock-metrics`, `stock-screener`, and `ml3-volatility` each
   requested `512Mi` (limit `1Gi` — exceeding a Pi's physical RAM, risking node-wide
   freezes as seen on 2026-12-19 and 2026-12-24). Combined requests across the five
   pure-DB daily jobs totaled **1,920 MiB**.
2. **Wall-clock latency & SQL round-trip churn:** The same five jobs averaged **~15.7 min**
   daily (up to **~28 min** peak) — led by `ml3-volatility` (507.4 s in SciPy Nelder-Mead
   across 2,245 symbols), `stock-metrics` (237–727 s over ~52,500 row-by-row SQL round-trips
   and 2,249 DataFrames), `stock-screener` (68–172 s over 5× redundant full-table scans),
   and `prediction-tracker` (40–167 s due to N+1 per-row outcome price lookups).
3. **Slow image distribution:** Every `marketdata-data` rebuild took ~95 s per Pi to
   import (~276 MB tarball) even for small pure-DB compute tweaks.

## Decision

1. **Port all five heavy pure-DB daily Pi CronJobs to native ARM64 Rust binaries** while
   preserving exact floating-point parity, DELETE+INSERT idempotency (ADR 0005),
   rule-9 bounded hypertable scans, `job_runs` telemetry, and non-root minimal containers
   (`debian:bookworm-slim`, uid 1000, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`):
   - **Single unified crate & image (`rust/marketdata-rust/` → `local/marketdata-rust:v3`):**
     all 5 binaries (`ta-compute`, `stock-metrics`, `ml3-volatility`, `stock-screener`,
     `prediction-tracker`) share one `src/lib.rs` and ship in a single **30 MB gzipped /
     101.8 MiB unpacked** ARM64 container (importing on each Pi in ~12–14 s).
   - **Continuous performance observability (Schema 34 + Grafana):** `job_runs` persists
     `peak_rss_mb` (Linux `VmHWM` in MB) and `node_name` (Kubernetes Downward API) from
     both `rust/marketdata-rust/src/lib.rs` and `manifests/_common/mdjob.py`, surfaced in
     the Grafana **Pipeline Performance** dashboard (`uid: pipeline-performance`) with a
     **`job-runtime-regression`** alert (`>3×` 14-day median and `>60 s`).
2. **Keep I/O-bound fetchers, rapid-iteration research/valuation engines, and Python
   reference implementations in Python (`marketdata-data` / `marketdata-light`):**
   - External HTTP/yfinance/EDGAR/NSE/RSS scrapers (`stock-prices`, `stock-fundamentals`,
     `nse-fundamentals`, `earnings-calendar`, `rates-fetcher`, etc.) are network/rate-limit
     bound — Rust yields negligible wall-time benefit.
   - `valuation.py` (71 KB, 15 methods under active iteration) and `stock_report.py` (~7.5 s)
     stay in Python for iteration velocity.
   - Every ported Python script remains in `manifests/` as the unit-tested reference oracle
     and instant rollback target (revert the CronJob `image:` and `command:` to `marketdata-data`).
3. **Fix silent SQL anti-patterns discovered during parity verification:**
   - Replace per-symbol/per-row DELETE+INSERT loops with chunked `DELETE ... USING unnest(...)`
     + `INSERT ... SELECT * FROM unnest(...)` bounded by `ts >= min_ts AND ts <= max_ts`
     (chunk pruning + atomic per-chunk/per-universe transactions).
   - Bound hot-path reads (`stock_prices` 450d lookback with automatic `<265`-bar fallback;
     `stock_metrics_daily` 30d lookback with fallback; single-pass shared load across all
     active symbols in `stock-screener`).
   - Fixed a silent Python bug caught by parity diffing: `stock_screener.py`'s
     `latest_metrics()` used `ORDER BY symbol, metric, ts DESC` with last-row-wins dict
     assignment, causing a single stale SP600 constituent (`2026-11-27`) to overwrite all
     589 SP600 symbols with month-old metrics. Fixed in both Rust (exact `(symbol, ts)` join)
     and Python (`ts ASC`).
   - Enable `REPRICE_VALUE=1` (live-price repricing of weekly Yahoo ratio snapshots) in
     `stock-screener` by default.
   - Use exact IEEE-754 decimal formatting (`format!("{x:.prec$}")`) in `prediction-tracker`
     to match Python `round()` bit-for-bit on half-way ties.

## Measured Impact (Live Apples-to-Apples on `pi2` vs TimescaleDB on TX2, 2026-12-26)

| CronJob | Image | Python Wall (`pi2` / 14d avg–max) | Rust Wall (`pi2`) | Speedup | Peak RSS (Py → Rust) | K8s Req / Lim | Live DB Parity |
|---|---|---:|---:|---:|---:|---:|---|
| `ml3-volatility` | `local/marketdata-rust:v2` | 507.4 s (8m27s) | **7.60–7.78 s** | **65×–66.7×** | ~229 MB* → **33.9 MB** | `512Mi/1Gi` → **`64Mi/128Mi`** | 6,687 / 6,687 (`max_rel = 4.76e-14`) |
| `stock-metrics` | `local/stock-metrics-rust:v1` | 232.5 s (237–727 s) | **8.12–8.69 s** | **27×–85×** | 89.1 MB → **19.1 MB** | `512Mi/1Gi` → **`64Mi/128Mi`** | 26,689 / 26,689 (`max_rel = 8.82e-16`) |
| `stock-screener` | `local/marketdata-rust:v2` | 60.95 s (68–172 s) | **11.68–11.99 s** | **5.2×–14.7×** | 113.3 MB → **22.6 MB** | `512Mi/1Gi` → **`64Mi/128Mi`** | 1,647 / 1,647 non-SP600 = 0 diffs |
| `prediction-tracker` | `local/marketdata-rust:v2` | 16.02 s snap (40.5–166.5 s w/ resolve) | **10.20–12.85 s** snap | **1.3×–1.6×** snap (bulk resolve) | 41.2 MB → **5.7 MB** | `128Mi/512Mi` → **`32Mi/64Mi`** | 0 non-SP600 diffs (16,660 rows) |
| `ta-compute` | `local/ta-compute-rust:v2` | 14.40 s (16–18 s) | **3.59–4.37 s** | **3.3×–4.3×** | 97.9 MB → **7.2 MB** | `256Mi/1Gi` → **`32Mi/64Mi`** | 378 / 378 (`max_rel = 7.57e-13`) |
| **Total (5 daily jobs)** | 3 tiny images (~28–29 MB ea) | **~831 s `pi2` / ~15.7 m avg (28 m peak)** | **~42 s** | **~20×–40×** | **-80% to -93%** | **1,920 → 256 MiB req** | Exact f64 parity |

*\*Workstation pure-compute CSV parity benchmarks (no DB network): `ml3-volatility` **149.7× faster** (126 ms vs 18.86 s, 13.6× less RAM), `stock-metrics` **17.6× faster** (149 ms vs 2.63 s), `ta-compute` **8.7× faster** (44.5 ms vs 387 ms, 22.9× less RAM).*

## Consequences

- **Pi stability:** Every one of the five jobs now fits comfortably inside `64Mi`–`128Mi`
  cgroup limits (never capable of freezing a 905 MiB Pi). Combined scheduled memory requests
  dropped by **1,664 MiB**.
- **Nightly chain headroom:** The 02:00–03:00 PT screener/metrics/volatility chain now
  finishes its pure-DB stages in seconds rather than colliding with downstream jobs.
- **Maintenance contract:** Any formula change to these five jobs must be applied in `rust/`
  (and kept in sync with the Python oracle if still tested under `tests/`), verified with
  `cargo test --release` + live DB parity diff, built natively on TX2 (ops manual §6.1),
  archived to `/mnt/tx2-ssd/image-tarballs/` with `SHA256SUMS.all` regenerated, and imported
  onto `pi1`/`pi2`/`pi3`. New Rust pure-DB binaries should be added as `[[bin]]` targets in
  `rust/marketdata-rust/` rather than creating additional base images.
- **No `postgres` binary-protocol surprises:** Every Rust writer explicitly matches column
  widths (`i16` for `smallint`, `i32` for `integer`, `i64` for `bigint`, `NaiveDate` for
  `date`, explicit `DateTime<Utc>` bounds instead of `$N - interval`) and logs `job_runs`
  warnings to stderr rather than swallowing errors.
