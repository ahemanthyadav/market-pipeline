---
name: rust-pi-job
description: Use when building, modifying, parity-testing, or deploying pure-DB Raspberry Pi CronJobs in the unified Rust crate rust/marketdata-rust/ (local/marketdata-rust, ADR 0034).
---

# Rust pure-DB Pi jobs

Native ARM64 Rust binaries live in a single Cargo crate at `rust/marketdata-rust/` and ship in one image (`local/marketdata-rust`, ADR 0034).

## Scope rule

- **Use Rust** for heavy pure-DB daily Pi CronJobs (`ta-compute`, `stock-metrics`, `stock-screener`, `prediction-tracker`, `ml3-volatility`, or new pure-DB compute jobs that benefit from low RSS on 1 GB Pis).
- **Keep Python** for HTTP scrapers, `yfinance`, OpenBB (`amd64`), and LLM gateway jobs.

## Crate conventions

- Add a new job as a `[[bin]]` target in `rust/marketdata-rust/Cargo.toml` and `COPY` the binary in `rust/marketdata-rust/Dockerfile` so it stays in the single image.
- Reuse `src/lib.rs` helpers: standard DB env vars (`PGHOST`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`), wall-time logging, and automatic `job_runs.peak_rss_mb` (from `/proc/self/status` `VmHWM`) + `node_name` telemetry.

## Database and parity rules

- Read application contract views (`v_*`, ADR 0032) with explicit `ts >=` bounds on hypertables.
- Write idempotently using scoped `DELETE+INSERT` inside a transaction (`sql-conventions`).
- Support an offline `--csv` parity mode (like `ta-compute`, `stock-metrics`, and `ml3-volatility`) and verify numerical parity against the Python reference before cutting over any CronJob.

## Build, test, and deploy

1. **Local amd64 smoke build + unit tests** (Dockerfile runs `cargo test --release && cargo build --release`):
   ```bash
   docker build -t local/marketdata-rust:amd64-test rust/marketdata-rust
   docker rmi local/marketdata-rust:amd64-test
   ```
2. **Ship ARM64 to the cluster** following `image-build-and-ship` (ops manual §6.1): native ARM64 build on TX2 → archive to `/mnt/tx2-ssd/image-tarballs/` with `SHA256SUMS.all` regenerated → import on `pi1`, `pi2` (detached), `pi3` → remove superseded tag by exact name.
3. **Validate live** with `canary-validate` and inspect both DB outputs and the new `job_runs` row (`peak_rss_mb`, `node_name`, duration).
