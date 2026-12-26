# marketdata — All Changes (2026-10 through 2026-11-27)

Comprehensive change log for the market-data pipeline repo (`projects/marketdata`), compiled from git history, `docs/pending-tasks.md` (single tracker, last reviewed 2026-11-26), and source inspection. Companion app: `projects/marketview` (read-only explorer on pi1).

Repo conventions: conventional commits, `main` branch + `feat/telegram-v4-market-views` feature branch, images `local/*` with `imagePullPolicy: Never` (no registry, ADR 0004), built on TX2, imported on pi1/pi2/pi3, `.secrets.env` gitignored, pre-commit hook (`core.hooksPath .githooks`) runs gitleaks + secret/address checks.

---

## 1. Infrastructure & Control Plane

### k3s control-plane migration (pi2 → k3s-cp on N100)
- `7c4d909` ops(control-plane): migrated k3s server from pi2 to k3s-cp (N100 mini PC, bare-metal Ubuntu, node name `minipc`, amd64). All 6 agents repointed to k3s-cp (`c1c76b6`, `eeab367`). pi2 is now a plain worker (uncordoned).
- `f520725` docs(control-plane): k3s-cp is bare metal, **not** a VM.
- `1c87d38` docs: k3s server upgraded v1.36.4 → v1.37.2+k3s1 on k3s-cp; pi agents upgraded same evening (runbook §1b: pi2 → pi3 → pi1, one at a time, sha256-checked arm64 binary, old kept as `k3s.v1.36.4`). Grafana, bot, marketview never restarted; canary job ran on pi2. Whole cluster v1.37.2 except TX2 (pinned v1.35.3). Rollback binaries kept; delete after ~2026-12-10.
- Control plane tainted `CriticalAddonsOnly=true:NoExecute` (never runs marketdata pods).
- `docs/backup-restore-runbook.md` rewritten for k3s-cp: real `pre_restore`/`post_restore` procedure, typos fixed, duplicated node table removed (points to `node-roles.md` §1 and ops manual §3).

### Node roles & hardware
- `2410b91` docs(node-roles): Orins are GPU-only (`gpu=orin:NoSchedule`, tainted, verified live 2026-11-19 — not `PreferNoSchedule`: CPU jobs cannot overflow onto them). Voice (STT/TTS) + robotics only. No market-data CronJobs on orin1/orin2. Image obligation is **pi1 + pi2 + pi3**.
- TX2 keeps all workloads (TimescaleDB, llm-gateway, sentiment-scorer, headline-ner, image builds). Decision reversed 2026-11-16: GPU/NLP work does NOT move to orin1. TX2 fixed config untouched (AGENTS.md rule 3).
- pi2 heat: case removed (airflow fix); soft-temp flag still monitored via power-review WARN column; max 69.3 °C; baseline 51.5 °C after fix.
- pi0: non-cluster DNS host, tailnet, only out-of-cluster alert path (nodewatch). Single-watcher gap observed during 2026-10-18 site-wide power loss.
- **4th Pi worker** (spare Pi 3, 870 EVO boot): planned, not yet joined. Needs control plane on k3s-cp (done), `data`+`light` image imports, add to nodewatch/node-stats/`.hosts.env`/`_creds.py`.

### Observability of nodes
- `6f94a1f` fix(ops): voice STT pin, Orin monitoring, docs for 2026-11-19 rollout. `nodewatch.sh` now watches orin1/orin2 (keys `ORIN1_IP`/`ORIN2_IP` required — missing address = exit 2, not silent gap). `node-stats-log.sh` + root cron `*/5` + logrotate on both Orins. `collect-node-stats.sh` pulls samples over scp. Orins use key auth + `sudo -n` (`ssh orin1`/`ssh orin2`).

---

## 2. Voice Services (STT/TTS on Orin Nano)

New `manifests/voice/` directory — faster-whisper STT + Piper TTS HTTP services on orin1.

- `manifests/voice/stt-service/stt_server.py` (v2.0.0): FastAPI. `GET /healthz` (no auth — kubelet probes), `POST /transcribe` (multipart `audio` → `{"text", "language", "duration}`). Bearer auth via `VOICE_API_TOKEN` only when set; unset = open inside cluster (ClusterIP only). `MAX_AUDIO_BYTES` default 20 MB. Model cached at `/root/.cache/faster-whisper` (hostPath mount on orin1).
- `manifests/voice/stt-service/Dockerfile`: builds on orin1 (arm64, JetPack 7 / CUDA 13), `ctranslate2` built from source with CUDA (PyPI aarch64 wheel is CPU-only). `cudatoolkit` not in image — CUDA libs mounted from host by NVIDIA container runtime.
- `manifests/voice/stt-service/requirements.txt`, `Dockerfile.whispercpp`, `stt_server_whispercpp.py` also present.
- `manifests/voice/tts-service/tts_server.py` + `Dockerfile` + `requirements.txt` + `tts-service-deployment.yaml`.
- `manifests/voice/stt-service-deployment.yaml`: k8s Deployment for STT.
- `tests/test_voice.py`: 143-line test suite.
- `docs/voice` rollout docs (`1f109f6`, `6f94a1f`): Dockerfiles, pinned deps, optional bearer auth, request limits, Piper API fix, PyAV pin; round trip verified (speech → "Reliance price" → `/stock RELIANCE.NS`).
- **Blocker**: `voice-api-token` Secret not created (agent permission system refuses secret-store writes). Until it exists, any pod in the cluster can call STT/TTS unauthenticated. Owner must create it then `rollout restart deploy/stt-service deploy/tts-service`.
- Bot wired 2026-11-19 (`telegram-digest:v45`): voice note transcribed and answered like text, read-only. Needs one real voice note from a phone to fully verify the Telegram download hop.

---

## 3. Data Quality & Observability (OS-1…OS-16)

Major implementation commit `826fa8e` qa(data-quality): implement OS-1..OS-16, plus follow-ups.

### ML-1 anomaly rules (`ops-tools/ml1.py`, `tests/test_ml1.py`)
- New rules: `duplicate_key` (duplicate `(symbol, ts)`), `ohlc_volume_sanity` (volume < 0), `expected_vs_received` (symbol coverage < 95% of expected universe/day). Source-aware thresholds; skip corporate-action days.
- `app.data_anomalies` gained `severity` column (schema key 26): critical = `feed_drop`/`duplicate_key`; warning = `bad_bar`/`coverage` ≥ 0.5; info = rest. Implemented via `_severity()` in ml1.py.

### ML-3 volatility (`ops-tools/ml3.py`, `tests/test_ml3.py`)
- scipy 1.18.1 pinned; variance-targeted GARCH/GJR-GARCH MLE (was silently falling back to EWMA without scipy, then dropped as duplicates). Fallback rows skipped, not relabelled. Writer now upserts (`DO UPDATE`). Canary: 2,232 GARCH + GJR rows, 11 min on pi3.

### ML-5 peer clusters (`ops-tools/ml5.py`, `tests/test_ml5.py`)
- Correlation clusters → `app.peer_clusters`. 8 tests.

### ML-0 experiment infra (`ops-tools/ml0.py`, `tests/test_ml0.py`)
- Walk-forward splitter, leakage test, trial budget, `ml_runs` tracking via `app.ml_runs`. Tested end-to-end with `ret_12m` across 5 universes.

### Per-job heartbeat v2 (`manifests/_common/mdjob.py`, copied into light/data images; `ops-tools/mdjob.py` → removed in favor of in-image copy)
- `mdjob.run_main()` wrapper: one `job_runs` row per execution (ok/fail by return code or exception), adopted by 20 scripts. `rows_written` stays 0 for legacy scripts (they don't report a count).
- `mdjob.job_run()` / `write_window()` for new scripts: DELETE+INSERT per key in ONE transaction (ADR 0005); one reconnect-and-retry on `OperationalError`; contract: use the RETURNED conn after a retry.
- `tests/test_mdjob.py`: 8 tests (`write_window` returns live conn after retry).
- **Not done (on purpose)**: rewriting the 20 working writers onto `write_window` — uniformity only; new jobs use it.

### Metrics heal skipped days (`manifests/stock-screener/scripts/stock_metrics.py`, `tests/test_stock_metrics.py` 7 tests)
- `bars_to_write(bar_ts, have_ts, heal=5)`: writes a metric row for any of a symbol's five newest bars that has none, plus always the newest bar. Fixes the 2026-11-25/26 Yahoo NaN-close gap where a symbol arriving a run late lost that day's metrics.
- First run: `healed_days=468`; 11-25 went from 22,912 → 26,658 metric rows (complete, 2,233 symbols).

### F401 cleanups
- 12 unused imports removed (`ops-tools/ml5.py`'s `import ev0` left, possibly deliberate).

### Audit tooling
- `ops-tools/audit-job-runs.py`: lists all CronJobs, checks each for a `job_runs` row in the last 7 days, exits nonzero if any missing (CI/check step). Known gap: `fx-fetcher` writes no `job_runs` row.
- `ops-tools/audit-price-adjustments.py`: weekly price audit.
- `ops-tools/disk-baseline.py`: records DB size, top tables, TX2 disk % into `app.disk_baseline` (schema key 27).
- `ops-tools/classifier_loop.py` (793 lines, new): Continuous Classification & Factor Validation Loop — Factor & Sector IC audit, stock archetype cohort validation, multibagger gate marginal value (GMV), shrinkage-regularized adaptive calibration. Writes to `stock_reports` (symbol=`__calibration__`) and `out/classifier_loop/`.

---

## 4. LLM / Embeddings (news-embed)

### Model retirement & re-embed (2026-11-23 → 2026-11-27)
- Both NVIDIA embedding models retired upstream (HTTP 410). From 11-23 to 11-26 `news-embed` logged `EMBED-UNAVAILABLE`, then `NEWS-EMBED-OK embedded=0`, exit 0 — silent failure.
- `f830dea` docs: embedding models retired upstream (410) — news-embed writing nothing.
- `2eec086` fix(llm): news-embed waits out gateway rate limits (3×65s waits), reports real embedded counts, exits 1 (`NEWS-EMBED-FAIL`) when it embeds nothing.
- `7647c0c` fix(llm) [LATEST, 2026-11-27]: news-embed isolates a headline the provider refuses (422 "content safety screening") instead of failing its whole batch. Halves a refused batch until the refused headline is alone, logs it, leaves it out (never re-asked in this run). 2 new tests (`tests/test_news_embed.py`, 50 lines). Re-embed finished 2026-11-27 ~02:00 PT: 6,028 rows on `nemotron-3.5-embed-1b`; 2 refused headlines (ids 2629, 3827) keep old-model vectors.
- `REEMBED_FROM=<retired model>` env var: replaces vectors made by a retired model (oldest first); replaced rows lose story_id and regroup among new model's rows.
- Gateway embed → `nemotron-3.5-embed-1b` (still 2048-dim, so `headline_embeddings.embedding vector(2048)` unchanged). `llm-gateway` TASKS #30.

### `bakeoff.py` fix (`fa8d5b6` fix(llm))
- An empty reply is no longer counted as a first-try pass.

---

## 5. Schedules (Pacific time zone fix)

### `80ee5d3` fix(schedules): Pacific time zone is the fix, not a preference
- After the control-plane move to N100 (2026-11-16), all CronJobs without explicit `timeZone` ran in UTC — 8 hours earlier than tuned. Caused real damage: price writers hit Asian pre-open (Indian bars a day late), Indian scores stamped a day behind US, scorecard recorded 0 Indian `screener_rank` snapshots on 11-16/11-18.
- Fix: `timeZone: America/Los_Angeles` on all 34 such jobs (the 2 IST jobs unchanged), enforced by `tests/test_manifest_safeguards.py` `ExplicitTimeZone`. Applied 2026-11-19 11:48 UTC (after slots aged past `startingDeadlineSeconds`, so no catch-up re-fire, no double `telegram-alerts`).
- `node-roles.md` §3 rewritten.

### `pipeline-health` reschedule (`5ead190` docs)
- `45 1 * * *` → `0 13 * * *` PST (after `nse-fetcher` at 11:15 PST) to avoid stale-feed false alarms. `ml1-anomalies` → `0 14 * * *` PST (after pipeline-health; it reads the heartbeat). Verified `HEALTH-OK fresh=16/16`, stale count = 0.

---

## 6. Backups & Restore

### `pull-k3s-backup.sh` (`cab440c`, `4952137`)
- Control-plane backup script fixed: quoting bug (double-quoted Python inside `python3 -c` caused bash syntax error) — it had never produced a backup of the N100 control plane.
- Retargeted from pi2 to k3s-cp; drop the pi2 load gate. Now also pushes each archive to pi3 at `~/k3s-cp-backups/` (mode 600, keeps 7) as in-cluster fast-path copy; workstation copy remains primary off-cluster DR.
- Workstation cron 03:30 local; pull-watched from pi0 via `backup-stamp.sh` (stamps on `/var/lib/nodewatch-stamps/{pg-dumps,k3s-backup}`; `nodewatch.sh` reports `backup-pull:<name>` down if missing/older than 36 h). `tests/test-nodewatch.sh` 14→22 checks.
- First scheduled proof: 03:00/03:30 runs on 2026-11-27.

### Restore drill
- **Rehearsed 2026-11-26**: `k3s-cp-backup-2026-11-27.tar.gz` (1,879 kine rows, sha256 verified) restored into throwaway `rancher/k3s:v1.36.4-k3s1` container on Docker `--internal` network (no LAN route), `--disable-agent`. API served 2 s after start; all 7 nodes listed; `market-data` objects equal to live (46 CronJobs, 5 Deployments, 1 StatefulSet, 9 Secrets, 6 ConfigMaps, 1 PVC); server CA fingerprint = live cluster's. Lesson: on a different host, delete `server/tls/dynamic-cert.json` before starting (cached serving cert lists only old addresses). Container/volumes/network/secrets destroyed afterwards.
- **OS-7 TX2-loss restore rehearsal** (workstation): 578 MB dump restored into network-less `timescale/timescaledb:2.30.1-pg16` container in 80 s (pg_restore 72 s); 19 hypertables, 642 chunks; seven tables compared with live, all identical. Only errors: 714 GRANTs to roles a bare server lacks.
- Restore drill cadence: quarterly (`restore-drill-job.yaml`), after any schema/backup change.

### `pull-backups.py`
- Daily 03:00 local from workstation cron (`--prune-local 7` → `out/logs/pull-backups.log`); rotates only dumps dated ≥ 2026-10-18 whose sidecar verifies. Older/hand-kept copies never touched. `tests/test_pull_backups.py` 3 tests. Workstation `/home` 94% full — that's why rotation exists.

### OS-8 backup credential separation (open)
- Dedicated backup role (`pg_read_all_data`, PG14+) + Secret; owner runs the secret step. Small.

---

## 7. Database Schema (Schema 25)

`manifests/timescaledb/schema-configmap.yaml` (+709 lines) + `schema-job.yaml`:
- New contract views (ADR 0032 contract — views carry the rule-9 time bound internally, so queries against them need no bound of their own): `v_universe`, `v_latest_prices`, `v_latest_scores`, `v_valuations_recent`, `v_latest_valuations`, `v_sector_latest`, `v_upcoming_earnings`, `v_valuation_methods`, `v_latest_scientific_metrics`, `v_latest_calibration`.
- `job_runs` table (`06d-job-runs.sql`).
- `headline_embeddings`, `llm_narratives`, `universe_membership_snapshots`, `factor_returns`, `price_anomalies`, `corporate_actions`, `financial_facts`, `bot_users`, `watchlist`, `prediction_snapshots`, `prediction_outcomes`, `research_items`, `volatility_forecasts`, `stock_clusters`, `calibration_metrics`.
- Ownership drift fixed (2026-11-15, owner-approved): `stock_valuations`, `stock_scientific_metrics`, `sector_metrics` (and chunks) now owned by `postgres`; `REVOKE CREATE ON SCHEMA public FROM pipeline_rw`; explicit DML grants re-issued. Verified no public table owned by `pipeline_rw`; grafana_ro/telegram_app SELECT intact.
- Key 22 guard: `to_regclass` so re-runs don't fail "cannot drop columns from view".
- Key 10 creates `pipeline_rw` NOLOGIN with AR-8 DML grants; `schema-job.yaml` exits on `SCHEMA-FAIL`.
- `valuation.py` no longer runs DDL at runtime (`upsert_catalog()` only). Verified on scratch `timescaledb:2.30.1-pg16`: fresh DB ×2, old→new→new upgrade path clean, views keep 31/31/19 columns.
- `tests/test_manifest_safeguards.py` `SchemaReapplySafety` (static, CI-safe).

---

## 8. ML Evaluation & Research (EV-0 / ML roadmap)

### `ops-tools/ev0.py` (543 lines, `14f2cf7` feat(ml,llm))
- EV-0 signal test harness: monthly Spearman IC + Newey-West t, halves, quintile spread net of 0.2/0.4% costs, turnover, Fama-MacBeth with composite price inputs as controls. Read-only `grafana_ro` role for export.
- First run 2001–2026, 9 price signals × 2 universes × {adj_close, close}: **nothing passes §5** (both universes required). NIFTY 500: 12-1 momentum IC 0.045, t 4.2, +13.5%/yr net — strong; S&P 500 momentum ≈ 0, low-vol/low-beta *negative* = survivorship artefact of today's constituents. `pos_52w` adds nothing after controls.
- `export-pit`/`run-pit` modes; point-in-time membership via `asof_panel()` (`merge_asof ... direction="backward"` on `filed`, `allow_exact_matches=False`).
- Composite unchanged (per §5, ADR 0018).

### `ops-tools/classifier_loop.py` (793 lines, new, `826fa8e`)
- Continuous Classification & Factor Validation Loop:
  1. Factor & Sector IC Audit: cross-sectional Spearman Rank IC, IC-IR, Q5-Q1 excess return spread, sector-level distortion flags.
  2. Stock Archetype Cohort Validation: realized excess return, win rate, 10th-percentile tail drawdown per archetype.
  3. Multibagger Gate Marginal Value (GMV): candidates passing all gates vs near-misses failing a single gate.
  4. Shrinkage-Regularized Adaptive Calibration: blends prior W0 = (0.25, 0.25, 0.20, 0.20, 0.10) with IC-IR posterior weights, bounded by ADR 0018 guardrails (±5% tilt cap, min sample gate).
- Writes calibration report to `stock_reports` (symbol=`__calibration__`) and `out/classifier_loop/report-<date>.md`.

### ML tools
- `ml0.py` (290 lines): experiment infra.
- `ml1.py` (462 lines): anomaly rules + idempotent writer (`app.data_anomalies`).
- `ml3.py` (154 lines): EWMA/GARCH/GJR-GARCH → `app.vol_forecasts`.
- `ml5.py` (228 lines): correlation clusters → `app.peer_clusters`.
- `ml7c.py` (186 lines): LLM story summaries → `app.llm_outputs` kind=story_summary.

### EV results
- EV-19 PEAD/SUE (`a646bad`): FAIL §5 — SP500 IC 0.007 (t 1.0), NIFTY500 0.028 (t 2.7, biased universe). Re-run NIFTY after EV-1 India.
- EV-20 point-in-time Value/Quality sleeves: FAIL §5 — SP500 value IC 0.004 (t 0.4), quality 0.006 (t 0.7); best component FCF yield t 1.8. Composite unchanged.
- G-21 extra signals (`1921669` infra(ml1) deploy v10): `industry_momentum` and `distress_score` predate the 11-19 fixes (compounding, NaN, look-ahead) and must be re-run; net payout yield, distress score need fundamentals/sector data. Each must pass EV-0 §5.
- EV-1 historical index membership: US done 2026-10-26 (ADR 0025, `index_membership` live, drift 0); India half deferred (NSE PDFs).

---

## 9. Telegram Bot Enhancements

### New commands (`275fca0` feat(telegram), `3b143cd`)
- `/valuation <symbol>`: all 15 intrinsic valuation methods + fair value/upside (`stocks.py valuation_text`, bot.py `cmd_valuation`).
- `/calibration`: factor ICs, archetype returns, MB gate margins, shrunk weights (reads `v_latest_calibration`).
- `/methods`: index (2,341 chars live) + `/methods <key, name or category>` detail (34-row catalog with formulas + sources).
- Wired into bot.py COMMANDS + MENU, router SAFE_AI_COMMANDS, nicknames.

### Routing & AI enrichment (`6a4d329`…`13f23be`, `037303c`)
- AI-assisted stock name resolution: nickname → fuzzy → AI gateway layers; forgiving `/stock` `/news` `/watch` lookup ("infosis" → INFY.NS, "microsft" → MSFT, "facebook" → META).
- Natural-language command routing: "tcs price", "facebook quote", "what's nifty at".
- Symbol-aware routing (`telegram-digest:v37`, deployed pi1): DB-backed `stock.symbol_lookup` → `stocks.pick_one_ex` (live universe wins over static map), `ARG_COMMANDS` so `/news|/watch|/top` keep arguments, longest-nickname-prefix matching, exact-command match against `bot.COMMANDS`. Dead-symbol nickname entries realigned (CUB, ETERNAL, TMPV/TMCV, POLICYBZR, NYKAA, RBA, LTF, KARURVYSYA, UJJIVANSFB, UTIAMC); four no-longer-listed dropped.
- `tests/test_router.py` (26 cases, fake lookup), `tests/test_resolver.py`, `tests/test_nicknames.py`, `tests/test_ask.py`, `tests/test_multiuser.py` (38 tests).

### Multi-user (`telegram-digest:v8`, ADR 0012, `0a20135`)
- `watchlist` keyed `(chat_id, symbol)`; per-user holdings, digest, alerts. `/adduser <id> Name`, `/rmuser <id>`, `/users`. Owner = Secret's chat id (restored to private chat). Schema `09-multiuser.sql` applied as `schema-multiuser-09` (delete guard on `timescaledb…`). `bot_users` has 2 active rows named `sailu` (one private chat, one group chat). Stranger chat ignored; owner notified once per chat/day with `/adduser` line.

### Value labelling (`5ead190` area)
- Digest facts block labels ("Sentiment (7-day avg of scored headlines)", "{flow} net, latest day (Rs cr)"), quote table headers ("Close / Day chg / YTD chg"), /stock card adds 52-week high/low, screener scores labelled as percentile ranks, /top tables "Composite / YTD chg / Conf", /multibagger table "Score / Rev / EPS / ROE / Conf" with footnote.

### `telegram-digest:v43` rollout (`bb9c6cc`, `d74e370`, `63dcec2`)
- Built on TX2 from COPY-list contexts; all 38 in-image file md5s = repo. Archived v42/v9. Imported pi1 (both), pi3 + orin2 (data v9; orin2 by owner-run sudo). All 21 data CronJobs on v9. Canaries on orin2: `stock-valuation` VALUATION-OK 2,236 symbols; `fx-fetcher` 10/10 pairs.

---

## 10. Data Corrections & Backfills

### DQ-4 timestamp normalization (2026-10-13, ADR 0013)
- Pre-10-02 history stamped with exchange-local midnight; newer rows at `00:00` UTC. 4,434 duplicate symbol-days removed; 6,320,102 rows rewritten to `00:00` UTC of trade date (`ops-tools/sql/2026-10-13-stock-prices-normalise-ts.sql`). Fresh verified dump first (`marketdata-2026-10-13.dump`); rehearsed on local restore (5.5 min). Live run ~35 min, DB pod peaked 1.75 GiB of 2. Verified: 6,338,993 rows = 6,343,427 − 4,434; 0 non-midnight rows; 0 duplicate trade days; HEGAM.NS 09-07 = 272.20 (matches Yahoo). Rollback: restore from pre-migration dump (no inverse UPDATE).

### DQ-1 corporate actions / adjusted prices
- Total-return `adj_close` recomputed per symbol (close × Π(1 − div/prev close)); never Yahoo's Adj Close. Full actions backfill: 58,866 dividends / 858 symbols, 2,030 splits / 630 symbols + 3 delisted (WBD/PSKY/CTVA). 0 NULL `adj_close` of 6,343,487 rows; `adj_close ≤ close` everywhere. `price_anomalies` writer (`jump_gt_40pct`, `history_restated`; restated history resyncs even without split flag; 2 newest bars exempt). 22 tests. v12 canary: `PRICES-OK fetched=997 anomalies=0 adj_updated=152223`.

### DQ-2 / DQ-3 fundamentals point-in-time
- `financial_facts` writer keys every 10-K/10-Q value by duration and first filing date; repeated comparatives dropped (MSFT: 2,189 raw → 829 facts). yfinance values with `filed` = first day observed. Full pass: `FUNDAMENTALS-OK done=998/998 failed=0` → 305,422 EDGAR facts / 502 US companies, 27,258 yfinance facts / 997 symbols. Screener reader (`FUND_SOURCE=facts`): EDGAR full-year series + TTM FCF, point-in-time `filed <= as_of`, stale series (>460 days) fall back to yfinance. Flipped live 2026-10-18 (rollback = `FUND_SOURCE=yfinance`). Bug fixed before flip: CBOE's EDGAR revenue stops in 2017 (tag change) → v13 guard.

### EDGAR_MAP extension (EV-9, `screener:v16`)
- revenue += `RevenueFromContractWithCustomerIncludingAssessedTax`, `RegulatedAndUnregulatedOperatingRevenue`, `RevenuesNetOfInterestExpense`; net_income += `ProfitLoss`, `NetIncomeLossAvailableToCommonStockholdersBasic`; capex += `PaymentsToAcquireProductiveAssets`, `…OtherProductiveAssets`, `PaymentsForCapitalImprovements`. Rejected: M&A/securities payments, `CapitalExpendituresIncurredButNotYetPaid` (accrual). Canary (DUK/MS/CAT/AMZN): 0 rows lost, each target healed to 2026 periods. `fundamentals-ev9` one-off Job running on pi3 — verify stale counts drop (~100 → ~35).

### NSE fundamentals backfill (G-6, ADR 0021)
- `nse_fundamentals.py`: three eras (archive HTML 2005–11, JSON 2012–24 incl. banks, XBRL 2025→), consolidated preferred, all filings of a period kept, filing-date point-in-time. 11 tests on real captured filings. Canary (TCS/HDFCBANK/DIXON): 259 filings, 1,580 facts, 0 warn. Run history: 2026-10-18 16:30 UTC → 10-19 (23 h): 357/495 symbols, 24,662 filings, 153,978 rows, partial (hit MAX_MINUTES, cursor kept). Resumed 10-19; first resume hit 2.5 h Job deadline (cursor kept, nothing lost). ~100 symbols left, cursor at RVNL.NS. When `cursor cleared`: un-suspend `nse-fundamentals` CronJob, screener DRY_RUN diff, re-run EV-0 with India fundamentals, update coverage row. Known gaps: ~13 symbols with 404-dead archive URLs (HEGAM, COFORGE, ARE&M, KPIL, CEMPRO).

### Deep history backfills (H-1…H-5)
- H-1 FX history: 58,222 rows, USDJPY from 1996, INR pairs from 2003/06.
- H-2 US bond yields: ^TNX/^FVX/^TYX/^IRX from 1990 (36,884 rows) + FRED DGS2/1976, DGS10/1962, DGS30/1977.
- H-3 Fed funds: DFF from 1954-07-01 (26,390 rows).
- H-4 technical indicators: full history for all 38 index tickers (2.6M rows), bar-for-bar identical to live `ta-compute.compute()`.
- H-5 stock metrics: 5 years of weekly snapshots (2.39M rows).
- Chunk fix: fx/yields/rates/ta/metrics tables on 7-day chunks → ~3,500 tiny chunks; DFF COPY failed on "out of shared memory". Fixed to 1-year chunks for new data; fx_rates/bond_yields merged per year. Rows + sums verified identical.

### Dead Yahoo symbols
- 10 S&P names (`NWE` last bar 11-17 "possibly delisted"; QRVO, BLFS, LEG, HLX, CWEN-A, ACA, RAMP, INDV, LXP) still `active` per Wikipedia. Produce WARN per run, no bars; drop out when `universe-refresh` sees tables change. Nothing to back-fill.

---

## 11. Tests (hermetic gate)

`bash tests/run-all.sh` — all green (CI uses same entrypoint). New test files since last major review:
- `test_mdjob.py` (8), `test_stock_metrics.py` (7), `test_news_embed.py` (5→50+), `test_ml1.py` (274), `test_ml3.py` (8→217), `test_ml5.py` (4→86), `test_ml0.py` (98), `test_ml7b.py` (38), `test_ml7c.py` (83), `test_classifier_loop.py` (208), `test_ev0.py` (6→279), `test_voice.py` (143), `test_multiuser.py` (218), `test_router.py` (220), `test_resolver.py` (75), `test_nicknames.py` (52), `test_narrative.py` (12), `test_digest_narrative.py` (24), `test_feature_jobs.py` (230), `test_manifest_safeguards.py` (59), `test_stock_fundamentals_fixes.py` (34), `test_pgcompat.py` (60), `test_sessions.py` (75), `test_precommit-hook.sh`.

Pre-commit hook: gitleaks + secret/address/private-IP checks; `LLM_PROVIDER` added to `NON_SECRET_KEYS` (vendor identifier, not a credential); 2 new hook tests, 21 total.

---

## 12. Marketview (companion app, `projects/marketview`)

Read-only web explorer on pi1 (`local/marketview:v16`, `imagePullPolicy: Never`, 192Mi limit, 1 uvicorn process, pool of 3 read-only DB connections).

- `e2def23` / `96ae712` marketview: v15 = `/ideas` entry signals + `/api/ideas` (gzipped, 10-min TTL cache). v16 = pool of 3 read-only DB connections (was one shared connection) + 10-min per-universe `/api/ideas` cache. `/api/ideas` 2.3–3.5 s cold → 0.4–1.3 s warm on pi1; pod 72Mi/192Mi; all canaries + browser check green.
- Pages: `/`, `/stock/{symbol}`, `/ideas`, `/screener`, `/sectors`, `/sector/{name}`, `/compare`, `/watchlist`, `/scorecard`, `/markets`, `/strategies`, `/strategy/{key}`, `/multibagger`, `/search`, `/reports/{key}`, `/health`, `/api/*`, `/ping`.
- Rule 9: every hypertable query carries `ts >=` bound (linted by `tests/test_app.py` against `db.SQLS`).
- Untrusted text: HTML-escaped before markdown conversion (`render.render_markdown`); Jinja autoescape stays on; nothing else `| safe`.
- Owner decisions pending: (1) Buy/Hold/Sell labels vs AGENTS.md rule 7 ("label, never editorialize"); (2) snapshot signals as `prediction_snapshots` kind for scorecard testing; (3) merge + push `feat/ideas-entry-signals` branch; (4) tailnet exposure (owner-run).

---

## 13. Branch Status

- `main`: stable, all green.
- `feat/telegram-v4-market-views`: ahead of main by ~20 commits. Latest: `7647c0c` fix(llm) news-embed batch isolation + re-embed finished (2026-11-27).
- Recent merge: `08b7807` Merge PR #7 feat/telegram-v4-market-views (2026-10-12 area).
- Deployed images: `marketdata-data:v11` (live on all 21 data CronJobs), `telegram-digest:v44` (bot + digest + alerts). `marketdata-data:v12` / `light:v2` built on TX2 from `c796a5f`, md5-checked, tarballs archived, imported on pi1/pi2/pi3 (pi2 detached), light on TX2 store — **NOT yet applied/deployed** (waiting for next natural §6 cycle or owner decision).
- `marketdata-ml:v2` live 2026-11-19: torch 2.15.0, `huggingface_hub` 1.33.0, FinBERT commit pinned; `sentiment-score.py` loads that revision; `requirements.lock` full freeze (38 packages).

---

## 14. Pending Work (from `docs/pending-tasks.md`)

### Owner-blocked (agent cannot do)
1. **Voice service token** — create `voice-api-token` Secret in `market-data`, restart stt/tts deployments. (2026-11-19)
2. **`model-watch` Telegram alerts** — `cd ../llm-gateway && ops/model-watch.sh install`. Failed 3 nights (11-24…11-26). (2026-11-26)
3. **Tailnet exposure of marketview + Grafana** on pi1 via `tailscale serve` (ClusterIPs resolved from workstation). Feature wave #3, ADR 0028 §6. (2026-11-26)
4. **OS-8 backup credential separation** — dedicated backup role + Secret; design first.
5. **Phone checks** — bot commands + one real voice note.

### Agent-doable (calm cluster window)
6. **Yahoo NSE NaN-close gap** (~40% of Indian symbols, 11-25/26). Prices arrive one run late; derived rows healed in v12. Second India-only price run after ~18:00 IST would close lag. Check India counts for 11-26/27.
7. **pi2 heat verification** — soft-temp flag recurs; verify power-review WARN column stays clean under load.
8. **G-21 signals re-run** — `industry_momentum`/`distress_score` predate 11-19 fixes; net payout yield, distress score need fundamentals/sector data. Each must pass EV-0 §5.
9. **EV-1 India half** — historical NSE index membership from PDFs (US done 10-26).
10. **4th Pi worker join** — after control-plane move (done); import `data`+`light`; add to nodewatch/node-stats/`.hosts.env`/`_creds.py`.
11. **Second watcher host (AR-12)** — Vostro remote site, Debian 13 netinstall pending (roadmap H1).

### Time-gated / recurring
12. **Grafana FII/sentiment re-tune** — ~2026-12, needs 60 days history (only ~8 FII days exist).
13. **Yearly chunk merge** — Jan 2027 for 2026 chunks.
14. **Quarterly restore drill** (`restore-drill-job.yaml`).
15. **Daily `/health` checklist** — 46 CronJobs, `pipeline_heartbeat` 16/16 fresh.
16. **Monthly (1st)** — fdi-watch DPIIT links → 5-min manual INSERT.
17. **After any TX2 apt work** — re-verify iptables wrappers. **eMMC >85%** — prune TX2 docker cruft.

### Needs a decision
18. **Old headline embeddings** — 4,705 rows on retired model `nemotron-3-embed-1b`. Re-embed finished (6,028 rows on new model, 2 refused left on old). Confirm/close or let age out of 72 h story window (ADR 0023).
19. **H-6 FII/DII history** — NSE serves exactly one day; no official bulk archive. Accept forward-only or adopt third-party source. Pending since 10-20.

### Icebox (declined)
JetPack 5 reflash, Longhorn/OpenEBS, Loki, Argo/Tekton, Citus, streaming ingestion, public-website/VPS front.

---

## 15. Load-Bearing ADRs (32 total)

0004 no-registry · 0012 bot · 0013 stock_prices ts · 0022–0024 LLM/embeddings · 0026 valuation-is-descriptive · 0027 marketview · 0028 scorecard/earnings/regime · 0029 universes · 0030 Damodaran/Graham-growth · 0031 strategy lab · 0032 DB contract · 0033 schema 25 / classifier loop.

---

*End of document. Source: `docs/pending-tasks.md` (last reviewed 2026-11-26), git log (HEAD `7647c0c`), source inspection of `manifests/`, `ops-tools/`, `tests/`.*