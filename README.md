# Market Data Pipeline

A daily market-data platform for Indian + global markets running on a 5-node k3s homelab cluster (3× Pi 3/3B+ workers, 1× Jetson TX2 database node, 1× N100 control plane). Orins run voice-services standalone (no k3s).

## Architecture

```
External Sources (Yahoo Finance, NSE API, FRED, RSS, RBI, SEC EDGAR, OpenBB)
        │
        ▼
k3s CronJobs (46 CronJobs in manifests, namespace market-data) — Pacific / IST schedules
  ├── Pi workers (pi1/pi2/pi3): arm64 ingestion (data:v22, light:v5), Rust pure-DB jobs (rust:v3), screener, valuation, ML-1/ML-3
  ├── TX2 (gpu taint): sentiment-scorer (ml:v3, FinBERT), headline-ner (light:v5)
  └── minipc (amd64, CriticalAddonsOnly toleration): 9 OpenBB SDK fetchers (openbb:v3)
        │
        ▼
TimescaleDB 2.30.1-pg16 (TX2, sda4 SSD, PV Retain, schema keys through 34, pg_stat_statements)
        │
        ├──▶ Grafana v12 (minipc, tailnet-only, 17 provisioned dashboards: TimescaleDB + Prometheus + Loki, alert rules)
        ├──▶ Observability: llm-prometheus (tx2, /mnt/tx2-ssd/prometheus-data), Loki (minipc, 3.1.0), Fluent Bit DaemonSet (5/5), Alertmanager (pi3)
        ├──▶ openbb-api (minipc, :6900, openbb:v3, ClusterIP — backs Telegram /openbb)
        ├──▶ marketview (pi1, v18, tailnet-exposed, FastAPI explorer + Kronos overlay)
        ├──▶ Telegram Bot (pi1, v58, morning digest + two-way commands + /openbb + /kronos)
        └──▶ pg-backup (daily pg_dump to pi3 SSD, 7-day retention)
```

**Key design principles:**
- **No container registry** — `arm64` images built natively on TX2 (`marketdata-data`, `marketdata-light`, `marketdata-rust` under `rust/marketdata-rust/` per ADR 0034, `marketdata-ml`, `telegram-digest`, `marketview`); `amd64` OpenBB image (`local/marketdata-openbb:v3`) built on `amd64` with `openbb-build` pre-baked and imported onto `minipc`; all `imagePullPolicy: Never`
- **Idempotent writers** — DELETE+INSERT own `(key, ts)` rows; unique indexes enforce no duplicates
- **`stock_prices.ts = 00:00 UTC`** — all price timestamps are trade-date midnight UTC
- **Own `adj_close`** — total-return close (close × dividend adjustments), never Yahoo's `Adj Close`
- **Valuation is descriptive** — 15-method intrinsic panel never feeds scores/composite
- **`v_*` contract views** — apps read views with `ts >=` bounds; open-ended queries banned
- **All LLM via gateway** — public market data only; never a scoring input; optional Langfuse tracing (`manifests/llm/langfuse_tracing.py`)

## Data Coverage

| Data | Range | Notes |
|------|-------|-------|
| `stock_prices` (SP500/SP400/SP600) | 1962– | 1,503 symbols |
| `stock_prices` (NIFTY500/NIFTYMICROCAP250) | 1991/1996– | 749 symbols |
| `index_prices` (38 tickers) | 1985– | US/Global/India indices |
| `financial_facts` (EDGAR) | 2006– | 502 US companies |
| `financial_facts` (NSE) | 2005– | India quarterly/annual |
| `news_sentiment` / `raw_headlines` | 2026-09-29– | 6 RSS feeds |

## Cluster Nodes

| Node | Hardware | Role |
|------|----------|------|
| `minipc` (k3s-cp) | N100, 4c/16GB, amd64 | Control plane (tainted); pinned Grafana (17 dashboards) + `loki` (`grafana/loki:3.1.0`) + `openbb-api` (`:6900`, `openbb:v3`) + `kube-state-metrics` (`llm` ns) + 9 `local/marketdata-openbb:v3` CronJobs; Kronos ONNX (`:8081`); `k3s-watchdog.sh` (`*/2`) |
| `pi1` | Pi 3 B, 1 GB, 233 GB SSD | Telegram bot (`v58`), `marketview` (`v18`, tailnet-exposed) (pinned); floating ingestion |
| `pi2` | Pi 3 B+, 1 GB | CPU ingestion worker |
| `pi3` | Pi 3 B, 1 GB, USB SSD | `pg-backup`, `alertmanager` (pinned); floating ingestion |
| `ahytx2-desktop` | Jetson TX2, 7.7 GB | TimescaleDB (`pg_stat_statements`), `llm-prometheus` (`/mnt/tx2-ssd/prometheus-data`), sentiment, NER, LLM gateway, `arm64` image builds |
| `orin1` | Orin Nano, 8 GB, GPU | Standalone STT voice (`:8000`, removed from k3s 2026-12-14) |
| `orin2` | Orin Nano, 8 GB, GPU | Standalone TTS voice (`:8001`, removed from k3s 2026-12-14) |
| `pi0` | Pi 1 B+, 512 MB | Pi-hole DNS, out-of-cluster watcher (`nodewatch.sh`) |

All nodes on Tailscale mesh (CGNAT: no inbound ports).

## Quick Start

```bash
# Every new shell
export KUBECONFIG=~/.kube/pi-cluster.yaml

# Read-only DB access
PW=$(kubectl -n market-data get secret timescaledb-auth -o jsonpath='{.data.password}' | base64 -d)
kubectl -n market-data exec timescaledb-0 -- env PGPASSWORD="$PW" psql -U postgres -d postgres -c "<READ-ONLY SQL>"

# Health check
python3 ops-tools/audit-job-runs.py
```

## Key Commands

| Area | Command |
|------|---------|
| Full test suite | `bash tests/run-all.sh` |
| Check docs/manifests sync | `python3 ops-tools/workloads.py --check` |
| Image rebuild cycle | See [deployment-guide.md](docs/deployment-guide.md) |
| DB health check | `python3 ops-tools/audit-job-runs.py` |
| Price audit | `python3 ops-tools/audit-price-adjustments.py` |
| Disk baseline | `python3 ops-tools/disk-baseline.py` |

## Telegram Bot Commands

| Command | Description |
|-------|-------------|
| `/ask <question>` | Question answered from stored facts (numbers checked; Langfuse-traced) |
| `/stock <symbol>` | Price, trend, score, valuation, news |
| `/valuation <symbol>` | All 15 intrinsic valuation methods + outlier flags |
| `/openbb [price\|quote\|news\|profile] <symbol>` | Delayed US market quotes, profiles, and news via `openbb-api` (`minipc:6900`) |
| `/kronos [symbol]` | Kronos ONNX direction read on 128-day TimescaleDB bars (`minipc:8081`, default `^GSPC`) |
| `/top <factor> <universe>` | Best by value/quality/growth/momentum/risk |
| `/multibagger <universe>` | Small, fast-growing, high-return candidates |
| `/sectors <universe>` | Sector medians + fair-value gap |
| `/regime` | Breadth/trend/momentum traffic light |
| `/scorecard` | Prediction scorecard (30/91/182d benchmark-relative outcomes) |
| `/earnings` | Upcoming earnings calendar (watchlist + core top-25) |
| `/methods [key]` | 34-row valuation & scientific methods catalog |
| `/calibration` | Factor ICs, archetype returns, and shrunk weights |
| `/world <region>` | Regional indices: close, day, 1m, YTD |
| `/sp500` | S&P 500 deep dive |
| `/help` | All commands |

## Cluster Access

```bash
# Admin workstation
export KUBECONFIG=~/.kube/pi-cluster.yaml
kubectl get nodes
kubectl -n market-data get cronjobs
kubectl -n market-data get pods
```

## Data Contracts

Applications read **contract views** (`v_latest_prices`, `v_latest_scores`, `v_latest_valuations`, `v_sector_latest`, `v_valuation_methods`, etc.) — never base tables. Views carry `ts >=` bounds for hypertable query performance.

Schema changes via additive keys in `manifests/timescaledb/schema-configmap.yaml`, applied via `schema-job.yaml` (never ad-hoc psql DDL).

## Backup & Restore

| Component | Schedule | Retention | Location |
|-----------|----------|-----------|----------|
| TimescaleDB (pg_dump) | Daily 01:30 PST | 7 days | pi3 SSD + workstation copy |
| k3s control-plane | Daily 03:30 PST | 14 days | Workstation + pi3 copy |

Restore drill documented in [backup-restore-runbook.md](docs/backup-restore-runbook.md).

## Documentation

Complete index of all 30 docs, 35 ADRs, root/hardware/rust docs, and 35 `.opencode/` specs: **[docs/README.md](docs/README.md)**.

| Doc | Purpose |
|-----|---------|
| [docs/README.md](docs/README.md) | Complete documentation index (all repo docs, ADRs, `.opencode/` specs) |
| [docs/adr/README.md](docs/adr/README.md) | All 35 Architecture Decision Records (`0001`–`0034`, two `0033` entries) |
| [market-data-architecture.md](docs/market-data-architecture.md) | Canonical architecture (this repo's source of truth) |
| [system-architecture-visual.md](docs/system-architecture-visual.md) | Mermaid diagrams (deployment, temporal, data flow, ER) |
| [market-data-pipeline-operations-manual.md](docs/market-data-pipeline-operations-manual.md) | Runbooks, copy-paste commands, failure runbook |
| [deployment-guide.md](docs/deployment-guide.md) | Image rebuild + apply + validate workflow |
| [backup-restore-runbook.md](docs/backup-restore-runbook.md) | TimescaleDB & k3s control-plane backup/restore map |
| [database-contract.md](docs/database-contract.md) | Published `v_*` contract views, schema-change process, role matrix |
| [node-roles.md](docs/node-roles.md) | Per-node responsibilities, blast radius |
| [market-data-telegram-bot.md](docs/market-data-telegram-bot.md) | Telegram bot, digest, alerts, and two-way commands as built |
| [evidence-based-signals-roadmap.md](docs/evidence-based-signals-roadmap.md) | Research-backed signals & EV-0 acceptance gates |
| [data-gaps.md](docs/data-gaps.md) | Known data gaps (`DG-01…DG-20`), status, priority |
| [pending-tasks.md](docs/pending-tasks.md) | Single task tracker |
| [rust/README.md](rust/README.md) | Unified Rust pure-DB Pi jobs crate (`local/marketdata-rust:v3`, ADR 0034) |
| [hardware/CONTROL-PLANE-MIGRATION.md](hardware/CONTROL-PLANE-MIGRATION.md) | Control-plane migration runbook (`pi2` → N100 bare-metal `minipc`) |
| [AGENTS.md](AGENTS.md) | Binding agent ground rules, invariants, DB access, docs discipline |

## Contributing

1. Run `bash tests/run-all.sh` before any push
2. Run `python3 ops-tools/workloads.py --check` to verify docs/manifests sync
3. Conventional commits (`fix:`, `feat:`, `docs:`, etc.)
4. No secrets in git (use `.secrets.env`, `.hosts.env` — both gitignored)
5. No IP addresses in tracked files (use node names; real IPs in `.hosts.env`)

## License

Proprietary — private homelab project.