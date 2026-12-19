# Market Data Pipeline

A daily market-data platform for Indian + global markets running on a 5-node k3s homelab cluster (4× Pi 3/3B+ workers, 1× Jetson TX2 database node, 1× N100 control plane). Orins run voice-services standalone (no k3s).

## Architecture

```
External Sources (Yahoo Finance, NSE API, FRED, RSS, RBI, SEC EDGAR)
        │
        ▼
k3s CronJobs (36 jobs, namespace market-data) — node-local schedules
        │
        ▼
TimescaleDB 2.30.1-pg16 (TX2, sda4 SSD, PV Retain)
        │
        ├──▶ Grafana v12 (pi3, tailnet-only, 6 dashboards, 3 alert rules)
        ├──▶ Telegram Bot (pi1, morning digest + two-way commands)
        └──▶ pg-backup (daily pg_dump to pi3 SSD, 7-day retention)
```

**Key design principles:**
- **No container registry** — images built natively on TX2, distributed as tarballs, `imagePullPolicy: Never`
- **Idempotent writers** — DELETE+INSERT own `(key, ts)` rows; unique indexes enforce no duplicates
- **`stock_prices.ts = 00:00 UTC`** — all price timestamps are trade-date midnight UTC
- **Own `adj_close`** — total-return close (close × dividend adjustments), never Yahoo's `Adj Close`
- **Valuation is descriptive** — 15-method intrinsic panel never feeds scores/composite
- **`v_*` contract views** — apps read views with `ts >=` bounds; open-ended queries banned
- **All LLM via gateway** — public market data only; never a scoring input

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
| `minipc` (k3s-cp) | N100, 4c/16GB, amd64 | Control plane (tainted) |
| `pi1` | Pi 3 B, 1 GB, 233 GB SSD | Telegram bot, marketview (pinned) |
| `pi2` | Pi 3 B+, 1 GB | CPU ingestion fallback |
| `pi3` | Pi 3 B, 1 GB, USB SSD | Grafana, pg-backup (pinned) |
| `ahytx2-desktop` | Jetson TX2, 7.7 GB | TimescaleDB, sentiment, LLM gateway, image builds |
| `orin1` | Orin Nano, 8 GB, GPU | STT/TTS voice (tainted `gpu=orin:NoSchedule`) |
| `orin2` | Orin Nano, 8 GB, GPU | Voice + robotics (tainted `gpu=orin:NoSchedule`) |
| `pi0` | Pi 1 B+, 512 MB | Pi-hole DNS, out-of-cluster watcher |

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
| `/ask <question>` | Question answered from stored facts (numbers checked) |
| `/stock <symbol>` | Price, trend, score, valuation, news |
| `/valuation <symbol>` | All 15 intrinsic valuation methods |
| `/top <factor> <universe>` | Best by value/quality/growth/momentum/risk |
| `/multibagger <universe>` | Small, fast-growing, high-return candidates |
| `/sectors <universe>` | Sector medians + fair-value gap |
| `/top growth sp500` | Best growth stocks in S&P 500 |
| `/multibagger sp500` | Multibagger candidates in S&P 500 |
| `/regime` | Breadth/trend/momentum traffic light |
| `/world asia` | Asian indices: close, day, 1m, YTD |
| `/sp500` | S&P 500 deep dive |
| `/valuation PLTR` | All 15 intrinsic valuation methods |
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

| Doc | Purpose |
|-----|---------|
| [market-data-architecture.md](docs/market-data-architecture.md) | Canonical architecture (this repo's source of truth) |
| [system-architecture-visual.md](docs/system-architecture-visual.md) | Mermaid diagrams (deployment, temporal, data flow, ER) |
| [market-data-pipeline-operations-manual.md](docs/market-data-pipeline-operations-manual.md) | Runbooks, copy-paste commands, failure runbook |
| [deployment-guide.md](docs/deployment-guide.md) | Image rebuild + apply + validate workflow |
| [node-roles.md](docs/node-roles.md) | Per-node responsibilities, blast radius |
| [data-gaps.md](docs/data-gaps.md) | Known data gaps, status, priority |
| [pending-tasks.md](docs/pending-tasks.md) | Single task tracker |
| [data-foundations-schema-draft-2026-10-10.md](docs/data-foundations-schema-draft-2026-10-10.md) | Original schema design |
| [data-gaps.md](docs/data-gaps.md) | Data gaps inventory |

## Contributing

1. Run `bash tests/run-all.sh` before any push
2. Run `python3 ops-tools/workloads.py --check` to verify docs/manifests sync
3. Conventional commits (`fix:`, `feat:`, `docs:`, etc.)
4. No secrets in git (use `.secrets.env`, `.hosts.env` — both gitignored)
5. No IP addresses in tracked files (use node names; real IPs in `.hosts.env`)

## License

Proprietary — private homelab project.