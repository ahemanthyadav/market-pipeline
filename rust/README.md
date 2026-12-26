# Rust Pure-DB Pi Jobs

Native ARM64 Rust implementations of the five heavy pure-DB daily Raspberry Pi CronJobs
(see [ADR 0034](../docs/adr/0034-rust-pure-db-pi-jobs.md) for architecture, benchmarks,
and parity proofs).

## Crates & Images

| Directory | Image (ARM64, TX2-built) | Tarball / Unpacked | Binaries / CronJobs | K8s Req / Lim |
|---|---|---|---|---|
| `rust/ta-compute/` | `local/ta-compute-rust:v2` | 28 MB / 96.8 MiB | `ta-compute` (`ta-compute`) | `32Mi` / `64Mi` |
| `rust/stock-metrics/` | `local/stock-metrics-rust:v1` | 28 MB / 96.8 MiB | `stock-metrics` (`stock-metrics`) | `64Mi` / `128Mi` |
| `rust/marketdata-rust/` | `local/marketdata-rust:v2` | 29 MB / 99.3 MiB | `ml3-volatility` (`ml3-volatility`)<br/>`stock-screener` (`stock-screener`)<br/>`prediction-tracker` (`prediction-tracker`) | `64Mi` / `128Mi`<br/>`64Mi` / `128Mi`<br/>`32Mi` / `64Mi` |

> **Adding another Rust pure-DB job?** Add it as a new `[[bin]]` in `rust/marketdata-rust/`
> so it shares the single `Cargo.toml`, `src/lib.rs`, build cache, and 29 MB runtime image.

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
