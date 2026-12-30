# Pending Tasks — the single tracker

> **Purpose:** one authoritative list of everything not yet done. Detail lives in
> the linked docs — this file is the index + status. Maintained per AGENTS.md docs
> discipline: mark items ✅ with a date (and where the completion is recorded) when
> done; prune completed history into dated `docs/CHANGES-YYYY-MM.md` files at
> housekeeping time.
> **Last pruned: 2026-12-29** — Oct–Dec 2026 completed rollouts, resolved incidents,
> and closed review passes archived verbatim in [CHANGES-2026-12.md](CHANGES-2026-12.md)
> (earlier narrative: [CHANGES-2026-11.md](CHANGES-2026-11.md); full incident/bug log:
> [issues-and-fixes-log.md](issues-and-fixes-log.md)).
> **Live baseline (2026-12-29):** 5 k3s nodes Ready (`minipc`/N100 CP + `pi1`/`pi2`/`pi3`/`tx2` workers; Orins standalone voice); **47 CronJobs** (0 suspended); `marketdata-data:v24` (18 jobs, non-root uid 1000, incl. `nifty-membership-india`), `marketdata-rust:v3` (5 heavy pure-DB Pi jobs, ADR 0034), `marketdata-light:v5` (11 jobs), `marketdata-openbb:v3` (9 jobs + `openbb-api` on `minipc`), `telegram-digest:v59`, `marketview:v19`, `marketdata-ml:v3`, Grafana v12 (17 dashboards) + Loki 3.1.0 + Fluent Bit 5/5 + Prometheus/Alertmanager + `pg_stat_statements`.

Legend: 🔶 pending · ⛔ blocked (by what) · 🔄 recurring · 🤔 needs a decision ·
🧊 icebox (deliberately not doing — kept visible so it stays deliberate)

---

## 1. Immediate / Priority Operational Items

### Control Plane Stability & Alerting (ADR 0033, 2026-12-23 outage)
- [ ] **P0 — Move Coolify off `minipc` (N100) → `pve2`:** Eliminates shared bare-metal Docker/iptables contention with the k3s control plane (root cause of the 2026-12-23 18 h outage). Verify `pve2` Coolify runs apps and `minipc` runs only k3s + systemd (`k3s-watchdog.sh` `*/2` already live).
- [ ] 🔶 **P2 — Set up `vostro1` as remote secondary watcher (AR-12):** `ops-tools/nodewatch.sh --remote` + `ops-tools/install-remote-nodewatch.sh` are ready and tested (38/38); deploy on `vostro1` over Tailscale so home power/uplink loss triggers `HOME SITE DOWN`.

### Incident 2026-12-24 & Node Health Follow-ups
- [ ] 🤔 **F7 — `velero/minio` decision (owner):** Decide remove vs cap/pin `velero/minio` (unbounded ad-hoc install on `pi2`; only remaining open item from [incident-2026-12-24-fetch-data-memory-cascade.md](incident-2026-12-24-fetch-data-memory-cascade.md) §8).
- [ ] 🔶 **TX2 eMMC watch (87% > 85% alert threshold):** Prune stale TX2 Docker/build cruft per ops manual §7 step 7 and re-verify TX2 fixed config (ops manual §2).
- [ ] 🤔 **Worker heat (`pi1`/`pi2`/`pi3`, owner hardware):** Soft-temp flag (`0x80000`/`0x80008`, peaks 66–73 °C) recurs under sustained load (`pi2` case already removed). Fit heatsinks/airflow; verify via `ops-tools/power-review.sh`.
- [ ] 🤔 **PSU brownout watch (`pi1`/`pi3`):** Owner declined PSU replacement 2026-12-22; keep Pi loads low and monitor undervolt flags in `power-review.sh`.

### Security, Backups & Hygiene
- [ ] 🔶 **OS-8 — Backup credential separation (`backup_ro`):** `31-backup-role.sql` is applied and `manifests/backup/cronjob.yaml` is parameterized via `PGUSER` (still defaults to `postgres`). Remaining (owner): set `backup_ro` password in Secret `pg-backup-ro` and flip `pg-backup` `PGUSER` ([backup-restore-runbook.md](backup-restore-runbook.md) §3).
- [ ] 🔶 **AR-11 — Off-site encrypted backup (`restic` to `vostro1`):** Keep separate from `/data/coolify` on `vostro1` (8 GB RAM, watch disk space; see [coolify-vostro1.md](coolify-vostro1.md)).
- [ ] 🤔 **OS-9 — PITR (`pgBackRest` + WAL archiving) decision:** Evaluate after AR-11 off-site copy is running (protects write-once tables like `prediction_snapshots`, `raw_headlines`, `bot_users` vs I/O load on EOL TX2).
- [ ] 🔶 **`voice-api-token` Secret (owner):** Create Secret `voice-api-token` and pass `VOICE_API_TOKEN` to standalone `orin1` STT / `orin2` TTS services (both `stt_server.py` and `stt_server_whispercpp.py` support bearer auth).
- [ ] 🔶 **Verify CGNAT claim + `pi0` tailnet DNS:** Measurements on 2026-10-10 & 2026-10-20 showed LAN egress == router WAN IP (likely NOT CGNAT; UDP 51820 forward verified absent). One router WAN-page check closes it and unblocks switching Pi-hole `dns.listeningMode` for tailnet ad-block DNS (ops manual §12.6/§12.9).
- [ ] 🔶 **Owner phone checks:** Spot-check Telegram bot commands on phone (incl. `/valuation`, `/openbb`, `/kronos`, voice note round-trip against standalone `orin1:8000`).

---

## 2. Per-Natural-Rebuild Riders (zero marginal cost — never rebuild solely for these)

- Roll out `USER 1000` + `securityContext` (`runAsNonRoot: true`, drop `ALL`) to `local/marketdata-light` and `local/marketdata-ml` on their next natural rebuild (`marketdata-data:v24`, `marketdata-rust:v3`, `marketdata-openbb:v3`, `telegram-digest:v59`, `grafana`, `loki`, `llm-prometheus` already hardened).
- `telegram-digest`: clean duplicate `"fx"` key fix (already in repo `nicknames.py`) and `stocks.py series()` onto facts path ride the next natural Telegram rebuild.
- `marketdata-light`: `news-fetcher` `timegm` fix (already in repo) rides next rebuild.
- Clean remaining `F401` unused imports in scripts as their images naturally rebuild.

---

## 3. Infrastructure & Hardware Projects

| Project | Status | Gate / Next Step |
|---|---|---|
| **TX2 DB long-term home (AR-10)** | 🤔 On hold | TX2 keeps TimescaleDB + `llm-gateway` + NLP + `arm64` builds for now; plan future migration off EOL JetPack 4.6 / kernel 4.9 |
| **4th Pi worker (`pi4`, spare Pi 3 + 870 EVO)** | 🔶 Pending | Flash 64-bit Pi OS, enable cgroup memory flags, join to `k3s-cp`, cordon until `data`/`light`/`rust` imported, add to `nodewatch`/`.hosts.env` |
| **Bench k3s restore drill on spare SSD** | 🔶 Pending | Container restore rehearsed 2026-11-26 & 2026-12-25 (2.3 s to `/readyz`); optional physical SSD bench rehearsal (~1 h) |

---

## 4. Data, Signals & ML Backlog

- [ ] 🟡 **Dead Yahoo symbol watch (`NWE` + legacy list):** `NWE` stopped returning bars 2026-11-17 ("possibly delisted"); tracked alongside `QRVO`, `BLFS`, `LEG`, `HLX`, `CWEN-A`, `ACA` (ops manual §4).
- [ ] 🤔 **Second price source for `accuracy-check`:** Stooq/FRED checks live; optional free API key (Finnhub/Tiingo) for broader equity cross-check is owner's choice.
- [ ] 🔶 **EV-1 India PIT signal re-evaluation & circular parser depth:** Weekly `nifty-membership-india` CronJob is live on `marketdata-data:v24`; inspect historical circular PDF text extraction (`closed` interval count in `index_membership`) and re-validate `residual_mom` / `composite_v2` via `ev0.py run-pit` (current composite stays unchanged per ADR 0018).
- [ ] 🔶 **P3 / ML gated backlog:**
  - **ML-4** regime model — descriptive only until EV-0 shows out-of-sample lift.
  - **ML-6** GBM ranker (`app.model_scores` table exists in schema 23) — hard-gated on EV-0 + EV-1 + composite v2 passing §5.
  - **ML-8** GPU ML on TX2 — gated on DB migration (AR-10).
  - **G-11** India delivery/bulk/OI · **G-16** filing-text analytics · **G-19** 13F holdings.

---

## 5. v2+ Target Architecture (deliberately later)

- [ ] Sector-relative 6-component scoring + classifications (target architecture §5–§6).
- [ ] Style tags + investor lenses (Phase 3.5; DCF lens Phase 5).
- [ ] Market-regime layer (Phase 3.6 — FRED T10Y2Y, HY OAS, Buffett indicator).
- [ ] RTX 3090 AI layer (WoL) — LLM summaries, embeddings at scale, RAG.
- [ ] GraphRAG — after entity extraction accumulates multi-quarter history.
- [ ] 🤔 Optional depth decisions: FMP free tier for US fundamentals history; Timescale columnstore compression on `stock_prices`.

---

## 6. Recurring (never "done" — calendar items)

- [ ] 🔄 **Daily:** `/health` checklist (ops manual §7). Automatic: 47 CronJobs.
- [ ] 🔄 **Monthly (1st):** `fdi-watch` logs DPIIT links → 5-min manual INSERT.
- [ ] 🔄 **Quarterly:** Timed restore drill (`restore-drill-job.yaml`), and after any schema/backup change (ops manual §9).
- [ ] 🔄 **Yearly (January, next 2028-01):** Audit hypertable chunk counts (`SELECT hypertable_name, count(*) FROM timescaledb_information.chunks GROUP BY 1`) and merge any small 7-day hypertable > ~150 chunks (ADR 0016; 2026 chunks merged 2026-12-25).
- [ ] 🔄 **After ANY TX2 `apt` work:** Re-verify `/sbin/iptables-restore` wrappers (ops manual §2/§8).
- [ ] 🔄 **TX2 eMMC >85%:** Prune TX2 Docker cruft (ops manual §7 step 7).

---

## 7. Icebox 🧊 (deliberately declined — revisit triggers noted)

- JetPack 5 reflash on TX2 (lifts CUDA/cgroup ceilings; requires recovery-mode flash + full revalidation).
- Longhorn/OpenEBS · Argo/Tekton · Citus · Dagster · dbt Core · Soda Core / Great Expectations · OpenTelemetry Collector (overweight for 1 GB Pi workers — ADR 0008).
- Streaming ingestion · public-website/VPS front (Tailscale-only by design).

---

*When something here completes, record the ✅ here first, then update the
owning doc (schedule tables, gap lists, rollout statuses) in the same session —
this tracker and the docs must never disagree.*
