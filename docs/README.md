# Documentation Index — marketdata

> **What this repo is:** a home-lab market-data platform on a 5-node k3s cluster
> (Pi workers + Jetson TX2) ingesting ~1,000 instruments daily — indices, FX,
> commodities, yields, rates, news, FinBERT sentiment, FII/DII flows, technicals,
> and a 2,251-stock fundamental screener (S&P 1500 + Nifty Total Market, ADR 0029) — into TimescaleDB,
> with Grafana dashboards, Tailscale-only access, and no container registry.
> **Status 2026-12-29:** 5 k3s nodes Ready (`minipc`/N100 control plane + `pi1`/`pi2`/`pi3`/`tx2` workers, Pi kubelet memory protection active on `pi1`/`pi2`/`pi3`); Orins run voice-services standalone (no k3s). **47 CronJobs** in `manifests/` and live cluster, none suspended (18 on `data:v24`, 11 on `light:v5`, 9 OpenBB on `minipc` via `openbb:v3`, 5 Rust pure-DB Pi jobs on `local/marketdata-rust:v3` per ADR 0034, 2 on `telegram-digest:v59`, 1 on `marketdata-ml:v3`, 1 `pg-backup` on `timescale/timescaledb:2.30.1-pg16`). **Always-on workloads:** `timescaledb-0` (schema keys through `34`, `pg_stat_statements` enabled, `job_runs.peak_rss_mb` + `node_name`) + `llm-gateway` + `llm-prometheus` (`/mnt/tx2-ssd/prometheus-data`) on `tx2`; `grafana` (`grafana/grafana:12.2.0`, 17 provisioned dashboards across TimescaleDB/Prometheus/Loki datasources) + `openbb-api` (`:6900`, `openbb:v3`) + `kube-state-metrics` (`llm` ns) + `loki` (`grafana/loki:3.1.0`, `llm` ns) on `minipc`; `telegram-bot` (`v59`) + `marketview` (`v19`, tailnet-exposed on `pi1`) on `pi1`; `alertmanager` on `pi3`; `fluent-bit` DaemonSet on all 5 k3s nodes. **Live images:** `local/marketdata-data:v24`, `local/marketdata-light:v5`, `local/marketdata-rust:v3`, `local/marketdata-ml:v3` (TX2), `local/marketdata-openbb:v3` (`minipc`, amd64), `local/telegram-digest:v59` (`pi1`, live TimescaleDB `/kronos [symbol]` + `openbb-api`-backed `/openbb`), `local/marketview:v19` (`pi1`, incl. `/ideas` + Kronos overlay), `grafana/grafana:12.2.0` (`minipc`, 17 provisioned dashboards), `grafana/loki:3.1.0` (`minipc`), `prom/prometheus:v2.53.0` (`tx2`). **2026-12-24 incident closed (except owner F7 `velero/minio`):** `fetch-data` deleted, F1–F6 & F8–F13 live, backups and news recovered — see `incident-2026-12-24-fetch-data-memory-cascade.md` and `pending-tasks.md`.

## Reading order (new session? start here)

1. `AGENTS.md` (repo root) — ground rules, invariants, DB access pattern, agent roster
2. `market-data-architecture.md` — what the system *is*
3. `market-data-pipeline-operations-manual.md` — how to *operate* it
4. Everything else, as needed

## The docs

| Doc | Purpose | Read when | Update when |
|---|---|---|---|
| **`CHANGES-2026-12.md`** | Archived Oct–Dec 2026 completed tasks & rollout history (pruned from `pending-tasks.md` on 2026-12-29) | Reviewing completed Oct–Dec 2026 rollouts, fixes, and closed review passes | Historical snapshot (append on future tracker prunes) |
| **`CHANGES-2026-11.md`** | Comprehensive change log for 2026-10 through 2026-11-27 compiled from git history, `pending-tasks.md`, and source inspection | Reviewing historical changes across that window (control-plane move, voice rollout, screener/bot evolution) | Historical snapshot (do not rewrite past entries; new changes go in git log and owning docs) |
| **`coolify-vostro1.md`** | Headless Coolify v4.7.13 install & post-install notes on remote `vostro1` | Operating or backing up experiments/home apps on `vostro1` (non-k3s) | When `vostro1` services or backup layout change |
| **`issues-and-fixes-log.md`** | Consolidated chronological & categorical log of every recorded outage, incident, bug, data-quality defect, failed signal experiment, security/tooling flaw, root cause, fix, and active open risk across all repo docs & ADRs | Post-mortem reference; before debugging a recurring issue or designing a new job/migration/feed | After closing a major incident or systemic bug (update alongside `ops-manual.md` §8 and `pending-tasks.md`) |
| **`pending-tasks.md`** | **The single tracker of everything not yet done** — immediate, security, features, v2, recurring, icebox; each item links to its owning doc | Start of any session / before planning work; after completing anything | Mark ✅ + date on completion; owning doc updated in the same session |
| **`database-contract.md`** | The data platform's published interface (ADR 0032): `v_*` contract views, schema-change process + `schema_migrations` (through key `34`), role matrix, invariants consumers may rely on | Building anything that reads the DB (any repo); before any schema change | New view/role; a consumer migrates; AR-8 lands |
| **`market-data-architecture.md`** | Canonical system reference: nodes, tech stack, feed catalog, DB schema + live volumes, all workloads, security, limitations register, file/repo structure | You need to understand what exists and why | Any cluster/schema/workload change; capacity facts; limitations |
| **`node-roles.md`** | Per-node jobs and responsibilities for pi0–pi3 + tx2: what each runs (pinned workloads, host cron jobs), CronJob placement, blast radius, current scheduling state | You need to know what a node is for, or what breaks if it dies | A pin, cordon, host job, image placement or hardware change |
| **`market-data-pipeline-operations-manual.md`** | The runbook: image build/redistribute cycle (§6), daily health checklist (§7), failure recovery copy-paste commands (§8), backup/restore + drill (§9), DB query reference (§5) | Something breaks, or before/after any mutation | New failure modes, new jobs, new runbook lessons; feed quirks (§4) |
| **`deployment-guide.md`** | Start-to-finish deploy path: change-type decision table, pre-flight gates, condensed §6 image cycle (incl. the in-image hash check), apply/canary rules, rollback, record-and-push | Deploying anything; onboarding a session that will mutate the cluster | The deploy flow itself changes; a new deploy-time failure mode (deep detail still goes to ops manual §6/§8) |
| **`backup-restore-runbook.md`** | One-stop backup/restore map: what is backed up (TimescaleDB dumps, k3s control plane), where each copy lives (workstation, pi3), retention, verification commands, per-node failure → restore path | Before relying on a backup; when a node or the DB dies | A backup path, schedule or retention changes; after a restore drill (ops manual §9 keeps the deep procedure) |
| **`saas-lab-guide.md`** | Session-oriented guide to running the pipeline *like a service* (single owner, not multi-tenant): bring-up, daily operation, deploys, recovery — a guided path through AGENTS.md + the ops manual | Onboarding; operating the lab end-to-end without reading every doc | When the daily routine or deploy flow changes (moved from the repo root 2026-11-15) |
| **`market-data-pipeline-plan.md`** | The original design/build log — Phase 0→8 with per-phase build notes, decisions, and the incident history of building it (pi2 wedges, TX2 bring-up) | You want the "why did we do it this way" history | Phase-completion ticks; major scope changes |
| **`project-candidates.md`** | Working menu of everything that can be its own project/session — agent-ready, gated, time-gated, and architecture items; each with size, gate, and OK-marker | Picking the next project or session; sizing work before starting | A project completes, a gate clears, or a new candidate is found |
| **`repo-structure-criteria.md`** | Four-criteria decision framework (C1–C4) for what stays in the `marketdata` monorepo vs what gets its own repo (`llm-gateway`, `marketview` already separate) | Before proposing a repo split; onboarding the repo-layout decision | Any component moves between repos or a criterion changes |
| **`system-architecture-visual.md`** | Visual companion to `market-data-architecture.md`: Mermaid diagrams for system context, deployment, temporal job chain, data flow, DB entity relationships, image rebuild cycle, failure detection, and project dependency map | You need to see how components talk to each other at a glance | Any cluster/schema/workload change; new inter-project dependency |
| **`market-data-pipeline-architecture-roadmap.md`** | Hardening roadmap with live status: what's DONE (constraints, heartbeat, restore drill), what's next (alerts, feed gaps), what is deliberately NOT changing | Planning the next hardening step | Whenever a roadmap item completes or a new "do not change" decision lands |
| **`market-data-finds-and-projects.md`** | **32 hard-won finds** with fixes (infra gotchas, feed quirks, screener-rollout lessons, alerting-provisioning scars, ML capacity facts) + the tiered project catalog with recommended order | Before debugging anything (someone already hit it) or picking the next project | Every new gotcha; project completions |
| **`stock-screener-implementation-plan.md`** | The v1 BUILD ORDER for the Nifty 500 + S&P 500 screener — as-built schema, sources (EDGAR + mixed), CronJobs, balanced scoring formulas, validation bars, rollout phases with live status | Extending/fixing the screener layer | Any screener code/schema change; phase completions |
| **`ui-implementation-plan.md`** | The visualization plan (2026-10-26): Phase 1 Grafana dashboards (live: 17 provisioned dashboards across TimescaleDB/Prometheus/Loki); Phase 2 read-only FastAPI "Analysis Explorer" (live: `marketview:v19` on `pi1`, tailnet-exposed, ADR 0027); Phase 3 extras | Building or changing any UI/dashboard | When a phase lands or the stack decision changes |
| **`nifty500_sp500_fundamental_analysis_implementation_plan.md`** | The TARGET ARCHITECTURE (v2+) above v1: security master, sector-relative 6-component scoring, classifications, style tags + investor lenses (§13), market-regime layer (§14), AI placement, binding ops constraints (§15) | Planning v2+ analysis features | When v1 scope shifts or a v2 item gets built |
| **`market-data-telegram-bot.md`** | The Telegram channel as built — digest CronJob, Grafana alert contact point, **and the two-way listener (deployed 2026-10-09)** — plus operating procedures (test-firing, threshold tuning, token rotation) and the remaining update catalog incl. Strata-chat blockers | Anything touching the bot or notification channel; planning further two-way work | Any bot/alerting change; new alert rules; two-way decisions |
| **`data-foundations-schema-draft-2026-10-10.md`** | DRAFT (nothing applied): verified fundamentals/price data defects (DQ-2, DQ-3, G-1) and the additive schema + writer plan that fixes them (`financial_facts`, `corporate_actions`, membership snapshots, factor returns) | Before touching `stock_fundamentals.py`, `stock_prices.py` or the schema ConfigMap | The draft is applied, amended or rejected (record which) |
| **`data-gaps.md`** | The single inventory of every known data gap (DG-01…DG-20): what is missing, why, the research/backtest consequence, status (open/blocked/accepted), priority ranking for closing | Before planning any backtest or research feature (the gap list bounds what is testable); when a DG-xx id is cited elsewhere | A gap opens, closes, or its status/owner-decision changes (dated, per the header's legend) |
| **`evidence-based-signals-roadmap.md`** | Which screener/bot signals have research backing, which do not, the replacement for each weak one, and the build order (EV-0…EV-18) with a written acceptance test | Before adding or re-weighting any factor, screen or score | A signal is tested (record pass/fail in §5), added, or dropped |
| **`ml-roadmap-2026-10-10.md`** | The ML/LLM plan beyond ranking signals: ML-0…ML-8, **each labelled by research backing 🟢🟡🔵⚪** (experiment infra, anomaly detection, news embeddings, vol forecasts, regime, peer clusters, hard-gated GBM ranker, **LLM via hosted API**), guardrails, phasing, data/deploy pattern, risks, ADR candidates | Planning any model or LLM work; before touching the digest/bot narrative | When an ML item is built, rejected, or gated differently (update the tracker in the same session) |
| **`prediction-validation-and-training-2026-10-10.md`** | Pipeline so every daily prediction is logged write-once, resolved against outcomes on adjusted prices, scored against baselines and monitored; plus the offline train → gate → shadow → promote path for components that learn. Inventory of what is predicted today, schema, daily jobs, per-kind validation rules, acceptance tests (PV-0…PV-3, TP-0…TP-2) | Adding or changing any score, forecast or model; judging whether a prediction works | When a prediction kind is added/retired or a threshold decision (ADR) lands |
| **`engineering-plan-2026-10-18.md`** | Order and reasoning for the 2026-10-18 engineering pass (AR-4, DQ-1/DQ-2 data foundations, chunk merge, EV-0, AR-8, news constraints, AR-6/7 decision) and what is deliberately deferred | Before starting large work; to see why something was not done | When the order changes or an item is decided |
| **`architecture-review-2026-10-10.md`** | Architect's review of the repo/system structure: strengths to keep, 12 findings (AR-1…AR-12) with evidence, target repo layout, phased plan, ADR candidates, how to re-measure | Planning structural/refactor work; before adding jobs or touching manifests | When an AR item is applied or rejected (update the tracker in the same session) |
| **`findings-2026-11-07.md`** | Consolidated findings log of the 2026-11-07 whole-platform review (data, signal/model, user-facing, ops) with stable IDs, consequences and status | Planning; before re-raising a known issue | When a finding's status changes (items graduate to `pending-tasks.md` when scheduled) |
| **`finrobot-integration-plan.md`** | Selective port of FinRobot V2 valuation/audit patterns (cross-method outlier reconciliation, `factcheck.py` audit operators, LBO/Monte Carlo/peer/RI operators, provider health table, opt-in debate) — framework/UI skipped | Checking valuation reconciliation or `factcheck.py` audit extensions | When ported operators change |
| **`incident-2026-12-24-fetch-data-memory-cascade.md`** | Incident record (closed 2026-12-25 except owner F7 `velero/minio`): `fetch-data` (OpenBB SDK, ~1 GB peak) froze pi1/pi2/pi3 nightly from 12-19; deleted live, kubelet memory protection (F6) active on all 3 Pis, backups + news recovered, F1–F6 & F8–F13 deployed | Before adding a heavy CronJob to the Pis; when nodes go NotReady around 22:00 | When F7 (`velero/minio`) is decided |
| **`market-pipeline-github-improvement-roadmap.md`** | **Proposal, not a decision (reviewed 2026-11-15: verdict banner at the top; two items taken into the tracker):** evaluation of open-source tools that could be adopted (Soda Core, postgres-exporter, pgBackRest, dbt Core, …) with integration sketches and acceptance criteria | Before adding a data-quality/observability/backup tool | When a tool is adopted (write an ADR + tracker item) or rejected |

## Root & Subdirectory Docs

| Doc | Purpose |
|---|---|
| [`../README.md`](../README.md) | Repo landing page: architecture overview, data coverage, node table, quick start, bot commands |
| [`../AGENTS.md`](../AGENTS.md) | Binding agent ground rules, data/cluster invariants, DB access pattern, LLM/analysis rules, docs discipline |
| [`../CLAUDE.md`](../CLAUDE.md) | Claude Code companion guide: test commands, cross-file architecture, schema/Telegram/testing rules |
| [`../OPEN_SOURCE_COMPARISON.md`](../OPEN_SOURCE_COMPARISON.md) | Open-source tool evaluation & adoption plan (OpenBB, vectorbt, pandas-ta, Kronos, skipped tools) |
| [`../hardware/CONTROL-PLANE-MIGRATION.md`](../hardware/CONTROL-PLANE-MIGRATION.md) | Control-plane migration runbook & as-built DR reference (`pi2` → N100 bare-metal `minipc`) |
| [`../rust/README.md`](../rust/README.md) | Unified Rust pure-DB Pi jobs crate (`rust/marketdata-rust/`, `local/marketdata-rust:v3`, 5 daily jobs, ADR 0034) |

## Architecture Decision Records (`docs/adr/`)

Full standalone index: [`adr/README.md`](adr/README.md) (**35 ADRs**, `0001`–`0034`, with two `0033` entries kept under their original filenames to preserve cross-references).

| ADR | Date | Status | Title |
|---|---|---|---|
| [`0001`](adr/0001-max-locks-256.md) | 2026-10-04 | accepted | Raise Postgres `max_locks_per_transaction` to 256 |
| [`0002`](adr/0002-pdt-schedules-stay.md) | 2026-10-04 | accepted | Keep all CronJob schedules as-is despite the PDT discovery |
| [`0003`](adr/0003-per-symbol-backfills.md) | 2026-10-04 | accepted | Max-history backfills fetch per-symbol, not in chunks |
| [`0004`](adr/0004-no-registry.md) | 2026-09-30 *(rec. 2026-10-04)* | accepted | No container registry — TX2-native builds distributed as tarballs |
| [`0005`](adr/0005-delete-insert-idempotency.md) | 2026-09-30 *(rec. 2026-10-04)* | accepted | Row-level DELETE+INSERT as the universal idempotent writer pattern |
| [`0006`](adr/0006-index-prices-pure-daily.md) | 2026-10-03 *(rec. 2026-10-04)* | accepted | `index_prices` stays pure-daily; intraday lives in `intraday_prices` |
| [`0007`](adr/0007-sentiment-cpu-not-gpu.md) | 2026-09-30 *(rec. 2026-10-04)* | accepted | Sentiment scoring runs on CPU (FinBERT), not the TX2 GPU |
| [`0008`](adr/0008-no-heavy-orchestration.md) | 2026-10-04 | accepted | No Longhorn, Loki, Argo/Tekton, or Citus on this cluster *(Loki 3.1.0 later added on `minipc` amd64)* |
| [`0009`](adr/0009-telegram-digest-and-alert-channel.md) | 2026-10-09 | accepted (deployed) | Telegram bot: one channel for the daily digest and pipeline alerts |
| [`0010`](adr/0010-headline-extraction-gazetteer-first.md) | 2026-10-09 | accepted (deployed) | Headline extraction v1: gazetteer-first, deterministic — no model on the TX2 |
| [`0011`](adr/0011-node-local-stats-logging.md) | 2026-10-10 | accepted (deployed) | Node-local stats logging: root-cron CSV on every host |
| [`0012`](adr/0012-telegram-multi-user.md) | 2026-10-12 | accepted (deployed) | Telegram bot becomes multi-user: owner + `bot_users`, everyone has their own setup |
| [`0013`](adr/0013-stock-prices-trade-date-timestamps.md) | 2026-10-13 | accepted | `stock_prices.ts` is midnight UTC on the trade date |
| [`0014`](adr/0014-own-total-return-adj-close.md) | 2026-10-18 | accepted | `adj_close` is our own total-return series, not Yahoo's Adj Close |
| [`0015`](adr/0015-point-in-time-fundamentals.md) | 2026-10-18 | accepted | Point-in-time fundamentals in `financial_facts`; the screener reads them with a staleness guard |
| [`0016`](adr/0016-hypertable-chunk-sizing.md) | 2026-10-18 | accepted | One-year chunks for long-history hypertables; old weekly chunks merged; hot queries bounded in time |
| [`0017`](adr/0017-least-privilege-db-roles.md) | 2026-10-18 | accepted | Readers get least-privilege DB roles; pipeline jobs stay on `postgres` for now |
| [`0018`](adr/0018-signals-gated-by-ev0.md) | 2026-10-18 | accepted | No scoring change without passing EV-0; the composite stays as is after the first run |
| [`0019`](adr/0019-no-ups.md) | 2026-10-18 | accepted (owner decision) | No UPS — a mains loss is an accepted, self-recovering outage |
| [`0020`](adr/0020-repo-layout-stays.md) | 2026-10-18 | accepted | Repo layout stays; CronJob safeguards are enforced by a test, not a kustomize base |
| [`0021`](adr/0021-india-fundamentals-from-nse-filings.md) | 2026-10-18 | accepted | India fundamentals come from NSE's own results filings |
| [`0022`](adr/0022-llm-via-hosted-api-no-local-gpu.md) | 2026-10-18 | accepted (owner decision) | LLM inference via a hosted API key — no local GPU, no agent framework |
| [`0023`](adr/0023-forgiving-symbol-lookup.md) | 2026-10-18 | accepted | Forgiving symbol lookup: fuzzy first, AI only as a validated fallback, never writes on a guess |
| [`0024`](adr/0024-headline-embeddings-via-gateway.md) | 2026-10-19 | accepted | Headline embeddings via the shared gateway — exact match, one model, never a scoring input |
| [`0025`](adr/0025-historical-index-membership-from-wikipedia.md) | 2026-10-26 | accepted | Historical S&P 500 membership from Wikipedia's changes table; NSE deferred |
| [`0026`](adr/0026-deterministic-valuation-and-sector-relevance.md) | 2026-10-26 | accepted | Deterministic intrinsic valuations + sector metric relevance; never in the composite without EV-0 |
| [`0027`](adr/0027-marketview-web-app-separate-repo.md) | 2026-10-26 | accepted (deployed) | `marketview`: a read-only FastAPI explorer in its own repo |
| [`0028`](adr/0028-scorecard-earnings-regime-accuracy.md) | 2026-10-27 | accepted (deployed) | Accountability layer: prediction scorecard, earnings calendar, regime display, DQ-5 accuracy job |
| [`0029`](adr/0029-universe-expansion-sp1500-nifty-total-market.md) | 2026-10-27 | accepted (deployed) | Universe expansion: S&P 1500 + Nifty Total Market (2,251 symbols) |
| [`0030`](adr/0030-damodaran-fcff-and-graham-growth-methods.md) | 2026-10-27 | accepted (deployed) | Two more famous intrinsic methods: Damodaran FCFF and Graham's growth formula |
| [`0031`](adr/0031-strategy-lab-and-research-watcher.md) | 2026-10-27 | accepted (deployed) | Strategy Lab (curated, evidence-graded) + automated research watcher |
| [`0032`](adr/0032-data-platform-contract-views.md) | 2026-10-27 | accepted (deployed) | Data-platform contract: views as the interface; no separate DB repo |
| [`0033`](adr/0033-classification-soundness-and-continuous-calibration.md) | 2026-11-08 | accepted | Classification logical soundness, continuous validation loop, and deterministic-first command routing *(duplicate `0033`)* |
| [`0033`](adr/0033-control-plane-stability-and-alerting.md) | 2026-12-23 | accepted | N100 Control Plane Stability & Alerting Improvements *(duplicate `0033`)* |
| [`0034`](adr/0034-rust-pure-db-pi-jobs.md) | 2026-12-26 | accepted (deployed) | Rust rewrites for heavy pure-DB Raspberry Pi CronJobs |

## Agent Workspace (`.opencode/`)

39 tracked markdown definitions for agent roles, slash commands, and reusable checklists (`.agents/skills.json` bridges `.opencode/skills/` into `agy`):

- **Agents (6):** [`data-analyst.md`](../.opencode/agents/data-analyst.md), [`incident.md`](../.opencode/agents/incident.md), [`ops.md`](../.opencode/agents/ops.md), [`pipeline-dev.md`](../.opencode/agents/pipeline-dev.md), [`reviewer.md`](../.opencode/agents/reviewer.md), [`security-auditor.md`](../.opencode/agents/security-auditor.md)
- **Slash Commands (6):** [`db.md`](../.opencode/commands/db.md), [`eda.md`](../.opencode/commands/eda.md), [`health.md`](../.opencode/commands/health.md), [`rebuild.md`](../.opencode/commands/rebuild.md), [`review.md`](../.opencode/commands/review.md), [`test-fix.md`](../.opencode/commands/test-fix.md)
- **Skills (27):** [`adr`](../.opencode/skills/adr/SKILL.md), [`api-design`](../.opencode/skills/api-design/SKILL.md), [`backfill-resume`](../.opencode/skills/backfill-resume/SKILL.md), [`canary-validate`](../.opencode/skills/canary-validate/SKILL.md), [`cluster-mutation`](../.opencode/skills/cluster-mutation/SKILL.md), [`commit-and-changelog`](../.opencode/skills/commit-and-changelog/SKILL.md), [`data-backfill-strategy`](../.opencode/skills/data-backfill-strategy/SKILL.md), [`data-quality`](../.opencode/skills/data-quality/SKILL.md), [`data-viz`](../.opencode/skills/data-viz/SKILL.md), [`debugging`](../.opencode/skills/debugging/SKILL.md), [`eda`](../.opencode/skills/eda/SKILL.md), [`ev0-signal-research`](../.opencode/skills/ev0-signal-research/SKILL.md), [`experiment-report`](../.opencode/skills/experiment-report/SKILL.md), [`image-build-and-ship`](../.opencode/skills/image-build-and-ship/SKILL.md), [`image-recovery`](../.opencode/skills/image-recovery/SKILL.md), [`migration`](../.opencode/skills/migration/SKILL.md), [`ml-experiment`](../.opencode/skills/ml-experiment/SKILL.md), [`node-power-health`](../.opencode/skills/node-power-health/SKILL.md), [`notebook-to-script`](../.opencode/skills/notebook-to-script/SKILL.md), [`perf-profiling`](../.opencode/skills/perf-profiling/SKILL.md), [`pr-review`](../.opencode/skills/pr-review/SKILL.md), [`refactor-safely`](../.opencode/skills/refactor-safely/SKILL.md), [`report-writer`](../.opencode/skills/report-writer/SKILL.md), [`rust-pi-job`](../.opencode/skills/rust-pi-job/SKILL.md), [`sql-conventions`](../.opencode/skills/sql-conventions/SKILL.md), [`test-writing`](../.opencode/skills/test-writing/SKILL.md), [`web-scraping`](../.opencode/skills/web-scraping/SKILL.md)

## Roles in one line each

- **Architecture** = the map · **Ops manual** = the driving school · **Plan** = the
  travel diary · **Roadmap** = the maintenance schedule · **Finds** = the scars ·
  **Screener plan** = the current construction project · **Target architecture** =
  the city plan it grows into.

## House documentation rules

- Docs are the record of truth (in git since 2026-10-10, remote on GitHub) — update on
  every verified change; keep "Last verified" dates true.
- Feed quirks/symbol deaths → ops manual §4 **and** the fetcher script header.
- New failure modes → ops manual §8 (copy-paste fix commands).
- Long-shelf-life decisions → `docs/adr/` via the `adr` skill — 35 written
  (0001–0034, with two 0033 entries; latest: `0034-rust-pure-db-pi-jobs.md`;
  full index in [`adr/README.md`](adr/README.md)).
- Secrets never enter docs — see AGENTS.md §7 for where they live. Neither do IP
  addresses (AGENTS.md §8): use node names/placeholders; real values are in the
  gitignored `.hosts.env`.
