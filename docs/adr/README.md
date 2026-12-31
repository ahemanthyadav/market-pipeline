# Architecture Decision Records (ADRs)

Long-shelf-life architecture and operational decisions for `marketdata`.
There are **37 ADRs** (`0001`–`0036`, with two `0033` entries kept under their original filenames to preserve existing cross-references). Add new ADRs starting at `0037` using [`.opencode/skills/adr/SKILL.md`](../../.opencode/skills/adr/SKILL.md).

Back to the [documentation index](../README.md).

| ADR | Date | Status | Title |
|---|---|---|---|
| [0001](0001-max-locks-256.md) | 2026-10-04 | accepted | Raise Postgres `max_locks_per_transaction` to 256 |
| [0002](0002-pdt-schedules-stay.md) | 2026-10-04 | accepted | Keep all CronJob schedules as-is despite the PDT discovery |
| [0003](0003-per-symbol-backfills.md) | 2026-10-04 | accepted | Max-history backfills fetch per-symbol, not in chunks |
| [0004](0004-no-registry.md) | 2026-09-30 *(rec. 2026-10-04)* | accepted *(amended by 0036)* | No container registry — TX2-native builds distributed as tarballs |
| [0005](0005-delete-insert-idempotency.md) | 2026-09-30 *(rec. 2026-10-04)* | accepted | Row-level DELETE+INSERT as the universal idempotent writer pattern |
| [0006](0006-index-prices-pure-daily.md) | 2026-10-03 *(rec. 2026-10-04)* | accepted | `index_prices` stays pure-daily; intraday lives in `intraday_prices` |
| [0007](0007-sentiment-cpu-not-gpu.md) | 2026-09-30 *(rec. 2026-10-04)* | accepted | Sentiment scoring runs on CPU (FinBERT), not the TX2 GPU |
| [0008](0008-no-heavy-orchestration.md) | 2026-10-04 | accepted | No Longhorn, Loki, Argo/Tekton, or Citus on this cluster *(Loki 3.1.0 later added on `minipc` amd64)* |
| [0009](0009-telegram-digest-and-alert-channel.md) | 2026-10-09 | accepted (deployed) | Telegram bot: one channel for the daily digest and pipeline alerts |
| [0010](0010-headline-extraction-gazetteer-first.md) | 2026-10-09 | accepted (deployed) | Headline extraction v1: gazetteer-first, deterministic — no model on the TX2 |
| [0011](0011-node-local-stats-logging.md) | 2026-10-10 | accepted (deployed) | Node-local stats logging: root-cron CSV on every host |
| [0012](0012-telegram-multi-user.md) | 2026-10-12 | accepted (deployed) | Telegram bot becomes multi-user: owner + `bot_users`, everyone has their own setup |
| [0013](0013-stock-prices-trade-date-timestamps.md) | 2026-10-13 | accepted | `stock_prices.ts` is midnight UTC on the trade date |
| [0014](0014-own-total-return-adj-close.md) | 2026-10-18 | accepted | `adj_close` is our own total-return series, not Yahoo's Adj Close |
| [0015](0015-point-in-time-fundamentals.md) | 2026-10-18 | accepted | Point-in-time fundamentals in `financial_facts`; the screener reads them with a staleness guard |
| [0016](0016-hypertable-chunk-sizing.md) | 2026-10-18 | accepted | One-year chunks for long-history hypertables; old weekly chunks merged; hot queries bounded in time |
| [0017](0017-least-privilege-db-roles.md) | 2026-10-18 | accepted | Readers get least-privilege DB roles; pipeline jobs stay on `postgres` for now |
| [0018](0018-signals-gated-by-ev0.md) | 2026-10-18 | accepted | No scoring change without passing EV-0; the composite stays as is after the first run |
| [0019](0019-no-ups.md) | 2026-10-18 | accepted (owner decision) | No UPS — a mains loss is an accepted, self-recovering outage |
| [0020](0020-repo-layout-stays.md) | 2026-10-18 | accepted | Repo layout stays; CronJob safeguards are enforced by a test, not a kustomize base |
| [0021](0021-india-fundamentals-from-nse-filings.md) | 2026-10-18 | accepted | India fundamentals come from NSE's own results filings |
| [0022](0022-llm-via-hosted-api-no-local-gpu.md) | 2026-10-18 | accepted (owner decision) | LLM inference via a hosted API key — no local GPU, no agent framework |
| [0023](0023-forgiving-symbol-lookup.md) | 2026-10-18 | accepted | Forgiving symbol lookup: fuzzy first, AI only as a validated fallback, never writes on a guess |
| [0024](0024-headline-embeddings-via-gateway.md) | 2026-10-19 | accepted | Headline embeddings via the shared gateway — exact match, one model, never a scoring input |
| [0025](0025-historical-index-membership-from-wikipedia.md) | 2026-10-26 | accepted | Historical S&P 500 membership from Wikipedia's changes table; NSE deferred |
| [0026](0026-deterministic-valuation-and-sector-relevance.md) | 2026-10-26 | accepted | Deterministic intrinsic valuations + sector metric relevance; never in the composite without EV-0 |
| [0027](0027-marketview-web-app-separate-repo.md) | 2026-10-26 | accepted (deployed) | `marketview`: a read-only FastAPI explorer in its own repo |
| [0028](0028-scorecard-earnings-regime-accuracy.md) | 2026-10-27 | accepted (deployed) | Accountability layer: prediction scorecard, earnings calendar, regime display, DQ-5 accuracy job |
| [0029](0029-universe-expansion-sp1500-nifty-total-market.md) | 2026-10-27 | accepted (deployed) | Universe expansion: S&P 1500 + Nifty Total Market (2,251 symbols) |
| [0030](0030-damodaran-fcff-and-graham-growth-methods.md) | 2026-10-27 | accepted (deployed) | Two more famous intrinsic methods: Damodaran FCFF and Graham's growth formula |
| [0031](0031-strategy-lab-and-research-watcher.md) | 2026-10-27 | accepted (deployed) | Strategy Lab (curated, evidence-graded) + automated research watcher |
| [0032](0032-data-platform-contract-views.md) | 2026-10-27 | accepted (deployed) | Data-platform contract: views as the interface; no separate DB repo |
| [0033](0033-classification-soundness-and-continuous-calibration.md) | 2026-11-08 | accepted | Classification logical soundness, continuous validation loop, and deterministic-first command routing *(duplicate `0033`)* |
| [0033](0033-control-plane-stability-and-alerting.md) | 2026-12-23 | accepted | N100 Control Plane Stability & Alerting Improvements *(duplicate `0033`)* |
| [0034](0034-rust-pure-db-pi-jobs.md) | 2026-12-26 | accepted (deployed) | Rust rewrites for heavy pure-DB Raspberry Pi CronJobs |
| [0035](0035-telegram-alerts-separate-bot.md) | 2026-12-29 | accepted (proposed) | Telegram alerts on a separate bot/Secret (Grafana + nodewatch + etc.) |
| [0036](0036-ghcr-cicd-with-lan-registry-escape-hatch.md) | 2026-12-31 | accepted (opt-in) | Optional GHCR CI/CD (Option 1) with LAN Registry Escape Hatch (Option 2) |
