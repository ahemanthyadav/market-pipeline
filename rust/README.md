# Rust Pure-DB Pi Jobs

Native ARM64 Rust implementations of the five heavy pure-DB daily Raspberry Pi CronJobs
(see [ADR 0034](../docs/adr/0034-rust-pure-db-pi-jobs.md) for architecture, benchmarks,
and parity proofs).

## Unified Crate & Image

All five pure-DB Rust binaries ship in **one** Cargo package (`rust/marketdata-rust/`) and **one** ARM64 container image (**`local/marketdata-rust:v3`**, 30 MB gzipped / 101.8 MiB unpacked, ~12–14 s Pi import):

| Binary / CronJob | Schedule (PT) | K8s Req / Lim | Live `pi2` Wall / Peak RSS |
|---|---|---|---|
| `ta-compute` | `30 0 * * *` | `32Mi` / `64Mi` | 3.6–5.8 s / 7.4 MB |
| `stock-metrics` | `0 2 * * *` | `64Mi` / `128Mi` | 8.1–12.1 s / 19.2 MB |
| `stock-screener` | `15 2 * * *` | `64Mi` / `128Mi` | 11.7–21.9 s / 22.6 MB |
| `prediction-tracker` | `40 2 * * *` | `32Mi` / `64Mi` | 10.2–12.9 s / 5.7 MB |
| `ml3-volatility` | `0 3 * * *` | `64Mi` / `128Mi` | 7.0–7.8 s / 34.0 MB |

> **Adding another Rust pure-DB job?** Add a `[[bin]]` entry in `rust/marketdata-rust/Cargo.toml`
> and `COPY` it in `rust/marketdata-rust/Dockerfile` so it shares `src/lib.rs` (including
> automatic `job_runs.peak_rss_mb` + `node_name` telemetry) and the single 30 MB image.

## Quick Verification & Parity

Every Dockerfile runs `cargo test --release && cargo build --release` during the builder stage:

```bash
# Local amd64 smoke build + unit tests (does not touch cluster)
docker build -t local/marketdata-rust:amd64-test rust/marketdata-rust
docker rmi local/marketdata-rust:amd64-test
```

Offline `--csv` parity & compute benchmark modes (no DB needed):
- `ta-compute --csv index_prices.csv` — reads `ticker,ts,close`, emits `{ticker: {indicator: val}}` JSON.
- `stock-metrics --csv stock_prices.csv` — reads `symbol,ts,close,volume,adj_close`, emits `{symbol: {metric: val}}` JSON.
- `ml3-volatility --csv prices.csv [--horizon 1] [--models ewma,garch,gjr_garch]` — reads `symbol,ts,close`, emits `{symbol: {model: forecast}}` JSON.

## Environment Variables

All five binaries read standard cluster DB credentials (`PGHOST`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`) and log wall time + `/proc/self/status` `VmHWM` peak RSS plus one `job_runs` row per run:

- `stock-metrics`: optional `UNIVERSE_LIMIT`, `CHUNK_SIZE` (default `200`).
- `stock-screener`: `FUND_SOURCE` (`facts` | `yfinance`), `REPRICE_VALUE` (default `1`), `SECTOR_NEUTRAL` (`0` | `blend` | `1`), `DRY_RUN` (`1`), `UNIVERSE_LIMIT`.
- `ml3-volatility`: CLI flags `[run] [--days 252] [--horizon 1] [--models ewma,garch,gjr_garch] [--symbols A,B]`.

## Building & Deploying to the Cluster

Follow [docs/market-data-pipeline-operations-manual.md §6.1](../docs/market-data-pipeline-operations-manual.md)
(native ARM64 build on TX2, archive to `/mnt/tx2-ssd/image-tarballs/` with `SHA256SUMS.all`
regenerated, `k3s ctr -n k8s.io images import` on `pi1`/`pi2`/`pi3`, remove superseded tag
by exact name, apply manifest, verify canary + DB + `job_runs`).
