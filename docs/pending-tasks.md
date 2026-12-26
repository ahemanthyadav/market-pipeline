# Pending Tasks — the single tracker

> **Purpose:** one authoritative list of everything not yet done. Detail lives in
> the linked docs — this file is the index + status. Maintained per AGENTS.md docs
> discipline: mark items ✅ with a date (and where the completion is recorded) when
> done; prune ✅ lines into the relevant doc's history at housekeeping time.
> **2026-12-26 Full Observability + EV-18 + EV-1 India LIVE (`light:v5`, `telegram-digest:v58`):**
> - **OS-5 `pg_stat_statements` LIVE:** Enabled `shared_preload_libraries=timescaledb,pg_stat_statements` on `timescaledb-0`, applied schema `33-pg-stat-statements.sql` (`CREATE EXTENSION` + `GRANT pg_read_all_stats TO grafana_ro`), and added **"Top 15 Slowest Queries (pg_stat_statements)"** to Grafana `DB Health` (validated as `grafana_ro`).
> - **Centralized Logging (Loki + Fluent Bit) LIVE:** Deployed `loki` (`grafana/loki:3.1.0`, `minipc`, persistent `/var/lib/market-data/loki`, 14d retention, `128Mi/384Mi`) + `fluent-bit` (`fluent/fluent-bit:3.1.9`, 5/5 DaemonSet, `24Mi/64Mi` per node, tailing `market-data` & `llm` container logs) in `manifests/monitoring/{loki,fluent-bit}.yaml`; wired `Loki` datasource (`status=OK`) + **"Pipeline & Cluster Logs"** dashboard into Grafana (**16 dashboards live**).
> - **AR-12 Remote Vostro Watcher ready:** Added `--remote` site-down aggregation (`HOME SITE DOWN` when all home nodes + API drop together) to `ops-tools/nodewatch.sh` (`38 passed` in `tests/test-nodewatch.sh`) + turnkey `ops-tools/install-remote-nodewatch.sh` (awaiting Vostro Debian/Tailscale bring-up).
> - **`light:v5` LIVE (`pi1`/`pi2`/`pi3` + `tx2`, 9/9 md5 OK):** Added all 9 OpenBB feeds to `pipeline-health.py` (**28 feeds total**) and auto-populated `provider_health` with real per-run `latency_ms` in `mdjob.py`.
> - **EV-18 Measured Confidence LIVE (`telegram-digest:v58` on `pi1`, 14/14 md5 OK):** Added `wilson_ci()`, `measured_signal_evidence()`, and `format_measured_confidence()` in `manifests/telegram/stocks.py` surfacing live EV-0 factor IC/t-stat (`v_latest_calibration`), 30d beat-benchmark hit rate + Wilson 95% CI (`prediction_outcomes`), and separate Data completeness on `/top` and `/stock`.
> - **EV-1 India `NIFTY500` seeded LIVE:** Ran `nifty_membership.py --from-snapshots` → **`502` point-in-time `NIFTY500` intervals** written to `index_membership` (`dangling=0`, `drift=4`; pre-2026-10 NSE circulars can be layered in via `--circulars-dir` whenever supplied).
> **2026-12-26 Image-baked `job_runs`/`rows_written` rollout LIVE + sibling Prometheus synced:**
> - **All 5 images rebuilt, md5-verified, archived (`SHA256SUMS.all` regenerated), and rolled live:** `local/marketdata-openbb:v3` (`minipc`, 9 OpenBB CronJobs + `openbb-api`, 10/10 md5 OK; `bls-fetcher` canary `rows_written=37`), `local/marketdata-data:v21` (`pi1`/`pi2`/`pi3`, 21 CronJobs, 30/30 md5 OK; `ml1.py`/`ml3.py` wrapped in `mdjob.run_main` + `set_rows_written` across all 8 zero-row data scripts; `ta-compute` canary `rows_written=42`), `local/marketdata-light:v4` (`pi1`/`pi2`/`pi3` + `tx2`, 11 CronJobs, 9/9 md5 OK; `set_rows_written` added to `pipeline-health`, `headline-ner`, `news-fetcher`; `pipeline-health` canary `rows_written=19`), `local/telegram-digest:v57` (`pi1`, bot + 2 CronJobs, 14/14 md5 OK; `digest.py`/`alerts.py` wrapped in `mdjob.run_main` + `mdjob.py` baked in), and `local/marketdata-ml:v3` (`tx2`, `sentiment-scorer`, 2/2 md5 OK; wrapped in `mdjob.run_main` + canary logged `status='ok'`).
> - **Schema 31 + 32 applied (`SCHEMA-OK`):** fixed reserved `pg_backup_ro` → `backup_ro` in `31-backup-role.sql` and added `32-telegram-job-runs-grant.sql` (`GRANT INSERT, UPDATE ON public.job_runs TO telegram_app`).
> - **Sibling repo synced:** updated `../llm-gateway/manifests/prometheus.yaml` to match `manifests/monitoring/prometheus-cluster.yaml` (persistent `/mnt/tx2-ssd/prometheus-data`, `external_labels: {cluster: pi-cluster}`, `kube-state-metrics` + `kubernetes-apiservers` scrapes, all 14 alert rules, `/metrics` RBAC) so re-applying it cannot regress cluster monitoring.
> **2026-12-26 Observability P0–P2 hardening LIVE:**
> - **Prometheus & Alertmanager (ADR 0033 restored & persistent):** Codified `manifests/monitoring/prometheus-cluster.yaml` + `manifests/monitoring/alertmanager-config.yaml` (`ops-tools/apply-alertmanager.sh`). Fixed `llm-prometheus-sd` SA binding (`default` → `llm-prometheus` + `/metrics`), moved `llm-prometheus` TSDB off `emptyDir` onto `/mnt/tx2-ssd/prometheus-data` (`15d`/`2GB` retention), added `external_labels: {cluster: pi-cluster}`, added `kube-state-metrics` + `kubernetes-apiservers` scrapes (9/9 targets `up`), loaded all 14 alert rules (`health=ok`, incl. `KubeAPIServerDown`, `KubeNodeNotReady`, `KubePodCrashLooping`, `KubePersistentVolumeFilling`, `KubeJobFailed`, `KubeNodeDiskFilling`), and fixed Alertmanager `voice-services` token + HTML templates (`equal: [cluster]` inhibition now active). Note: `../llm-gateway/manifests/prometheus.yaml` carries only the LLM-only subset — re-apply `manifests/monitoring/prometheus-cluster.yaml` after any `llm-gateway` Prometheus update.
> - **Grafana hardening & dashboards:** Wired `llm-prometheus` as a Grafana datasource (`status=OK`), synced `manifests/grafana/deployment.yaml` to `minipc` with persistent `/var/lib/market-data/grafana`, hardened alert rules (`execErrState: Alerting` on all 4 operational rules + `noDataState: Alerting` on `stale-feed` & `pg-backup-stale`, verified `7/7 health=ok`), rewrote empty `Pipeline Health` dashboard onto live `pipeline_heartbeat` + `job_runs`, fixed broken `timescaledb_information.hypertables` query & cumulative counter labels + Prometheus TX2 eMMC/SSD panels in `DB Health`, and added `Cluster & LLM Infra` dashboard (15 dashboards live).
> - **Pipeline `job_runs` & `nodewatch`:** Wrapped ConfigMap-deployed `narrative.py`, `news_embed.py`, and `ml7b_per_symbol.py` in `mdjob.run_main` + `set_rows_written` (`apply-llm.sh`), added `fail()` `job_runs` logging to `pg-backup` (`pg-backup-29971290` logged `ok`, 3,178 entries), rescheduled `pipeline-health` to every 6h (`0 1,7,13,19 * * *`; live canary swept 2 stuck `cftc-fetcher` `running` rows, `HEALTH-OK fresh=18/19`), upgraded `ops-tools/nodewatch.sh` with ADR 0033 exponential backoff (`15m→1h→6h→24h`) + `NODEWATCH_IGNORE_NODES` (`35 passed` in `tests/test-nodewatch.sh`, deployed to `pi0`), and refreshed `out/node-stats/` (verified `orin1`/`orin2` UP).
> **2026-12-26 `marketview:v18` LIVE + EV-6/EV-8/EV-18/EV-7/EV-16:** Rolled `local/marketview:v18` on `pi1` (58 MB tarball archived on TX2, `SHA256SUMS.all` regenerated; 7/7 live route canaries green): adds `/scorecard` Phase 2 `entry_signal` (`BUY`/`HOLD`/`SELL`) table + EV-18 `measured_confidence` section, EV-7 200d SMA trend flag on `/markets`, and EV-16 portfolio risk & concentration panel on `/watchlist`. Ran `classifier_loop.py run --horizon 30` on 26,426 resolved 30d outcomes → **410 live `calibration_metrics` rows** + `__calibration__` report. Implemented & EV-0-tested **EV-6** (`risk_scaled_mom`) and **EV-8** (`residual_mom`): both FAIL §5 jointly on US SP500 (composite unchanged per ADR 0018), while India `NIFTY500` `residual_mom` hit IC `+0.053` (`NW t = 5.2`, net `+14.7%/yr`, **IIM-A 4F `α +9.1%/yr, t = 3.0`** — #1 candidate once EV-1 India membership is populated).
> **2026-12-26 `data:v20` LIVE (`entry_signal` Phase 2 + `nifty_membership.py`):** Built `local/marketdata-data:v20` natively on TX2 (31/31 files md5-verified against HEAD, tarball 276 MB archived in `/mnt/tx2-ssd/image-tarballs/` with `SHA256SUMS.all` regenerated), imported on `pi1`/`pi2`/`pi3`, and rolled to all 21 data CronJobs. Live canary `prediction-canary-v20` on `pi2`: `PREDICTIONS-OK snapshots=14426 resolved=2568`, `job_runs.status='ok'` (`rows_written=16994`), backfilled 5 days (`2026-12-20..25`) of `kind='entry_signal'` across all 5 universes (2,117 symbols on `2026-12-25`: 194 BUY / 1,706 HOLD / 217 SELL).
> **2026-12-25 `data:v19` cleanup + global central-bank rates LIVE:** Deleted broken/suspended `edgar-fetcher` and `sdmx-fetcher` live + in repo (`manifests/ingestion/{edgar,sdmx}/`), dropped unpinned `edgartools` + `sdmx1` from `manifests/images/data/` (tarball shrunk 350 MB → 276 MB), and added ECB (`ECBDFR`, `ECBMRRFR`), BoE (`IUDSOIA`), and BoJ/Japan (`IRSTCI01JPM156N`) rates to `rates-fetcher.py` via FRED. Rolled `local/marketdata-data:v19` to `pi1`/`pi2`/`pi3` (21 data CronJobs; 45 CronJobs total, 0 suspended). Live canary `rates-canary-v19` green: `10/10 series`, `rows_written=10`, `job_runs.status='ok'`.
> **2026-12-25 P0–P3 implementation pass COMPLETE (all non-owner-gated items):**
> - **Images rolled live:** `local/marketdata-data:v18` (all 23 data CronJobs on `pi1`/`pi2`/`pi3`, without OpenBB, 350 MB tarball; includes F4 `stock-fundamentals` 640Mi, F11 `prediction-tracker` 7-day missed-day backfill, F12 `mdjob.set_rows_written` across core fetchers), `local/marketdata-light:v3` (all 11 light CronJobs + `apply-llm.sh` ConfigMap; includes F3 weekly `factors-fetcher`, F5 `pipeline-health` v7 closing 8 stale `running` `job_runs` rows, F12 `rows_written`, `langfuse==5.3.0`), `local/telegram-digest:v56` on `pi1` (live 128-day TimescaleDB bar input for `/kronos [symbol]` on `minipc:8081` + `/openbb` backed by `openbb-api:6900` on `minipc`). Live canaries green: `fx-fetcher` (10 rows), `fiidii-fetcher` (2 rows), `prediction-tracker` (3,882 snapshots), `factors-fetcher` (7,733 rows), `pipeline-health` (`HEALTH-OK fresh=16/19`), `/kronos ^GSPC` & `/kronos PLTR`.
> - **Incident 2026-12-24 closed (except owner F7 velero/minio):** dead `fetch-data` CronJob deleted live + in repo (`28a0b84`); Pi kubelet memory protection (F6) verified active on `pi1`/`pi2`/`pi3`; fresh DB dump (`marketdata-2026-12-25.dump`, 612 MB) and k3s backup (`k3s-cp-backup-2026-12-25.tar.gz`) landed; news/sentiment chain fresh (`2026-12-25`).
> - **ADR 0033 monitoring live:** `k3s-watchdog.sh` verified active (`*/2`) on `minipc`; deployed `kube-state-metrics` (`manifests/monitoring/kube-state-metrics.yaml`, pinned `minipc`), added the 4 critical k8s alert rules + fixed `node-exporter` pod-SD & RBAC in `llm-prometheus`, and configured `alertmanager` grouping + `KubeAPIServerDown` inhibition.
> - **Workstation `../market-analyst`:** switched `.python-version` to `3.12` (OpenBB + `vectorbt` + `pandas-ta` all import cleanly) and fixed `analyst/graph.py` Langfuse node decorator (`23 passed` in pytest).
> **2026-12-25 OpenBB API + Telegram `v55` LIVE:** Deployed `openbb-api` Deployment + Service (`:6900`) on `minipc` reusing `local/marketdata-openbb:v2`. Fixed `/openbb` routing hijack (`"openbb"` added to `router.ARG_COMMANDS`), switched `openbb_cmd.py` to call `openbb-api` over HTTP, removed `openbb==5.0.0` from `telegram-digest`, baked `langfuse_tracing.py` into `v55`, and rolled `local/telegram-digest:v55` (212 MB tarball) on `pi1` (bot + digest + alerts).
> **2026-12-25 OpenBB CronJobs LIVE on `minipc` (`local/marketdata-openbb:v2`, amd64):** Built dedicated `amd64` OpenBB image with `openbb-build` pre-baked (`manifests/images/openbb/`), removed `openbb==5.0.0` from Pi `marketdata-data` image + removed 7 duplicate OpenBB manifests (`cboe`, `ecb`, `famafrench`, `federal_reserve`, `imf`, `oecd`, `sec`), pinned the 9 non-duplicate OpenBB CronJobs (`bls`, `cftc`, `deribit`, `finra`, `jodi`, `tmx`, `uscongress`, `usda`, `ustreasury`) to `minipc` (`CriticalAddonsOnly` toleration, `512Mi/2Gi` memory, non-root uid 1000, `backoffLimit: 1`). Fixed 5 script bugs (`cftc` codes/fields + `ux_capital_flows_key`, `usda` month parsing + real USD values, `deribit` daily OHLC aggregation, `finra` `short_interest`, `jodi` 24m window). **All 9/9 live canaries passed on `minipc`** with `job_runs.status='ok'`.
> **2026-12-24 INCIDENT (closed 2026-12-25 except owner F7 `velero/minio`):** `fetch-data` (OpenBB SDK, ~1 GB peak) froze pi2 → pi3 → pi1 nightly from 12-19 (pi3 down ~9 h on 12-24); deleted live (`28a0b84`). F1–F6 and F8–F13 are now deployed and verified (Pi kubelet memory protection active on `pi1`/`pi2`/`pi3`, fresh DB dump `marketdata-2026-12-25.dump`, news/sentiment chain fresh); only owner decision F7 (remove vs cap/pin `velero/minio`) remains open. Detail + fix table: `docs/incident-2026-12-24-fetch-data-memory-cascade.md` §8.
> **Last reviewed: 2026-12-13** (owner: "complete all that can be done"): workstation backup pulls found dead since
> 11-12 and fixed (cron pointed at the pre-reorg folder; `pull-k3s-backup.sh` had a quoting bug, so the N100 control
> plane had **no backup at all** from 11-16 to 11-26); control-plane restore **rehearsed** (scratch container, 2 s to a
> serving API, 36/36 CronJobs, CA matches); price audit clean (0 mismatches); the 11-17/18 failed runs left no gap.
> New watch item: 315 Indian symbols missing the 11-25 bar. Detail: "2026-11-26 pass" in §1.
> **Earlier 2026-11-19** (owner: "fix all that can be fixed"): the 2026-11-15 branch-review findings are
> fixed and LIVE — `marketdata-data:v11` on all 21 data CronJobs (4 canaries green on pi2), `telegram-digest:v44`
> (bot + digest + alerts), voice `stt-service:v3` + `tts-service:v2` on orin1 (text → speech → text round trip
> verified; both had been broken since the 11-17 deploy), `ml7b` deadline 600 s → 3600 s with a script-side budget,
> orin1/orin2 now pinged by pi0's nodewatch and running the node-stats logger. Found and cleared: a truncated
> `marketdata-data-v9.tar` filling the RAM-backed `/tmp` on pi1, pi2 and pi3 (~450 MB of RAM each, since 11-17).
> New §1 items: voice token Secret (owner-run), CronJob schedules now fire in UTC, EV-0 re-run for two G-21
> signals, `marketdata-ml` pins ride the next rebuild. Detail: "2026-11-19 fix pass" in §1.
> **Corrections to the 11-15/11-16 text below:** the voice manifests are NOT blocked (fixed 11-17, working 11-19);
> orin2 no longer runs floating jobs (both Orins are tainted `gpu=orin:NoSchedule`, verified live) — the image
> obligation is **pi1 + pi2 + pi3**.
> **Earlier 2026-11-15** (live cluster check at that time): **6 k3s nodes** (pi1, pi2 cordoned as control plane, pi3, tx2,
> orin1, orin2) + pi0 (non-cluster DNS) — all Ready; **36 CronJobs, none suspended**; 30 of the 31 jobs started in the
> last 26 h `Succeeded` (0 failures; `nse-fundamentals` still `Running` at the check — long weekly job);
> `pipeline_heartbeat` **16/16 feeds fresh**; pi3 dump `marketdata-2026-11-15.dump` (539 MiB) present.
> **After the 2026-11-16 control-plane move:** pi2 is **uncordoned** and is a plain worker; k3s-cp (minipc/N100) is the control plane.
> Floating CronJobs land on **pi1 + pi2 + pi3** (image obligation is **pi1 + pi2 + pi3**; orin2 is GPU-only, no market-data images).
> ~~TX2 SSH credential stale~~ (false alarm: wrong SSH user, corrected below), Orin nodes unmonitored (no nodewatch/host-cron/SSH alias), workstation clock
> skew.** **Node-local schedules are America/Los_Angeles — UTC−7 summer / UTC−8 winter**, so every node-local job's
> UTC instant shifts by an hour at the DST boundary (only `telegram-digest` + `llm-narrative` are explicit IST).
> **Voice services deployed (2026-12-14):** STT/TTS moved to standalone GPU-accelerated services on orin1/orin2 (no k3s). `stt-service` (whisper.cpp GPU on orin1:8000), `tts-service` (Piper GPU on orin2:8001). End-to-end TTS→STT round-trip verified. k3s-agent removed from both Orins (~300-500 MB RAM saved each).
> **Last full review: 2026-12-13** (owner: "complete all that can be done"): workstation backup pulls found dead since
> (data v7 + light v1 imported, uncordoned, fx + factors canaries ran ON orin2). **Corporate-actions backfill COMPLETE**
> (cursor cleared, 1,140 symbols, 245 adj rows) → universe expansion ✅. **`marketdata-data:v7`**: price writers never store
> a mid-session bar (`_common/sessions.py`; the node-local PT schedules caught NSE + APAC mid-session and the index
> fetchers kept only the newest bar, so ^HSI/000001.SS/^STI closes were intraday values, ^NSEI lost 11-04/05/12) — index
> history since 10-01 re-fetched (30/30 APAC closes now = Yahoo final); **`v8`: NSE holiday phantom bars** (Yahoo zero-volume
> carry-forwards — 15,820 rows on 124 closed days 1996–2026, backed up to `out/cleanup/` then deleted; the writer now skips and
> DELETEs them); ML-1 false positives fixed (per-market row
> counts, adj_close returns, per-feed cadence, owns its window); ML-3 upserts; NSE `DUMMY*` rows filtered.
> **`marketview:v14`** (calibration link hidden until it exists). Unfixable-at-source items documented (manual §4).
> Earlier **2026-11-12** (owner: "implement all that can be done"): Schema 25 + the 15-method engine were already
> live (34 catalog rows, today's valuations/scientific metrics written) — tracker caught up. **`marketdata-data:v6` live on all 21
> data CronJobs** (v4→v5→v6 same day): ML-1/ML-3 CronJobs had NEVER succeeded (`python -m ml1_anomalies` — module not in the
> image; both were workstation PSQL_CMD tools) → new `manifests/ml/pgcompat.py` runs them in-cluster via psycopg; ML-3's GARCH/
> GJR-GARCH had silently fallen back to EWMA (no scipy) and been dropped as duplicates → scipy 1.18.1 pinned, variance-targeted
> fit (11 min / 2,242 symbols on pi3), canaries: ML-1 15 anomalies, ML-3 2,232 GARCH + GJR rows. DG-20 cash capture (data only).
> **`marketview:v13` live** (sectors lens medians, calibration table, 34-row method catalog; 9 routes canaried). EV-19/EV-20
> tested — all FAIL §5. Corporate-actions backfill found STALLED since 10-31 at JYOTICNC.NS → resumed. orin2 import ⛔ (sudo
> password ≠ the Pi one). Earlier **2026-11-08** — recovery session: restored `marketdata-data:v1` + `marketdata-light:v1` to pi1/pi3 containerd
> stores (all fetchers had `ErrImageNeverPull` since the 10-31 TX2 prune; `pipeline_heartbeat` frozen at 2026-11-04), forced
> backfill of every active fetcher, data current through Fri 2026-11-06 (markets closed weekend). Built and deployed
> `marketdata-data:v2` and `telegram-digest:v40` to pi1/pi3. Orin2 cordoned pending image import; orin1 tainted (STT/TTS only).
> Earlier **2026-10-30** (owner: "deploy all changes + create a deployment guide"): telegram
> **v34 live** on pi1 (bot deployment + digest/alerts CronJobs; rollout clean, live specs verified). v33
> **burned, never deployed** — built minutes before 36e6529 landed, in-image md5 caught stale
> stocks.py/bot.py; the §6 cycle now carries step 3b (verify image contents vs HEAD) and the new
> `docs/deployment-guide.md` is the start-to-finish wrapper (indexed in README). Tarball archive at 79
> images, SHA256SUMS regenerated. No digest canary by policy (off-schedule fan-out to members); owner-side
> `/sp500` is the functional check for the v34 features (index quant values + /sp500).
> Earlier **2026-10-26** (deploy + backlog pass — owner said "deploy all" then "implement all"):
> staged hardening applied · telegram v24 live (probe + non-root canary PASSED) · host keys pinned · H-6
> decided forward-only · AR-8 ⛔ blocked on an owner-run Secret/role creation (§1) · netpol finding: TX2
> kernel has no ipset → unenforced on the DB's node (header documents it) · **EV-9 done** (`screener:v17`→
> v18 same day) · **Auto/FMCG + MIDCAP150 done** (`nse-fetcher:v7`; NSE caps 70 records/call — paginated)
> · **G-20 done** (`factors-fetcher:v1`, first mdjob adopter) · **EV-1 US done**
> (ADR 0025, schema 14, `membership-history` CronJob — US signal work unblocked; India deferred, PDFs).
> House-prescribed next: the EV-0 §5 re-run on point-in-time membership (own session, pair review).
> **Later same day (owner: "get all gaps covered / all famous calculations / sector info"):** the ADR 0026
> valuation layer shipped as `screener:v20` — schemas 15/16/17 applied (`schema-valuation-17` Job), daily
> `stock-valuation` CronJob (the 29th, 02:10): 10-method intrinsic panel (Graham, peer multiple, FCF
> perpetuity, 2-stage DCF, DDM, EPV, residual income, Lynch PEG) for every active symbol →
> `stock_valuations` (canary: 998 symbols, 983 with a fair value), sector→style relevance tables (31
> sectors, 64 weighted metrics with reasons) driving method selection, `sector_metrics` daily aggregates,
> and stock-report now renders sector lens + fair-value panel + "what matters in this sector" + a
> `__sectors__` analysis row (canary: 50 reports + 31 sector rows). v19 burned on a column-name bug
> (stock_prices.symbol), caught by canary. DDM coverage and reported share counts complete with the
> 10-31 EV-9 weekly pass. ALL of it descriptive — composite untouched (ADR 0026 hard rule). Earlier **2026-10-25** (full-project review pass, 3-agent + synthesis; fixes implemented same session:
> pre-commit `@@PW@@` pattern-bypass closed (+2 hook test cases) · `tests/run-all.sh` single entrypoint (AGENTS/CI/CLAUDE.md all point at it) ·
> `mdjob.write_window` now returns the live conn after a retry (+`tests/test_mdjob.py`, 8 tests) · ops-tools: labeled runcmd timeout (rc 5),
> getfile/putfile error handling + exit codes, optional `.ssh_known_hosts` pinning, `_creds` unquoted-whitespace warning, `ev0 --start`
> ISO-date validation, nodewatch flock + token via curl stdin · test coverage: 8 small fetchers + alerts.py + power-review verdict
> (3 new test files, 55 checks) · rule-9 bounds in bot /fii + digest headlines/flows · HTML-safe `trim_html` (bot/digest/alerts) ·
> bot getMe retry + /tmp/bot-alive heartbeat · news-fetcher `time.mktime`→`calendar.timegm` (UTC bug latent off-cluster) · CI pip pins ·
> doc staleness (README git/ADR-count/v16, telegram doc header, schema-job + grafana comments). STAGED, NOT APPLIED → see the three
> new §1 items: manifest hardening apply, telegram v24 rebuild, AR-8 writer role. Earlier **2026-10-20 06:05 UTC** (completion pass: G-22 verified closed (502/503, only VYLR) · EV-9 EDGAR_MAP extended,
> `screener:v16` live, verification pass running · story threshold tuned to 0.82 (ADR 0024 amended) · H-6 depth checked (NSE serves
> 1 day — owner decision) · Auto/FMCG + MIDCAP150 NSE-direct avenue verified to 2015 · telegram v23: /ask carries the 52-week range.
> Earlier 04:20 UTC: **power acceptance PASSED on all four nodes — the pi1 item is closed**; **pi2 rebooted again ~01:56 UTC 10-20**,
> cause unknown, 0 undervolt. Earlier: **2026-10-18 13:10 UTC** (engineering pass done — see §1 first two items). Earlier: **2026-10-18 07:50 UTC** (`screener:v11` live — corporate_actions recording, canary OK; first k3s control-plane backup;
> site-wide power event 10-18 ~06:00 UTC explained — all 5 machines rebooted, 0 undervolt; pi1 formal 24 h window due 10-19 06:20 UTC;
> DQ-3 proven via DB; 10-17 overclaims on DQ-2/AR-2/AR-5 corrected back to open). Previously **2026-10-14 06:49 UTC** (power item **closed as hardware-complete** — owner confirmed pi1 on its own
> supply; live read 06:49 UTC: all four nodes PASS, `dmesg` undervoltage counts 0 on every Pi, pi2 heat WARN only;
> **pi1's 24 h acceptance still open, due ≥ 2026-10-15 05:40 UTC** — see §1. Previously 2026-10-14 06:40 UTC:
> `screener:v10` deployed incl. pi1 — clean under the import burst, DQ-1 split resync live, missed digest refired;
> pi1 hung 02:02 UTC, power-cycled, now on its own supply — new 24 h trial in §1; previously 2026-10-13 04:55 UTC: final power review = pi1 FAIL; DQ-4 repaired, CTVA repaired, stale-feed noise fixed; earlier 2026-10-12 maintenance pass: scheduled runs verified, Grafana alerts retuned and applied, data-quality findings DQ-1/DQ-4/G-22, power review interim = pi1 FAIL; see §1. Previously 2026-10-10: the 2026-10-09→10 outage —
> node-local stats logging deployed per ADR 0011; screener v8 fixes + first
> full-quality run verified 2026-10-09; Grafana screener dashboard live).

Legend: 🔶 pending · ⛔ blocked (by what) · 🔄 recurring · 🤔 needs a decision ·
🧊 icebox (deliberately not doing — kept visible so it stays deliberate)

---

## 0. What completing each open item takes (index, 2026-10-20)

Every open item below, sorted by what unblocks it. "Agent" = any work session can do it unaided once the condition is met.
Detail stays with each item; this is the decision view — keep it in sync when items close.

**Gated on a running job (agent, automatic):**
| Item | Unblock | Then |
|---|---|---|
| ~~G-6 NSE backfill follow-ups~~ | ✅ `nse_fundamentals` cursor cleared 2026-11-01 03:22 UTC; CronJob un-suspended (live + manifest) 2026-11-03; DRY_RUN diff done (facts vs yfinance — different top-50 rankings, same counts: SP500 503/452, SP600 599/539); EV-0 re-run done (nothing passes §5, both universes required); §4.3a coverage updated (5 universes: SP500/SP400/SP600/NIFTY500/NIFTYMICROCAP250) |
| ~~EV-9 verification~~ | ✅ `fundamentals-ev9` completed; stale-count query = 0 stale series / 0 stale symbols 2026-11-03 | tracker tick ✅ |

**Agent-ready, needs only a calm cluster window:**
| Item | What | Effort |
|---|---|---|
| ~~Staged manifest hardening apply~~ | ✅ applied 2026-10-26 (netpol: TX2 kernel lacks ipset — documented no-op for the DB) | done |
| ~~Telegram v24 rebuild~~ | ✅ live 2026-10-26 incl. probe + non-root canary | done |
| ~~AR-8 PGUSER flip~~ | ✅ done 2026-10-30 (Secret `pipeline-db-rw`, role `pipeline_rw`; write path verified 11-03) — this row was stale | done |

**Owner hands/decision first — then mostly minutes, not sessions:**
| Item | What it takes from the owner | Agent part after |
|---|---|---|
| Worker heat (pi1/pi2/pi3) | buy + fit heatsinks/fan (pi2 case already off) | read the next power-review WARN column |
| ~~Persistent journald on pi1/pi2~~ | ✅ owner said yes; applied 2026-10-20 (ops manual §8: the RPi `40-rpi-volatile-storage.conf` gotcha) | done |
| ~~Router UDP 51820 forward~~ | ✅ owner checked 2026-10-20: forwarding page EMPTY — no rule exists, closed | done |
| CGNAT claim | ✅ agent-verified 2026-10-20 (NOT CGNAT); one router-WAN-page glance closes it | unblocks pi0 tailnet DNS (~30 min agent work) |
| Phone check of bot commands | 10 min on the phone (incl. `/ask TCS 52 week high`) | fix any layout breakage found |
| Who messaged the bot | confirm the chat id is `sailu` (2 min) | tracker tick |
| Off-site backup | pick destination + encryption, create the account/credentials | build the restic/rclone job + docs (~1 session) |
| k3s restore drill | a spare SSD + ~1 h at the bench | agent drives the §9 steps alongside |
| ~~H-6 FII/DII history~~ | ✅ owner decided 2026-10-26: **forward-only** — no third-party backfill; item closed | done |

**Time-gated — the calendar does the work (agent acts at the date):**
| Item | Due | Effort then |
|---|---|---|
| ~~Story-cluster hand-check at 0.82~~ | ✅ done 2026-10-29 — 105 multi-headline groups checked, all genuine merges | ~1 h review |
| ~~ML-7a narrative watch → ML-7b~~ | ✅ done 2026-11-03 — 17 runs, shortlist notes in out/ml-7b-shortlist-notes.md | review |
| ~~EV-0 §5 re-run on point-in-time membership~~ | ✅ done 2026-11-04 — SP500 uses point-in-time membership (101,931 symbol-months), nothing new passes §5, composite unchanged | 1 session |
| ~~Price-audit retirement~~ | ✅ retired 2026-11-26 — audit clean again (0 mismatches, 5,413 comparisons, `out/price-audit-2026-11-26.csv`), 22 days after the 11-04 repair; the daily split resync covers it. Tool kept for ad-hoc use | done |
| ~~Grafana FII/sentiment re-tune~~ | ✅ done 2026-12-25 — FII −5000 → −8000 Rs cr (58 d: p05 −9,559, fires 5/58=8.6%, 1/50 post-Oct-8); 7d sentiment −0.15 → −0.07 (68 post-10-12 d: mean +0.0155, sd 0.0463, p05 −0.0663, fires 3/68=4.4%; −0.15 fired 0/88). Applied + Grafana rolled, 5/5 rules `health=ok` | done |
| ~~Yearly chunk merge (2026 chunks)~~ | ✅ done 2026-12-25 — merged closed `2026-01-01..2026-12-18` sub-year chunks after verified `marketdata-2026-12-25.dump` (612 MB): `stock_prices` 43→1 (total 109→67, 6 s), `index_prices` 42→1 (143→102, 1 s), `bond_yields` 43→1 (111→69, 1 s), `fx_rates` 43→1 (74→32, 1 s); row counts identical, live `2026-12-18..2027-12-18` 365-day chunks untouched. `2026-10-18-merge-weekly-chunks.sql` guarded against year-straddling 365-day chunks. Future years already create 365-day chunks (`06e`); check small 7-day hypertables annually if any exceed ~150 chunks | done |

**Per-natural-rebuild (zero marginal cost when an image next changes anyway; never rebuild for these alone):**
AR-2 `mdjob` adoption (API fixed + tested 2026-10-25 — ready to adopt) · AR-5 lock installs (14 images) ·
F401 import cleanups · per-job heartbeat v2 · telegram `stocks.py` `series()` onto the facts path ·
news-fetcher `timegm` fix (in repo 2026-10-25; identical behavior in-cluster, so next natural news rebuild) ·
per-image `securityContext` (runAsNonRoot + drop caps — **telegram canary PASSED with v24 2026-10-26**; roll out to the
other images per natural rebuild, news next) ·
~~telegram v25 riders~~ → **v25 SHIPPED 2026-10-26**: valuation-watch buy alert (ADR 0026 amendment,
owner-approved — entering names, reasoning in the line, ≤5/run; first live lines land with the next
02:45 alerts run), `/sectors` command, fair-value line on `/stock` (16 new tests, 120 in the file;
no-send validation green). Still queued for v26: `stocks.py series()` onto the facts path ·
marketview deep-links from the card (needs the owner's exposure decision first).
Each is ~20 min *inside* an already-happening §6 cycle.
**Done in-repo, rides the next telegram-digest §6 cycle:** `/valuation <symbol>` command
(stocks.py `valuation_text`, bot.py `cmd_valuation`, router/nicknames wiring, 6 new tests in
tests/test_stocks.py) — shows all 15 intrinsic valuation methods + fair value/upside for a stock.
**Also done in-repo:** `/calibration` (stocks.py `calibration_text`, reads `v_latest_calibration`,
factor ICs / archetype returns / MB gate margins / shrunk weights) and `/methods`
(stocks.py `methods_text`, reads `v_valuation_methods`, 34-row catalog with formulas + sources).
Both wired into bot.py COMMANDS + MENU, router SAFE_AI_COMMANDS, and nicknames.

**Projects — each needs its own session(s) plus a decision or ADR (order per §16 priorities):**
| Project | Size | Gate / first decision |
|---|---|---|
| **EV-1 historical index membership** | ✅ US done 2026-10-26 (ADR 0025, `index_membership` live, drift 0) — US signal work UNBLOCKED; 🔶 India seeded 2026-12-26 (`502` `NIFTY500` intervals from `--from-snapshots`, drift 4) — remaining: load pre-2026-10 NSE circulars via `nifty_membership.py --circulars-dir`, backfill exited-symbol prices, re-run `ev0.py run-pit` (runbook: ADR 0025 Amendment) | India: supply pre-2026-10 circular PDFs/CSVs in `out/nse-circulars/` |
| ~~**UI / Analysis Explorer**~~ | ✅ BOTH PHASES LIVE 2026-10-26: 4 new Grafana dashboards (24 queries validated as grafana_ro pre-apply; 11 total) + the **marketview** web app in its own repo (ADR 0027, `local/marketview:v4` on pi1, all routes canaried 200, bad input 404s) — port-forward exposure; NodePort/`tailscale serve` = 🤔 owner choice | done |
| ~~EV-9 (roadmap half): more statement lines~~ | ✅ done 2026-10-26, `screener:v17` live, canary 3/3; universe fills on the 10-31 weekly run | done |
| EV-10…14 → EV-17/18 composite v2 | ✅ EV-10…14 & `composite_v2` tested 2026-12-26 (`ev0.py run-pit` + FF5/IIM-A α, `out/ev0/report-ev19-20-2026-12-26.md`): all FAIL §5 on SP500 PIT (`share_issuance` best IC 0.019 t 2.7; `accruals` α +5.0%/yr t 3.0); NIFTY500 `composite_v2` PASSes §5 on biased universe (IC 0.051 t 4.6) but IIM-A 4F α t 1.1 → **composite unchanged (ADR 0018)**; 🔶 EV-18 measured confidence open | EV-1 India / per-universe rule = owner |
| ~~G-20 factor returns~~ | ✅ done 2026-10-26 (`factors-fetcher:v1` live, terms verified); ✅ **2026-12-26 EV-0 §5 test-4 factor-alpha extension done** (`ev0.py` `export_factors` + `factor_alpha` NW-HAC vs US FF5+MOM / IN IIM-A 4F) | done |
| ~~G-21 extra signals~~ | ✅ **ALL 6 tested 2026-12-26** (`out/ev0/report-2026-12-26.md` + `report-ev19-20-2026-12-26.md` with FF5/IIM-A α): `amihud`, `max_daily_ret`, `idio_vol`, fixed `industry_momentum`, fixed PIT `distress_score`, and PIT `net_payout_yield` (SP500 IC +0.016 t 1.8, net +0.8%/yr, α +3.0%/yr t 1.6) all FAIL §5 jointly (composite unchanged) | done |
| **Orin Nano STT/TTS voice node** | ✅ **Services live on orin1 2026-11-19** (`stt-service:v3`, `tts-service:v2`; Dockerfiles + pinned `requirements.txt`, optional bearer auth, request limits, `tests/test_voice.py`; round trip verified). The 11-17 deployment never worked: TTS crash-looped (wrong Piper API, wrong model file), STT returned 500 on every request (PyAV 19). ✅ **Bot wired 2026-11-19 (`telegram-digest:v45`)**: a voice note is transcribed and answered like text, read-only (verified from the bot pod: speech → “Reliance price” → `/stock RELIANCE.NS`; the Telegram download hop needs one real voice note from a phone). Whisper model cached on the node. 🔶 Remaining: the `voice-api-token` Secret (owner-run, §1); spoken replies via `tts-service` (not built — replies are tables) | small | owner |
| ~~Auto/FMCG + MIDCAP150 fetcher~~ | ✅ done 2026-10-26 (`nse-fetcher:v7`, series live 2015→today) | done |
| ~~ML-0 experiment infra~~ | ✅ done 2026-11-04 — `ops-tools/ml0.py` (walk-forward splitter, leakage test, trial budget, `ml_runs` tracking via `app.ml_runs`); tested end-to-end with ret_12m across 5 universes | ~1 session |
| ~~ML-1 anomaly v1~~ | ✅ **actually live 2026-11-12** (the 11-04 CronJob ran `python -m ml1_anomalies` — that library module, `manifests/ml/ml1_anomalies.py`, was never copied into the image and has no entry point — failed every night; 2026-11-13 rule fixes: per-market row counts, adj_close returns, per-feed silence threshold, DELETE+upsert of its window; now `ml1.py run` on `marketdata-data:v6` via `pgcompat`, canary 15 anomalies) — `ops-tools/ml1.py` (bad_bar, feed_drop, row_count_drop, scraper_drop rules; writes to `app.data_anomalies` idempotently; `tests/test_ml1.py` 11 tests all pass) | ~1 session |
| ~~ML-3 vol / ML-5 peers / ML-4 regime~~ | ✅ ML-3 **actually live 2026-11-12** (CronJob never ran before; GARCH/GJR silently fell back to EWMA without scipy — fixed: scipy pinned, variance-targeted MLE, fallback rows skipped not relabelled; canary 2,232 GARCH + GJR rows, 11 min on pi3. 2026-11-13: writer now upserts (`DO UPDATE`), shipped in v7) (`ops-tools/ml3.py` EWMA/GARCH/GJR-GARCH → `app.vol_forecasts`; `tests/test_ml3.py` 8 tests) | ✅ ML-5 done 2026-11-04 (`ops-tools/ml5.py` correlation clusters → `app.peer_clusters`; `tests/test_ml5.py` 4 tests) | ML-4 descriptive-only until EV-0 shows value |
| ~~ML-7c story summaries~~ | ✅ done 2026-11-04 (`ops-tools/ml7c.py` LLM summaries → `app.llm_outputs` kind=story_summary; `tests/test_ml7c.py` 3 tests) | needs gateway to run live |
| ML-6 GBM ranker | gated | hard gate: EV-0 + EV-1 + composite v2 pass §5 |
| v2+ architecture (§4) / icebox (§6) | multi-session | deliberately later / deliberately never |
| ✅ **Control plane migration → `k3s-cp` on the N100, bare metal (decided 2026-11-15 as a VM, applied 2026-11-16 on bare metal)** | Replace pi2 as the k3s server with k3s server installed directly on the N100 at home (Kubernetes node name `minipc`; whole host, 4 cores / 16 GB): Ubuntu 26.04 bare metal (no Proxmox, no VM), k3s v1.36.4+k3s1, Coolify on the same host. Server tainted `CriticalAddonsOnly=true:NoExecute` (amd64: never runs marketdata pods). pi2's `state.db` + token + TLS restored onto k3s-cp; all 6 agents repointed to k3s-cp and Ready ✅ (pi1, pi3, pi2, tx2, orin1, orin2). Afterwards: retarget `ops-tools/pull-k3s-backup.sh` from pi2 to `k3s-cp` (done ✅, drop the pi2 load gate), point pi0 nodewatch's API probe at k3s-cp (done ✅), upgrade the server to v1.37 (done ✅ 2026-11-26), and relax AGENTS.md rule 2 (done ✅). The restore was rehearsed 2026-11-26 (row below). **The retargeted `pull-k3s-backup.sh` never worked until 2026-11-26** (quoting bug, see §1). Runbook: `hardware/CONTROL-PLANE-MIGRATION.md`. | multi-session | N100 → Ubuntu + k3s (Coolify + app DB backups first); calm cluster window |
| **tx2 workload separation (AR-10)** | **On hold.** TX2 keeps all workloads (TimescaleDB, `llm-gateway`, `sentiment-scorer`, `headline-ner`, image builds). Decision reversed 2026-11-16: GPU/NLP work does NOT move to orin1. Still open: a long-term home for TimescaleDB off the EOL TX2. TX2 fixed config untouched (AGENTS.md rule 3). | multi-session | Orins on Ethernet + monitored first; ops manual §2 re-verification after any tx2 change |
| **Rust incremental rewrite** | ✅ **All 5 heavy pure-DB Pi CronJobs LIVE in Rust 2026-12-26 (`out/rust-bench/report-2026-12-26.md`):** combined daily Pi wall time cut from **~15.7 min avg (~28 min peak)** → **~42 s** (~22× faster overall) and combined K8s memory requests cut from **1,920 MiB → 256 MiB** (-1.66 GiB): **(1) `ml3-volatility`** (`local/marketdata-rust:v2`, 29 MB tarball): **7.6 s vs 507.4 s** on `pi2` (**66.7× faster**; pure compute **149.7×**), 33.9 MB RSS, 6,687/6,687 DB rows identical (`max_rel = 4.76e-14`); **(2) `stock-metrics`** (`local/stock-metrics-rust:v1`, 28 MB): **8.1–8.7 s vs 232.5 s** on `pi2` (**28× faster**, up to 85× vs 727 s peaks), 19.1 MB vs 89.1 MB RSS, 26,689/26,689 DB rows identical (`max_rel = 8.82e-16`); **(3) `stock-screener`** (`local/marketdata-rust:v2`): **11.7 s vs 60.9 s** (`pi2`; 68.3 s avg / 172 s max, **5.2×–14.7× faster**, with live-price value repricing enabled), 22.6 MB vs 113.3 MB RSS, 1,647/1,647 non-SP600 rows identical (0 diffs) + fixed a silent Python `latest_metrics` bug that overwrote SP600 with a stale 11-27 date; **(4) `prediction-tracker`** (`local/marketdata-rust:v2`): **10.2–12.8 s** snap / **5.7 MB vs 41.2 MB RSS** (**7.2× less RAM**), 0 non-SP600 diffs across 16,660 rows, bulk `UNNEST` outcome resolution; **(5) `ta-compute`** (`local/ta-compute-rust:v2`, 28 MB): **4.0 s vs 14.4 s**, **7.2 MB vs 97.9 MB RSS** (**13.6× less RAM**), 378/378 identical (`max_rel = 7.57e-13`). | done | — |
| ✅ **Control-plane restore rehearsed 2026-11-26 & 2026-12-25 (v1.37.2)** | Re-rehearsed 2026-12-25 on `rancher/k3s:v1.37.2-k3s1` using `k3s-cp-backup-2026-12-25.tar.gz` (2.4 MB, sha256 OK, SQLite integrity `ok`, 1,880 kine rows) on a Docker `--internal` network (`--disable-agent`, step 4b `dynamic-cert.json` removed): extract 71 ms, API `/readyz` **2.3 s**, all 5 nodes listed, `market-data` objects matched snapshot, server CA SHA-256 fingerprint matched live (`CA_MATCH=YES`); scratch container/network/files destroyed. Earlier 2026-11-26 rehearsal verified v1.36.4 in 2 s. Steps & timings: ops manual §10. | done | — |
| ✅ **pi2 post-transfer role** | **Decided 2026-11-15: plain worker for CPU jobs.** pi2 is already a Ready worker against k3s-cp (k3s-agent service created, `K3S_URL` repointed from pi2 to k3s-cp, uncordoned). Import `data` + `light` images on pi2 as the next image cycle comes around. | small session | Control plane migration complete ✅ |
| **Orins GPU-only (decided 2026-11-15)** | **Applied.** Floating CronJobs moved off orin2 back to pi1/pi3/pi2. orin1 and orin2 are GPU-only workers for voice (STT/TTS) + robotics. Both tainted **`gpu=orin:NoSchedule`** (verified live 2026-11-19 — not `PreferNoSchedule`: CPU jobs cannot overflow onto them). nodewatch + node-stats were NOT in place until 2026-11-19 (this row said they were); access is `ssh orin1`/`ssh orin2`, no ops-tools password slot. Keep `data` + `light` NOT imported on orin2 (no market-data jobs run there). Update `docs/node-roles.md` §1/§3 when applied | small session | Orins wired + monitored; pi2 a worker, or the 4th Pi joined, so the Pis have the room |
| **4th Pi worker (spare Pi 3, 870 EVO boot)** | Added 2026-11-15. 64-bit Pi OS on the 870 EVO over USB (Pi 3 B: check `otp_dump` 17: = `3020000a`), cgroup memory flags, reserved IP; name `pi4` or `pi3b`. **Join it after the control-plane move.** Cordon it until `data` + `light` are imported; every later image cycle imports on it too. Add it to nodewatch/node-stats, `.hosts.env` and `_creds.py`. Prep: workspace `hardware/INVENTORY.md` §3.3 | small session | Control plane on `k3s-cp`; a switch port |
| **Second watcher host (A29 / AR-12)** | pi0 is the only out-of-cluster alert path. **Decided 2026-11-15: a Vostro (remote site)** pings the home nodes over Tailscale and sends a Telegram alert when the whole home site goes dark. That covers home power and uplink loss, which no home host can. Optionally the 4th Pi also runs `nodewatch.sh` as a host cron to cover a pi0 failure. Normally-closed relay if it ever drives power control. | small session | Vostro has 8 GB RAM (upgraded); Debian 13 netinstall pending (roadmap H1) |

---

## 1. Immediate (next checkpoint: tomorrow's `/health`)

### 2026-12-23 pass: Control Plane Stability & Alerting (from ADR 0033)

**Context:** 2026-12-23 02:30–20:40 IST cluster-wide outage (18 hours) caused by k3s control plane failure on N100 (minipc). Generated 72+ Telegram alerts via nodewatch.sh every 5 minutes. Root cause: N100 runs both k3s control plane AND Coolify Docker on same bare metal — documented risk with no HA, no resource isolation.

| Priority | Action | Effort | Risk Reduction | ADR Ref |
|----------|--------|--------|----------------|---------|
| **P0** | Move Coolify off N100 → pve2 | 2–4 hrs | Eliminates #1 instability cause (shared host contention) | §Immediate Action Plan |
| **P0** | Add k3s watchdog cron on minipc | 30 min | Auto-recovers API in <2 min if process dies | §Immediate Action Plan |
| **P1** | Deploy kube-state-metrics + Prometheus rules | 1–2 hrs | Replaces nodewatch with proper alerting; covers pod/container/node metrics | §Alerting Improvements |
| **P1** | Configure Alertmanager grouping/inhibition | 1 hr | Reduces alert spam 10x (group control plane → workers, inhibit worker alerts when API down) | §Alerting Improvements |
| **P2** | Set up Vostro as secondary watcher (AR-12) | 2–3 hrs | Covers site-wide power/uplink loss; pi0 is single point of failure for alerting | §Monitoring Gaps |
| **P3** | Evaluate k3s HA (3 control planes vs external DB vs status quo) | 1–2 days | ✅ 2026-12-25 — keep Option A (single CP + watchdog + Coolify→pve2); Option B rejected (bootstrap deadlock/EOL tx2); Option C deferred | §Prevention |

- [ ] **P0: Move Coolify off N100 → pve2** — Migrate Coolify containers to pve2 Coolify (production SaaS host). N100 becomes dedicated k3s control plane. Verify: pve2 Coolify runs apps; N100 only k3s + systemd; no iptables/Docker contention.
- [x] ✅ 2026-12-25 **P0: Add k3s watchdog cron on minipc** — Verified `/usr/local/bin/k3s-watchdog.sh` installed and scheduled `*/2 * * * *` in root crontab on `minipc`.
- [x] ✅ 2026-12-25 **P1: Deploy kube-state-metrics + Prometheus rules** — Deployed `manifests/monitoring/kube-state-metrics.yaml` on `minipc` (`1/1 Running`, `llm` ns), added `llm-prometheus-sd` RBAC + pod-SD fix for all 5 `node-exporter` pods + `k8s-cluster-alerts` rules (`KubeAPIServerDown`, `KubeNodeNotReady`, `KubePodCrashLooping`, `KubePersistentVolumeFilling`), and switched `llm-prometheus` to `Recreate` strategy.
- [x] ✅ 2026-12-25 **P1: Configure Alertmanager grouping/inhibition** — Updated `llm/alertmanager-config` (`group_by: [alertname, cluster, service]`, `group_wait: 30s`, `group_interval: 5m`, `repeat_interval: 4h`, and `inhibit_rules` suppressing `KubeNodeNotReady`/`LLMNodeDown` when `KubeAPIServerDown` fires) and rolled `alertmanager`.
- [ ] **P2: Set up Vostro as secondary watcher (AR-12)** — Install nodewatch.sh on Vostro (remote, Tailscale). Monitor home nodes + k3s API over Tailscale. Telegram alerts on site power/uplink loss. Covers pi0 failure.
- [x] ✅ 2026-12-25 **P3: Evaluate k3s HA** — Decision & cost/benefit documented in ADR 0033 (`docs/adr/0033-control-plane-stability-and-alerting.md` §Prevention): keep single `minipc` control plane + `k3s-watchdog.sh` + P0 Coolify move to `pve2`. Option B (external Postgres on `tx2`) rejected due to in-cluster bootstrap deadlock and EOL `tx2` SPOF; Option C (3-node embedded etcd HA) deferred ($250–$400+ hardware + 3× quorum overhead while mains power has no UPS per ADR 0019 and `timescaledb-0` remains single-node; revisit triggers recorded).

### 2026-11-26 pass (owner: "complete all that can be done")

- [x] ✅ 2026-11-26 **Workstation backup pulls were dead from 11-12 to 11-26 — fixed.** Two independent faults:
  (1) the workstation crontab still ran both jobs from the pre-reorganisation workspace folder, which no longer
  exists, so neither `pull-backups.py` nor `pull-k3s-backup.sh` had run since 2026-11-12 (cron mails nowhere, the
  logs simply stopped); (2) the `pull-k3s-backup.sh` retargeted to k3s-cp on 11-16 put double-quoted Python strings
  inside a double-quoted `python3 -c`, so the remote script died with a bash syntax error — it had **never produced a
  backup of the N100 control plane**. The newest archive on disk was pi2's from 11-12. Fixed: crontab paths
  repointed (previous crontab saved as `out/logs/crontab.bak-20261126`), quoting fixed, both jobs run by hand:
  `K3S-BACKUP-OK k3s-cp-backup-2026-11-27.tar.gz rows=1879` (+ pi3 copy verified), dumps for 11-25 and 11-26 pulled,
  sha256 ok. **First scheduled proof: the 03:00/03:30 runs on 2026-11-27** — check both logs.
- [x] ✅ 2026-11-26 **The workstation pulls are now watched from pi0.** Each pull, on success, touches a stamp on pi0
  (`ops-tools/backup-stamp.sh` → `/var/lib/nodewatch-stamps/{pg-dumps,k3s-backup}`, key-auth SSH); `nodewatch.sh`
  reports `backup-pull:<name>` as down when a stamp is missing or older than 36 h, with the same one-message-per-change
  and 6-hourly reminder logic as a dead node. Installed on pi0 (md5 = repo, previous script kept as
  `nodewatch.sh.bak-20261126`), dry run `down=[none]`, both stamps written by hand after today's pulls.
  `tests/test-nodewatch.sh` 14 → 22 checks. No image rebuild, no new secret.
- [x] ✅ 2026-11-26 **Control-plane restore rehearsed** — §0 projects row; steps and timings in ops manual §9.
- [x] ✅ 2026-11-26 **Price audit clean; weekly audit retired** (§0 time-gated table, §5).
- [x] ✅ **Yahoo NaN close for Indian symbols — RESOLVED (self-healed).** As of 2026-12-13, India latest bar is
  2026-12-11 (2,976 bars in last 3 days) — Yahoo is serving final closes again. No further action unless it recurs.
  Derived rows remain fixed by data v12 `stock-metrics` skip-day fill.
- [x] ✅ 2026-11-26 **`docs/backup-restore-runbook.md` rewritten for k3s-cp.** The duplicated node table and the full
  job schedule are gone (they point at `node-roles.md` §1 and ops manual §3, which are checked); the TimescaleDB restore
  now shows the real `pre_restore`/`post_restore` procedure instead of `pg_restore -c` into the live database; the
  `ranched` path typos are fixed.
- [x] ✅ 2026-11-26 **Two `Failed` Job objects from Sat 2026-11-21 deleted** (`intraday-fetcher-29921170`,
  `rbi-fetcher-29921220`; pods long gone, cause unknown, every later run succeeded, heartbeat 16/16).
- 🤔 **Left for the owner (unchanged):** k3s server upgrade to v1.37 (restore now rehearsed, so it is unblocked —
  owner said go ahead the same evening, see the entry below); voice token Secret; AR-8 Secret + role; OS-8 backup
  role (needs a Secret). The per-rebuild riders (mdjob adoption in the 23 remaining writers, per-job heartbeat v2,
  `stocks.py series()`, F401) were deliberately NOT done in this pass: they change code inside the shared images and
  the tracker rule is never to rebuild for them alone. The `securityContext` and lock-install riders are already
  complete (every workload manifest has a `securityContext`; all three shared images install from `requirements.lock`).

- [x] ✅ 2026-11-26 **k3s server upgraded v1.36.4 → v1.37.2+k3s1** (owner: "go ahead with the v1.37 upgrade"). Binary
  swap on k3s-cp per workspace `hardware/UPGRADE-2026-11.md` §1a: fresh `pull-k3s-backup.sh` archive first (2,007
  rows, also on pi3), binary sha256 checked against the release file, old binary kept as `/usr/local/bin/k3s.v1.36.4`,
  `systemctl restart k3s`. API back in ~20 s; all 7 nodes Ready; `CriticalAddonsOnly` taint intact; 36 CronJobs; the 6
  always-on pods never restarted; `intraday-fetcher` canary wrote 486 rows; no error-level lines in the k3s journal;
  Coolify containers untouched. This ends the Orin (v1.37.2) > server skew. ✅ **Pi agents upgraded the same evening** (runbook §1b: pi2 → pi3 → pi1, one at a time, sha256-checked arm64
  binary, old one kept as `k3s.v1.36.4` on each; Grafana, the bot and marketview never restarted; canary job ran on
  pi2). Whole cluster is v1.37.2 except the TX2, which stays pinned at v1.35.3. ✅ Rollback binaries `/usr/local/bin/k3s.v1.36.4` deleted 2026-12-13 (re-verified absent on all 4 nodes `minipc`, `pi1`, `pi2`, `pi3` on 2026-12-25; also re-enabled `tailscaled` on `pi1`). ✅ Control-plane restore rehearsal re-run on `rancher/k3s:v1.37.2-k3s1` on 2026-12-25 (API ready 2.3 s, 5/5 nodes, CA match, ops manual §10).
- [x] ✅ 2026-11-26 **Headline embeddings had stopped (provider retired both embedding models, HTTP 410) — restored.**
  From 11-23 to 11-26 `news-embed` logged `EMBED-UNAVAILABLE`, then `NEWS-EMBED-OK embedded=0`, exit 0, and nothing
  flagged it. The gateway side was fixed the same evening by the `llm-gateway` session (its TASKS #30: `embed` →
  `nemotron-3.5-embed-1b`, still 2048-dim, so `headline_embeddings.embedding vector(2048)` is unchanged). Here:
  `news_embed.py` now (1) waits out the gateway's rate limit instead of abandoning the backlog on the third batch,
  (2) reports the headlines it really embedded when it stops early, (3) ends `NEWS-EMBED-FAIL`, exit 1, when it could
  embed nothing (2 new tests, 5 total). Shipped with `apply-llm.sh` (ConfigMap, md5 = repo; no image change).
  Catch-up: two manual runs embedded 144 + 1,031 headlines on the new model (8 rate-limit waits in the
  second, none fatal); **0 headlines left un-embedded**, `NEWS-EMBED-OK embedded=1031 grouped=1031`.
- [x] ✅ 2026-11-27 **Old headline embeddings replaced** (duplicate of the re-embed entry below: 6,028 rows migrated to `nemotron-3.5-embed-1b`, 2 content-safety-refused rows kept old model). Note 2026-12-25: `llm-gateway` subsequently switched `embed` to local `ollama/embeddinggemma:300m` (768-dim) — see ML-2 below.
- [x] ✅ 2026-12-26 **`model-watch` (namespace `llm`) Telegram credentials verified live** (`llm/model-watch-alerts` Secret exists; recent failure run logged `alert sent to Telegram`).
- [x] ✅ 2026-11-26 **`bakeoff.py`: an empty reply is no longer a first-try pass** — written by the llm-gateway session
  (its TASKS #29), committed here; shipped in the same ConfigMap apply.

- [x] ✅ 2026-11-26 **`marketdata-data:v12` + `marketdata-light:v2` LIVE** (owner: "implement still open tasks"). Built on
  the TX2 from commit `c796a5f`; every script in both images md5-checked against the commit (28 + 9 files);
  tarballs in the TX2 archive with `SHA256SUMS.all` regenerated; imported on pi1, pi2 (detached), pi3, and light on the
  TX2's own store; staged tarballs removed. Live: 21 CronJobs on data v12, 11 on light v2. Canaries all green, on
  pi2, pi3 and the TX2: `fiidii-fetcher`, `headline-ner` (`NER-OK`), `fx-fetcher` (10/10), `stock-metrics`,
  `news-fetcher`, `yields-fetcher`. Finished at ~21:05 PT, before the 22:30 nightly window. What it carries:
  - **Per-job heartbeat v2 — every job now writes a `job_runs` row** (`mdjob.run_main`, 20 scripts; status `ok`/`fail`
    from the return code or exception, end time, error text). Verified live: six `ok` rows from the canaries.
    `rows_written` stays 0 for these scripts (they do not report a count). Closes the "Per-job heartbeat v2" item and
    the recording half of AR-2/AR-3. **Not done, on purpose:** rewriting the 20 working writers onto
    `mdjob.write_window` — that would replace tested SQL in every feed for uniformity only. New jobs use it.
    Next step (no rebuild): point the Grafana stale-feed rule and `/health` at `job_runs`.
  - **`stock-metrics` fills skipped days.** It now also writes a row for any of a symbol's five newest bars that has
    none (`bars_to_write`, `tests/test_stock_metrics.py`, 7 tests). First run: `healed_days=468`; 2026-11-25 went from
    22,912 metric rows to 26,658 (2,233 symbols — complete).
  - **F401 cleanups** (12 unused imports; `ops-tools/ml5.py`'s `import ev0` left, it may be deliberate).
  - `stocks.py series()` onto the facts path: already shipped in an earlier telegram build — the rider line was stale.
  - **Rollback:** re-apply the manifests at `2eec086` (data v11 / light v1 are still in every node's store).
- [x] ✅ 2026-11-26 **Old headline embeddings are being replaced** (owner: "implement"). `news_embed.py` gained
  `REEMBED_FROM=<retired model>`; three chained Jobs (`news-reembed-{1,2,3}-20261126`, 50 batches each, 45 s apart)
  replace the 4,705 rows of `nemotron-3-embed-1b`.
  **Finished 2026-11-27 ~02:00 PT: 6,028 rows on `nemotron-3.5-embed-1b`, all grouped into stories; 2 rows left on the old model.**
  - The chain stalled at 3,863: the provider refuses some headlines (HTTP 422 "input rejected by content safety
    screening"), and one refused headline failed its whole batch of 48. The batch is always the oldest pending
    rows, so every later run hit it and embedded nothing. This would also have blocked the nightly job for good
    the first time a new headline was refused.
  - Fix (`news_embed.py` `embed_skipping_rejected`, shipped by ConfigMap, 2 new tests): a refused batch is halved
    until the refused headline is alone; that headline is logged and left out, the rest are embedded.
  - Headline ids 2629 and 3827 are the two refused; they keep their old-model vectors (never compared with the new ones).
  - A manual re-embed Job inherits the CronJob's 3,600 s deadline: keep `MAX_BATCHES` ≤ ~40 per Job at `PAUSE=45`.
  - Not done: a refused *new* headline has no row to mark it, so the nightly job will re-isolate it each night
    (about a dozen extra gateway calls). A permanent marker needs a schema column; add one only if refusals become common.
- 🔑 **Owner-run, refused to the agent again on 2026-11-26** (the permission system denies secret-store writes and
  network exposure — not worked around):
  1. Voice token — the block under "OWNER-RUN: voice service token" below. Add
     `kubectl -n market-data rollout restart deploy/telegram-bot` so the bot picks the token up too.
  2. `model-watch` Telegram alerts — `cd ../llm-gateway && ops/model-watch.sh install` (copies the two Telegram
     fields from `market-data/telegram-bot` into `llm/llm-gateway-alerts`, never printed).
  3. Tailnet exposure of marketview + Grafana — the block under "OWNER-RUN: tailnet exposure" below.
  4. OS-8 backup role — `31-backup-role.sql` + `PGUSER`-parameterized `pg-backup` staged 2026-12-26; owner runs schema Job + `pg-backup-ro` Secret + `PGUSER` flip (`docs/backup-restore-runbook.md` §3).
  Phone checks (bot commands, one real voice note) are also yours.

### 2026-11-15 open-source roadmap review (`market-pipeline-github-improvement-roadmap.md`)

Every recommendation in that doc, with its status. Verdicts and evidence: the review banner at the top of the doc.
The ids **OS-n** are stable; cite them when picking one up. Legend as in the header:
🔶 open · 🤔 owner decision · ⏸ deferred until a trigger · 🧊 declined (revisit trigger) · ✅ already covered.

**Data quality (doc §3.1 Soda Core, §3.11 Great Expectations)**
- [x] ✅ **OS-1: Duplicate-key + OHLC sanity rules in ML-1** (instead of Soda).
  - Added to `ops-tools/ml1.py`: `duplicate_key` (duplicate `(symbol, ts)`), `ohlc_volume_sanity` (`volume < 0`),
    and `expected_vs_received` (symbol coverage < 95% of expected universe per day). Source-aware thresholds;
    skip corporate-action days (coverage measured against expected trading symbols).
  - `app.data_anomalies` gained a `severity` column (schema key 26) with scoring: `feed_drop`/`duplicate_key`
    = critical; `bad_bar`/`coverage` ≥ 0.5 = warning; rest = info.
  - Results go into `app.data_anomalies`; tests in `tests/test_ml1.py` (OS1NewRules, 5 new tests; 21 total pass).
- [x] ✅ **OS-2: Grafana panel for data-quality history.**
  - New `data-quality.json` dashboard: anomalies per kind per day (bar chart), latest anomalies table
    (severity-ranked), critical/warning + info anomaly stats (last 24h).
  - New `anomaly-spike` alert rule in `provisioning.yaml` fires on critical/warning anomalies in last 24h.
- [x] ✅ **OS-3: Severity policy for anomalies.**
  - Design: critical blocks only the affected dataset (feed_drop, duplicate_key), warning alerts (bad_bar/coverage
    ≥0.5), info records (scraper_drop, low-score). Implemented via `_severity()` in ml1.py + `severity` column.
- [ ] 🔶 **Soda Core / Great Expectations as frameworks.** Heavy dependency sets for 1 GB arm64 nodes,
  duplicating the above. Revisit if the rule count outgrows ML-1.

**Database observability (doc §3.2 postgres_exporter)**
- [x] ✅ **OS-4: DB health panels without Prometheus** (instead of the exporter).
  - New `db-health.json` dashboard: active connections, idle-in-transaction, deadlocks, temp bytes,
    largest hypertables + chunks, dead tuples + last autovacuum, TX2 disk (pgdata) %.
  - Schema key: none needed (pg_stat_database/pg_stat_user_tables readable by grafana_ro).
  - Alerts: disk pressure, connection count (on db-health dashboard). Bounded queries; measure cost on TX2.
- [x] ✅ 2026-12-26 **OS-5: `pg_stat_statements`** for slow-query visibility — enabled via `shared_preload_libraries=timescaledb,pg_stat_statements` on `timescaledb-0`, schema `33-pg-stat-statements.sql` (`CREATE EXTENSION` + `GRANT pg_read_all_stats TO grafana_ro`), and Top 15 Slowest Queries panel in Grafana `DB Health`.
  which means a StatefulSet `args:` change and a DB restart (cluster-mutation skill rule 7). Trigger: a slow-query
  problem OS-4 can't explain.
- 🧊 **Prometheus + postgres_exporter.** No Prometheus in the cluster; a TSDB on 1 GB nodes for what OS-4 does in SQL.
  Revisit if Prometheus arrives for another reason (e.g. the SaaS stack).

**Backup and recovery (doc §3.3 pgBackRest, §6 Phase 2)**
- [x] ✅ **OS-6: Measured recovery drill.** Extended `manifests/timescaledb/restore-drill-job.yaml`:
  - records RTO (restore wall-clock) and RPO (dump age = now − dump mtime) each run;
  - verifies TimescaleDB extension version, hypertable count and chunk counts after restore;
  - spot-checks representative rows per key table (stock_prices, fx_rates, bond_yields, interest_rates, news_sentiment);
  - logs `RESTORE-DRILL-OK rto= rpo=` for the backup runbook.
- [x] ✅ 2026-11-26 **OS-7: TX2-loss restore rehearsal — done on the workstation.** The 11-26 dump (578 MB) restored
  into a network-less `timescale/timescaledb:2.30.1-pg16` container in 80 s (pg_restore 72 s); 19 hypertables, 642
  chunks; seven tables compared with live, all identical. Only errors: 714 GRANTs to roles a bare server lacks.
  Not rehearsed: pointing the cluster's clients at the copy. Record: `docs/backup-restore-runbook.md` §3.
- [ ] 🔶 **OS-8: Backup credential separation** (doc §5 security). **2026-12-26 staged in repo:** `31-backup-role.sql` in `manifests/timescaledb/schema-configmap.yaml` creates least-privilege `backup_ro` (`pg_read_all_data` + `job_runs` INSERT) and `manifests/backup/cronjob.yaml` is parameterized via `PGUSER` (still defaults to `postgres` so tonight's backup is unaffected). Remaining: owner runs the schema Job, sets `backup_ro` password into Secret `pg-backup-ro`, and flips `pg-backup` `PGUSER` (`docs/backup-restore-runbook.md` §3). Restore stays superuser.
- [ ] 🤔 **OS-9: PITR (pgBackRest + WAL archiving) decision**, after the Vostro off-site copy (AR-11) runs.
  - For: write-once tables (prediction snapshots, raw headlines, `bot_users`) can't be re-fetched.
  - Against: WAL archiving adds I/O and config on the EOL TX2.
- ✅ Already covered: nightly dump + sha256 (`pg-backup`); a workstation copy (`pull-backups.py`); an isolated restore
  target (`restore-drill-job.yaml`); an independent off-site copy is decided (AR-11, Vostro + `restic`).

**Analytical SQL (doc §3.4 dbt, §3.9 warehouse layers)**
- 🧊 **dbt Core.** Schema keys + `v_*` contract views (ADR 0032) already own schema and lineage; dbt would be a second
  owner of views. Revisit if analytical SQL outgrows the contract views, or if a second analyst joins.
- 🧊 **Raw/staging/marts layering.** The doc itself says a new warehouse isn't required; the `app` schema plus the
  contract views are the layering in use. Revisit with dbt.

**Quantitative research (doc §3.5 VectorBT, §3.6 ML4T, §3.7 Zipline, §6 Phase 4)**
- [x] ✅ **OS-10: Check EV-0's reports against doc's §3.5 metric list.**
  - EV-0 has IC, quintile spread, turnover, net-of-cost spread and Fama-MacBeth slope (§5 criteria 1-4). All present.
  - Consider adding max drawdown, Sharpe/Sortino, a benchmark-relative line and an explicit held-out period to the
    `out/ev0/` report. Research-only; the §5 acceptance test stays the gate. Small.
- [x] ✅ **OS-11: Run the doc's §8 "Quantitative research" checklist against EV-0.**
  - Checklist items: point-in-time membership (EV-1 applied to SP500; India still today's constituents — biased),
    corporate actions (EV-0 adj_close skips recorded splits via `_common/sessions.py`), signal timing (next-month fwd),
    costs (COST per trade), benchmark (quintile vs universe), out-of-sample (1st/2nd half IC sign), retained config
    (price controls only for criterion 4 — PARTIAL). Recorded gaps: India sleeves partial (NSE feed has no balance
    sheet), FM t uses price controls only. Small.
- ⏸ **VectorBT.** Duplicates EV-0's harness... (deferred, trigger-based)
- ⏸ **ML4T Backtest / Zipline Reloaded.** (deferred, trigger-based)

**Fundamentals provenance (doc §3.8 Financial-DataBase)**
- [x] ✅ **OS-12: Point-in-time join rule** — verified compliant. `ev0.py asof_panel()` keys on `filed` strictly before
  month-end (`merge_asof ... direction="backward"` on `filed`, `allow_exact_matches=False`); `first_filed()` keeps
  `keep="first"` sorted by filed. Screeners (`stock_screener.py`, `stock_fundamentals.py`, `nse_fundamentals.py`,
  `valuation.py`) use `ORDER BY ..., filed DESC` with `DISTINCT ON` → latest filed per period. Window filters on
  `period_end` are range filters, not availability joins. No `period_end`-as-availability joins found.
- [x] ✅ **OS-13: Amendment handling audit** — verified compliant. Research (`first_filed`, `keep="first"`) picks
  first-filed values; current display (`filed DESC`) picks latest-amended. Consistent across EDGAR + NSE paths.
- ✅ Already covered: CIK mapping and EDGAR ingestion (`stock_fundamentals.py`); filing/period/accession fields;
  first-filed values in EV-19/20.

**Telemetry and orchestration (doc §3.10 OpenTelemetry, Dagster)**
- [x] ✅ **OS-14: Every job records `job_runs`** (doc principle 4, "observable": outcome, duration, row counts).
  - New `ops-tools/audit-job-runs.py`: lists all CronJobs, checks each for a `job_runs` row in the last 7 days,
    exits nonzero if any missing (CI/check step). Known gap confirmed: `fx-fetcher` writes no `job_runs` row.
  - Fix: add a `job_runs` INSERT (job_name, status, rows_written) at the end of each job's script.
- 🧊 **OpenTelemetry Collector.** The doc agrees: add it only when cross-service tracing is needed. `job_runs` + logs suffice.
- 🧊 **Dagster.** The doc's own "don't migrate the CronJobs". Revisit if inter-job dependencies outgrow schedule offsets.

**Security and network (doc §5)**
- [x] ✅ **OS-15: Verify NetworkPolicy enforcement.** `timescaledb-ingress-same-namespace` exists.
  - Verify: `kubectl run -n default debug --rm -i --tty --image=busybox -- nc -z -w2 timescaledb.market-data.svc.cluster.local 5432`
    must FAIL (timeout/refused) from another namespace; a market-data-ns pod must succeed. Confirmed policy present
    in `manifests/grafana/provisioning.yaml` (pipeline alert rules reference it); TX2 kernel lacks ipset so unenforced
    on the DB node (documented no-op — header in ops manual). Small, read-mostly.
- ✅ Already covered:
  - Tailscale-only access; the DB isn't public;
  - separate roles: `pipeline_rw` DML-only, `grafana_ro`, `telegram_app`, with schema DDL as `postgres` via the
    schema job (drift fixed 2026-11-15);
  - secrets in k8s Secrets + `.secrets.env`.

**Baseline (doc §6 Phase 0)**
- [x] ✅ **OS-16: Weekly size + disk baseline** to complement OS-4: DB size, top-10 tables and both TX2 disks,
  appended to a small `app` table, so growth is a trend rather than a snapshot.
  - New `ops-tools/disk-baseline.py`: records `db_size_bytes`, `top_table`, `top_table_bytes`, `tx2_emmc_pct`,
    `tx2_ssd_pct` into `app.disk_baseline` (schema key 27). Disk % read from env vars populated by a tx2 host cron
    reading `df`; DB size/top tables via SQL.
  - Schema key 27 created `app.disk_baseline` (+ index on recorded_at).
- ✅ Already covered:
  - job state (`/health`, `job_runs`);
  - schema version (`schema_migrations`);
  - image tags (`workloads.py --check`) and tarball sha256s (`SHA256SUMS.all`);
  - feature branches;
  - rollback (deploy guide §5).

**Doc §9 "What not to do yet"** stands as written (no Dagster migration, no second warehouse, not both validators,
not several backtest engines, no research on the cluster, keep the migration/contract process). Recorded here so a
future session doesn't re-propose them.

### 2026-11-15 branch review (`feat/telegram-v4-market-views` vs `main`)

Three-area code review plus live read-only checks. Gates were green before it started. Six findings fixed in code,
each with a regression test that fails on the old code. **Deploy is still pending.**

- [x] ✅ **R-1 Bot admin bypass:** the usage-error re-route and the unknown-command router called handlers without
  the owner check, so `/multibagger /adduser <id> X` let any member add users (`/top /users` leaked chat ids).
  - Fix: every path goes through `bot.run_command()`, which enforces `ADMIN`.
  - Tests: `test_multiuser.py` `test_member_cannot_reach_admin_commands_via_reroute`, `test_run_command_enforces_owner_on_every_admin_command`.
- [x] ✅ **R-2 Schema re-run broken:** key 22 re-defined three views that key 25 widened, so every re-run after key 25
  would fail "cannot drop columns from view".
  - Fix: key 22 now only creates those views when they don't exist yet (`to_regclass` guard).
  - Verified on a scratch `timescaledb:2.30.1-pg16` container: fresh DB ×2, and old→new→new (the live upgrade path) — all clean, views keep 31 columns.
- [x] ✅ **R-3 k3s backup copy to pi3** (commit `4952137`): it targeted the pod-mounted `/var/lib/market-data/backups`
  hostPath and never landed.
  - Now `~/k3s-cp-backups/` (700/600, sha256 re-checked on pi3). First copy verified live 2026-11-15. Details: backup runbook.
- [x] ✅ **R-4 Fresh/DR schema build failed:** key 23 granted to `pipeline_rw`, but no key created it, and the job
  printed `SCHEMA-OK` anyway.
  - Fix: key 10 creates `pipeline_rw` NOLOGIN with the AR-8 DML grants; `schema-job.yaml` now exits on `SCHEMA-FAIL`.
  - Also: `valuation.py` no longer runs DDL at runtime (`upsert_catalog()` only). Key 25 already creates everything it
    added, and a DML-only `pipeline_rw` fails `ALTER TABLE` ("must be owner"), which was verified on the scratch DB.
  - Test: `test_manifest_safeguards.py` `SchemaReapplySafety` (static, CI-safe).
- [x] ✅ **R-5 Fact-check gate loosened:** the tolerance went from ±0.01 to ±0.1 on 2026-11-08, so "1.30%" passed for a 1.21% fact.
  - Fix: a number now passes only if it equals the fact rounded or truncated to the decimals actually written (percent form included).
  - Test: `test_narrative.py` `test_tolerance_is_the_written_precision_not_a_flat_window`.
- [x] ✅ **R-6 `/sp500`, `/index` P/E always "–":** the query used `DISTINCT ON (symbol)`, which dropped the P/E row.
  - Fix: `DISTINCT ON (symbol, metric)`.
  - Test: `test_stocks.py` `test_distinct_on_keeps_latest_pe_and_pb_per_symbol` (the fake applies the query's own key).
- [x] ✅ **Deployed R-1..R-6, 2026-11-15 19:15–19:40 PST.**
  - Built on TX2 from COPY-list contexts; **all 38 in-image file md5s = repo**. Archived `telegram-digest-v43` /
    `marketdata-data-v9` (`SHA256SUMS.all` regenerated).
  - Imported: pi1 (both), pi3 + orin2 (data v9; orin2 by owner-run sudo).
  - **telegram v43 live:** bot rolled on pi1, digest + alerts on v43. Owner check: `/sp500` P/E median.
  - `apply-llm.sh`: the ConfigMap `factcheck.py` md5 = repo.
  - **Schema** Job `schema-review-1115`: SCHEMA-OK. md5 WARN only for keys 10 and 22 (expected). Views keep 31/31/19 columns.
  - **All 21 data CronJobs on v9** (live jsonpath; the 14 one-shot backfill Jobs in the same files were deliberately not applied).
  - Canaries on orin2: `stock-valuation` VALUATION-OK 2,236 symbols (`job_runs` ok); `fx-fetcher` 10/10 pairs written.
- [x] ✅ **Ownership drift fixed 2026-11-15 ~19:37 PST (owner-approved).** In one transaction, as postgres:
  - `stock_valuations`, `stock_scientific_metrics` and `sector_metrics` (and their chunks) are now owned by `postgres`.
  - `REVOKE CREATE ON SCHEMA public FROM pipeline_rw`; explicit DML grants re-issued.
  - Verified: no public table is owned by `pipeline_rw`; grafana_ro/telegram_app SELECT intact.
  - Re-canary `stock-valuation` as DML-only `pipeline_rw`: VALUATION-OK, still 2,236 rows (idempotent).
- [x] ✅ 2026-11-19 **Review findings fixed** (each verified against the code before fixing; commit `5a64b0c` + follow-up; tests added in the named files; live via the images in the header):
  - Data (`marketdata-data:v11`):
    - ✅ `predictions.py`: the return base is re-read from `stock_prices` at the snapshot date at resolve time, so base and target share one adjustment basis (a later split no longer books a fake return). No outcome had been written yet — the first 30-day horizon lands ~11-26. (`test_feature_jobs.py` `PredictionRebase`)
    - ✅ `ev0.py` `distress_score`: joins statements on the filing date (strictly before the price date), first-filed values only, and a late filing for an older period never replaces a newer one. (`test_ev0.py` `G21Signals`)
    - ✅ `ev0.py` `industry_momentum`: compounds (1 + r) once; one member's NaN no longer blanks the sector.
    - ✅ `stock_prices.py`: `prev_close` is seeded from the DB (bounded 45-day lookback), so the oldest bar of the window is phantom-checked. (`test_stock_prices.py` `PhantomFirstBar`)
    - ✅ `ml1.py`: each DELETE spans exactly the window its rule re-scanned (price rules `--days`, `row_count_drop` `--days + 10`). (`test_ml1.py` `OwnsExactlyItsWindow`)
    - ✅ `ml3_volatility.py`: the EWMA forecast takes one more step so the newest return counts. (`test_ml3.py` `EwmaUsesTheNewestReturn`)
    - ✅ `valuation.py` `easton_mpeg`: the dividend term is `r × DPS`, not `r × DPS × g` (Easton 2004: P = (eps₂ + r·dps₁ − eps₁)/r²). Catalog formula updated in the script and the schema ConfigMap. Effect on the 11-19 run: KO 17.54 → 37.50, JNJ 79.46 → 127.33, ITC.NS 66.15 → 186.86, MSFT 265.60 → 296.77; `fair_value` (the median of the methods) moves with it for dividend payers. Descriptive only (ADR 0026).
    - ✅ `universe_refresh.py`: an SEC CIK-map outage degrades to "keep the stored CIK" instead of failing the S&P refresh.
  - Bot (`telegram-digest:v44`):
    - ✅ `router.format_route` escapes args.
    - ✅ `valuation_text` handles NULL `upside_pct` / counts / `ts`.
    - ✅ Facts fallback: only the whole phrase may reach the AI resolver (one gateway call per message, not one per word).
    - ✅ Nickname rows are checked against the live universe (real row returned; a stock nickname whose symbol left the universe falls through; index/FX tickers exempt). All 119 stock nicknames resolve in the live universe today.
    - ✅ The AI route to `watch` is list-only — any argument is dropped (`/watch tesla` is an implicit add).
    - ✅ `/sectors` fits PHONE_WIDTH 38 (long names clipped); verified 38 on live SP500 data.
    - ✅ `/scorecard` labels d1/d10 per kind (d1 = best-ranked for `screener_rank`, least upside for `valuation_upside`) and says how excess is computed.
    - ✅ `/methods` is an index (2,341 characters live) + `/methods <key, name or category>` detail; the full catalog never fit 4096.
  - Ops:
    - ✅ Voice: see the Orin row in §0 — Dockerfiles, pinned deps, optional auth, limits, the Piper API fix, the PyAV pin.
    - ✅ `ml7b`: script stops itself at `BUDGET_SECONDS` 3000 and exits 0; Job deadline 3600 s (applied via `apply-llm.sh`, live spec verified). First scheduled proof: Sat 2026-11-21.
    - ✅ `images/*/Dockerfile` comments: `vN` tags and the real import list (pi1, pi2, pi3).
    - ✅ `opencode.jsonc`: `mcp-telegram-bot` pinned to `0.1.0` and disabled by default.
    - ✅ **`marketdata-ml:v2` live 2026-11-19**: torch 2.15.0, `huggingface_hub` 1.33.0 and the FinBERT commit pinned (all read from the v1 image); `sentiment-score.py` loads that revision. Verified on the TX2 before rollout: in-image script md5 = HEAD, and three test headlines score identically to v1 to six decimals, offline. `requirements.lock` now holds the full freeze of v2 (38 packages) for the next rebuild. The canary had nothing to score (`NO-WORK`), so the first real proof in-cluster is the next `sentiment-scorer` run.
    - ➖ "Floating CronJobs rely only on pi2's cordon": obsolete — pi2 is a planned worker since 2026-11-16 and holds the data + light images.

- [x] ✅ **Voice service token (`voice-api-token` Secret) created** (verified present in `market-data` namespace 2026-12-25; voice services also moved standalone off k3s on 2026-12-14).
- [x] ✅ 2026-11-19 **CronJob schedules are Pacific time again, explicitly.** Every `schedule:` without a `timeZone` follows the control plane's clock; since the move to the N100 (2026-11-16) that was UTC, so all 34 such jobs ran 8 h earlier than tuned. **This did damage** (it was first recorded as harmless): the price writers ran in the Asian pre-open, where Yahoo no longer serves the previous session's daily bar — Indian stock bars and ^N225/^HSI/^KS11 landed a day late, Indian scores were stamped a day behind US scores, and the scorecard recorded **0 Indian `screener_rank` snapshots on 11-16 and 11-18** (662–665 a day before; none at all on 11-17). Fix: `timeZone: America/Los_Angeles` on all 34 (the two IST jobs unchanged), enforced by `tests/test_manifest_safeguards.py` `ExplicitTimeZone`; `node-roles.md` §3 rewritten. **Applied 2026-11-19 11:48 UTC** (live: 34 × `America/Los_Angeles`, 2 × `Asia/Kolkata`) — after the 02:00–02:45 Pacific slots had aged past their `startingDeadlineSeconds`, so the nightly chain did not re-fire and `telegram-alerts` was not sent twice; no catch-up run fired at all. First proof: the 23:30 PT `stock-prices` run (07:30 UTC 11-20) must leave NSE and US with the same latest bar date, and the 02:40 PT `prediction-tracker` must snapshot ~2,000 names again.
- [x] ✅ 2026-11-19 **Scorecard gap back-filled where the data existed** (owner-approved INSERT, one transaction, only into empty `(kind, ts)`; same columns and filters as `predictions.py`, price = latest `adj_close` on or before the snapshot date): `screener_rank` @ 11-17 — 666 rows (NIFTY500 443, NIFTYMICROCAP250 222, SP400 1); `valuation_upside` @ 11-16 — 2,196 rows (the tracker did not run on the migration day). **Not recoverable: Indian `screener_rank` for 11-16 and 11-18** — no Indian scores were computed for those dates, and `stock_metrics.py` / `stock_screener.py` only compute "latest" (an as-of mode + an image cycle would be needed; judged not worth two days). 11-19 is covered by the re-run below.
- [x] ✅ 2026-11-19 **Data back-fills after the UTC-schedule days.** Asian index closes for 11-18 (re-run of `yfinance-fetcher`: ^N225, ^HSI, ^KS11 … 41 tickers on 11-18); Indian stock bars for 11-18 and 11-19 (full `stock-prices` run); price history for the four symbols that had almost none (JHX 7 bars, E2E.NS 10, LOTUSDEV.NS 10, MSGK 13 — `BACKFILL=max ONLY_MISSING=1`); then `stock-metrics` → `stock-valuation` → `stock-screener` → `stock-report` → `ml3-volatility` → `prediction-tracker` re-run so the day's Indian numbers use the filled bars. Audit of the last month: FX, flows, rates, headlines and intraday have no gaps beyond weekends and market holidays; every index gap matches a local holiday. Verified in the DB afterwards: NSE bars 743 on each of 11-17/18/19 (was 11 on 11-18), US 1,490 on 11-18; E2E.NS 1,790 bars back to 2018, JHX 5,991 (2001), MSGK 2,808 (2015), LOTUSDEV.NS 317; Indian scores 743 @ 11-19; `screener_rank` snapshot @ 11-19 = 665 Indian names; 6,715 volatility forecasts. One chunk of 24 symbols (SAIL.NS … SHAKTIPUMP.NS) was throttled by Yahoo in the full run and re-fetched separately (23 ok). Until the first Pacific-time cycle (02:15 PT 11-20) the latest score date is still split: India 11-19, US 11-18. The scheduled `nse-fetcher` run at 11:15 UTC failed during the back-fill (pod gone, cause not captured); a re-run succeeded (11/11 tickers, 55 rows).
- [ ] 🟡 **NWE joins the dead-Yahoo-symbol list (2026-11-19).** Yahoo's last bar for NWE is 11-17 ("possibly delisted"); with QRVO, BLFS, LEG, HLX, CWEN-A, ACA, RAMP, INDV, LXP (ops manual §4) that is ten S&P names still `active` because the Wikipedia tables list them. They produce a WARN per run and no bars; they drop out when `universe-refresh` sees the tables change. Nothing to back-fill.
- [x] ✅ 2026-11-19 **EV-0 re-run for `industry_momentum` and `distress_score`** on the 11-04 export with the fixed code (`out/ev0/report-2026-11-19.md`; every other signal identical). **Both still FAIL §5.** Distress score: noise in all three US universes. Industry momentum now has 250–300 months of history (was 16–59) and clears the IC, net-spread and FM bars on NIFTY500 (t 3.2) and NIFTYMICROCAP250 (t 4.6), but is negative in the S&P 500 (t −1.7), so it fails the same-sign rule. Written up in the evidence roadmap §5d. No score changed.
- [x] ✅ 2026-11-19 **Whisper model cached on the node** — hostPath `/var/lib/voice/faster-whisper` on orin1 mounted at `/root/.cache/faster-whisper`; applied, model present on disk, transcription re-verified.
- [x] ✅ 2026-11-26 **Eight CronJob runs failed 2026-11-17 22:30Z → 11-18 03:00Z — no gap left.** Per-day row counts for 11-16…11-19 are in line with the neighbouring days in `index_prices` (42), `fx_rates` (212), `bond_yields` (11), `stock_prices` (2,235), `intraday_prices` (142) and `raw_headlines` (137); the 11-19 back-fills covered the rest. Cause never proven (pods gone; the window starts minutes after the `/tmp` tarball copies below).
- [x] ✅ 2026-11-19 **`/tmp` on pi1/pi2/pi3 was 100 % full** with a truncated `marketdata-data-v9.tar` (copied 2026-11-17 22:22–22:37Z; `/tmp` is a 453 MB RAM tmpfs, the tar is ~475 MB). It held ~450 MB of RAM on each 905 MB Pi and broke `kubectl exec` on pi1. Removed on all three (v9 is imported on each node and archived on the TX2 with its checksum). Rule added to the ops manual §6 and the deployment guide: stage tarballs in the home directory.
- [x] ✅ 2026-11-19 **`.hosts.env` Orin addresses are current** — `ORIN1_IP`/`ORIN2_IP` equal the nodes' IPv4 InternalIP. (A node reports IPv4 and IPv6 together in `.status.addresses`; take the IPv4 when scripting against it.)
- [x] ✅ 2026-11-24 **Stale-feed false alarm fixed — `pipeline-health` rescheduled after same-day feeders.** Root cause: `pipeline-health` ran at 01:45 PST, before `stock-screener` (02:15 PST) and `nse-fetcher` (11:15 PST) wrote Monday's bars, so Friday data (>96 h old) flagged `nse_indices` and `stock_scores` as `fresh=false`. Data was never stale — both feeds had Nov 23 bars. Fix: `pipeline-health` schedule `45 1 * * *` → `0 13 * * *` PST (after nse-fetcher 11:15), `ml1-anomalies` `0 2 * * *` → `0 14 * * *` PST (after pipeline-health; it reads the heartbeat). Applied to live CronJobs via `kubectl apply`; verified `HEALTH-OK fresh=16/16`, stale count = 0. Docs updated: ops manual §3 schedule table, schema-configmap heartbeat comment, telegram cronjob header.

- [x] ✅ **Open Data & Accounting Enhancements (`DG-20`, `EV-19`, `EV-20`):** EV-19/EV-20 ✅ tested (FAIL); DG-20 **data half ✅ + net-debt bridge ✅** (2026-12-13). ADR 0026/0030 amended: `epv`, `damodaran_fcff`, `ev_ebitda_peer`, `owner_earnings` now net debt (`max(total_debt − cash_and_equivalents, 0)`); dispersion stats (IQR/MAD/min/max) stored per row; per-method audit table `stock_valuation_methods` (schema key 28); minimum 3 core methods for fair_value; Lynch PEG NULL when growth ≤ 0; Easton MPEG labelled as approximation; per-market ERP (US 4.5% / IN 5.5%) and terminal growth (US 2.5% / IN 4.0%); hard constraints r > g_T and WACC > g_T; valuation-watch alert adds ≥ 2 method families + ≤ 50% dispersion guards. Commit 7206beb on feat/telegram-v4-market-views.
  1. ✅ data half 2026-11-12: `cash_and_equivalents` added to `EDGAR_MAP` + `YF_MAP` in `stock_fundamentals.py` (`marketdata-data:v6`; fills on the Saturday `stock-fundamentals` run). NSE results filings carry no balance sheet, so India cash comes from the yfinance leg only. 🤔 **Owner:** switching `epv`/`damodaran_fcff`/`ev_ebitda_peer`/`owner_earnings` to net debt reverses ADR 0026/0030's deliberate no-cash-credit stance — needs an ADR amendment, not done. **Cash & Short-Term Investments (`cash_and_equivalents`, `DG-20`):** Add `CashAndCashEquivalentsAtCarryingValue` / `CashCashEquivalentsAndShortTermInvestments` to `EDGAR_MAP` in `stock_fundamentals.py` and `nse_fundamentals.py` if exact `net_debt = total_debt - cash` is desired for `ev_ebitda_peer`, `damodaran_fcff`, `epv`, and `owner_earnings` (currently uses gross `total_debt` without cash credit by design per ADR 0026 / ADR 0030).
  2. **Post-Earnings-Announcement Drift (`EV-19` PEAD / SUE):** Compute standardized quarterly EPS surprise (`SUE = (EPS_q - EPS_{q-4}) / sigma`) on the filing date using `earnings_calendar` (Schema 19) + quarterly `financial_facts` (`duration_days BETWEEN 75 AND 105`), and test against `ev0.py` §5 acceptance rules. ✅ **Tested 2026-11-12** (`ev0.py export-pit`/`run-pit`, roadmap §5c): **FAIL §5** — SP500 IC 0.007 (t 1.0), NIFTY500 0.028 (t 2.7, biased universe); event date = `filed` (earnings_calendar has no history). Re-run NIFTY after EV-1 India.
  3. **Point-in-Time Fundamental Panel Backtest (`EV-20`):** Reconstruct historical Value and Quality factor sleeves at each month-end from first-filed `financial_facts` in `ops-tools/ev0.py` to test fundamental sleeves with the same Newey-West / Fama-MacBeth rigor as price signals. ✅ **Tested 2026-11-12** (roadmap §5c): **FAIL §5** — SP500 value IC 0.004 (t 0.4), quality 0.006 (t 0.7); best component FCF yield t 1.8. India sleeves partial (NSE feed has no balance sheet). Composite unchanged.
- [x] ✅ 2026-11-19 **marketview v15 — `/ideas` entry signals LIVE on pi1** (marketview `e2def23`, branch
  `feat/ideas-entry-signals` — not yet merged/pushed). New `/ideas` page + `/api/ideas` + dossier entry-signal card: rule-based
  Buy / Hold / Sell from value / quality / timing pillars (`app/signals.py`, one read-only `SQLS["ideas"]` query per universe).
  Canaried: `/ping`, chart.js checksum, `/api/price`, `/api/ideas` ×5 universes (2.5–3.6 s), `/ideas`, `/stock/AAPL`, bad symbol 404;
  pod 73Mi/192Mi. Design + plan: marketview `docs/IDEAS-ENTRY-SIGNALS.md`.
- [x] ✅ 2026-11-19 **marketview v16 LIVE on pi1** (marketview `96ae712`, same branch): pool of 3 read-only DB connections (was one
  shared connection) + 10-minute per-universe cache of the `/api/ideas` payload (bounded: 5 entries × ~0.7 MB). `/api/ideas` 2.3–3.5 s
  cold → 0.4–1.3 s warm on pi1; pod 72Mi/192Mi; all canaries + browser check green. Rollback = v15 or v14 (both still imported).
- [x] ✅ **marketview Kronos prediction overlay** (`feat/kronos-overlay`): new `/api/kronos/{symbol}` endpoint calls the Kronos inference
  service (`minipc:8081`, overridable via `KRONOS_HOST`/`KRONOS_PORT`, no IP in tracked files), converts `s1_logits`/`s2_logits` to a short
  predicted price path, and overlays it (dashed, anchored to today's price) on the dossier price chart behind a toggle. Stdlib `urllib`
  only (no new deps, 192 MiB ceiling); hermetic tests added. Degrades gracefully if the service is down. Rides the next marketview
  image cycle (tag bump → v17, no-registry §6 cycle).
- [x] ✅ 2026-12-26 **marketview `/ideas` cleanup & Phase 2 LIVE (`data:v20`):** (1) recorded the explicit `Buy / Hold / Sell` exception in `../marketview/AGENTS.md` rule 7 + `docs/IDEAS-ENTRY-SIGNALS.md`; (2) confirmed `feat/ideas-entry-signals` + `feat/kronos-overlay` merged into `master` (`93d7e83` pushed to `origin/master`, merged local branches deleted); (3) deployed Phase 2 `entry_signal` scorecard snapshots (`entry_signal.py` + `predictions.py` in `local/marketdata-data:v20` on `pi1`/`pi2`/`pi3`, parity-tested against `../marketview/app/signals.py`); live canary wrote 2,117 `entry_signal` rows/day across 5 universes (2026-12-20..25; 194 BUY / 1,706 HOLD / 217 SELL on 2026-12-25).
- [ ] 🔑 **OWNER-RUN: tailnet exposure of marketview + Grafana** (feature wave #3, ADR 0028 §6 — the
  agent permission system refuses to widen network exposure, by design). pi1 is on the tailnet.
  From the workstation (resolves the ClusterIPs, then configures serve on pi1 over ssh):
  ```bash
  export KUBECONFIG=~/.kube/pi-cluster.yaml
  MV=$(kubectl -n market-data get svc marketview -o jsonpath='{.spec.clusterIP}')
  GF=$(kubectl -n market-data get svc grafana    -o jsonpath='{.spec.clusterIP}')
  ssh pi1@pi1 "sudo tailscale serve --bg --https=443  http://$MV:8080 && \
               sudo tailscale serve --bg --https=8443 http://$GF:3000"
  ```
  Then `https://pi1.<tailnet>.ts.net/` (marketview) and `:8443` (Grafana) from any tailnet device.
  If `serve` asks for HTTPS certs, enable MagicDNS + HTTPS in the Tailscale admin console first.
  ClusterIPs survive pod restarts but not Service recreation — re-run the block if a svc is ever
  recreated (`tailscale serve status` shows the config; `tailscale serve reset` clears it).
- [x] ✅ 2026-11-13 **orin2 in service** — owner supplied its sudo password (kept out of every file; `runcmd.py` via the
  `SSH_PASS` override). Imported `marketdata-data:v7` + `marketdata-light:v1` (the only images unpinned jobs use;
  label `hardware=orin-gpu` keeps the `hardware=gpu` jobs off it), uncordoned, and canaried `fx-fetcher` + `factors-fetcher`
  pinned to orin2 (10/10 pairs; FACTORS-OK 7,681 rows). **Every future data/light image cycle must import on orin2 too**
  (its host key is pinned in `.ssh_known_hosts`; no `.hosts.env` alias and no `_creds.py` password slot yet — add an
  `ORIN2_IP` alias + host-aware password like TX2's when convenient). orin1 stays STT/TTS-only (tainted).
  **2026-11-15 update (historical):** orin2 briefly ran floating CronJobs but this was reversed — both Orins are now
  tainted `gpu=orin:NoSchedule` (GPU-only), so **no market-data CronJobs run on orin1 or orin2**. Image obligation is
  **pi1 + pi2 + pi3** (verified live 2026-12-13). orin2 holds `marketdata-data:v8` but runs zero user workloads —
  device plugin only. **Orin2 holds NO market data and is not a SPOF:** no PVC or hostPath mount on either Orin node;
  all images exist on pi1/pi3 as fallback; jobs write only to TimescaleDB on tx2. The real gap is *observability* —
  orin2 isn't pinged by
  nodewatch, has no node-stats logger, no SSH alias.

- [x] ✅ ~~**TX2 SSH credential is stale (found 2026-11-15).**~~ **Corrected 2026-11-15 (later): not a credential problem.** The failing call used `ahytx2-desktop` (the TX2's hostname) as the SSH *user*; the user is `ahytx2`. `python3 ops-tools/runcmd.py tx2 ahytx2 …` works, and so does `sudo` with `TX2_PASS`. **TX2 §2 fixed-config re-verified 2026-12-13** — all checks pass: agent flags (`--disable-apiserver-lb --kubelet-arg=fail-cgroupv1=false --node-ip --kubelet-arg=cgroup-driver=cgroupfs`), Docker data-root on SSD (`/mnt/tx2-ssd/docker`), SSD bind mounts for PGDATA + containerd (`x-systemd.requires-mounts-for=/mnt/tx2-ssd`), containerd nvidia fragment (`SystemdCgroup = false` for both runtimes), iptables wrappers present, k3s pinned v1.35.3+k3s1, node labels/taints correct (`hardware=gpu`, `gpu=true:NoSchedule`). Original (wrong) entry: `python3 ops-tools/runcmd.py tx2 ahytx2-desktop '...'`
  returns `CONNECT FAIL … Authentication failed.` from this workstation. The TX2 itself is **healthy**
  (`timescaledb-0` Running, `llm-gateway` Running, `sentiment-scorer`/`headline-ner` Succeeded, 16/16 heartbeat feeds
  fresh).

- [x] ✅ 2026-11-19 **Orin nodes are monitored** (was: unmonitored, found 2026-11-15). (a) `nodewatch.sh` now watches `orin1` and `orin2` (keys `ORIN1_IP`/`ORIN2_IP` are required — a missing address is exit 2, not a silent gap); installed on pi0 with `/etc/nodewatch.hosts` extended (previous files kept as `*.bak-20261119`), dry run and the next scheduled run both `down=[none]`, md5 = repo. (b) `node-stats-log.sh` + root cron `*/5` + logrotate installed on both Orins, first samples written; `collect-node-stats.sh` pulls them over `scp`. (c) No `_creds.py` slot: the Orins use key auth and `sudo -n`, so `ssh orin1` / `ssh orin2` is the supported path. (`tests/test-nodewatch.sh`, 14 checks.)

- [x] ✅ 2026-11-26 (rule now step 0 of the ops manual §7 checklist; `NTPSynchronized=yes` today) **Admin-workstation clock skew (observed 2026-11-15).** The workstation clock was ~10 h 50 m behind UTC at the
  start of the session and self-corrected mid-session (NTP sync). While skewed, `kubectl get` relative columns
  ("LAST SCHEDULE 94m") and any freshness maths computed against the workstation clock are **wrong by that offset**.
  Always compute freshness against the **cluster/DB** clock (`kubectl` timestamps, `pipeline_heartbeat.last_check`),
  never against the local workstation clock. Worth a `timedatectl show -p NTPSynchronized` sanity check at the start
  of a health run.

- [x] ✅ 2026-11-26 (owner: "complete all" — fixed with an explicit `NON_SECRET_KEYS = {"LLM_PROVIDER"}` list in the hook: that one value is no longer matched, every other entry stays a strong secret; 2 new hook tests, 21 total) **Pre-commit guard false-positives on the LLM provider name (found 2026-11-15).** `LLM_PROVIDER` in the
  gitignored `.secrets.env` is a **vendor identifier, not a credential**, but the guard treats every non-`WEAK_KEYS`
  entry as a strong secret — so **any newly added line containing that literal is blocked**, even in documentation
  ("the NVIDIA device plugin", the GPU resource key, the GPU RuntimeClass). The 2026-11-15 doc refresh had to reword
  around it. Fix options: move `LLM_PROVIDER` next to `PI_PASS`/`TX2_PASS` in `WEAK_KEYS` (match only in credential
  context), or give the guard an explicit "non-secret identifier" list. The guard was **not** weakened in the doc pass
  — this needs an owner decision.

- [x] ✅ 2026-11-13 (corporate-actions pass COMPLETE: `ACTIONS-BACKFILL-OK ok=1140 warn=0 … adj_rows=245`, `job_state` cursor NULL — every adj_close now CA-verified) **Universe expansion (ADR 0029): S&P 1500 + Nifty Total Market = 2,251
  names** (`screener:v25`, `yfinance-fetcher:v6` with ^SP400/^SP600/NIFTY_MICROCAP250.NS benchmarks,
  `telegram-digest:v27` universe aliases, `marketview:v5` benchmark map). Fill-in sequence: (1) ✅ universe-refresh → 2,251 active; (2) 🔄 corporate-actions backfill RUNNING (cursor at ABFRL.NS, all 2,248 symbols); (3) ✅ prices backfill COMPLETE 2026-10-28: 1,276/1,289 symbols, 7.2M rows, 5.56M adj_closes, 0 anomalies — ⚠ those adj_closes were computed while (2) was still running; the original ordering invariant (CA before adj_close, so it computes right) means a symbol's adj_close is only trustworthy once (2)'s cursor has passed it (the backfill runs `recompute_adj_close()` per symbol), and the full set only when (2) ends with `cursor cleared`; (4) 🔄 stock-fundamentals backfill RUNNING (cursor at AARTIPHARM.NS, all 2,251 symbols — started early 2026-10-29 ahead of the 10-31 Saturday cadence); (5) ⏳ daily chain (metrics → scores → valuations → reports → predictions) covers new universes once fundamentals land. Mark ✅ when `/screener?universe=SP600` shows ranked rows with valuations. **2026-11-12: that criterion is MET** (scored/valued vs active members: SP500 503/501 of 503, SP400 399/394 of 400, SP600 594/580 of 603, NIFTY500 495/486 of 496, MICROCAP250 248/239 of 249) — but **(2) had STALLED**: `job_state.corporate_actions_backfill` frozen at JYOTICNC.NS since 2026-10-31 (the Job died in the 11-04→11-08 image outage). Resumed 2026-11-12 ~18:50 UTC on `marketdata-data:v6` (1,140 symbols left, 4 h deadline — re-apply the single Job doc from `backfills.yaml` if it times out; it resumes from the cursor). Close this item when its log prints `cursor cleared`; until then adj_close for symbols after JYOTICNC.NS is not yet CA-verified. ⚠ Deferred into the NEXT screener/marketview image cycles: microcap benchmark → ^CRSLDX in predictions.BENCH + marketview BENCHMARK. Full-market (~8–11k) deliberately NOT planned.

  **2026-11-08 addition:** forced backfill of all active fetchers ran after image recovery (prices/funds/TA/screener/report/valuation all Completed on pi3); NSE-fundamentals and stock-fundamentals backfills skipped due to NSE rate-limiting and 2251-symbol duration — both will complete on their regular schedules. Data current through Fri 2026-11-06.
- [x] ✅ 2026-10-27 **Feature wave 1–8 deployed (ADR 0028):** prediction scorecard (schema 18,
  `prediction-tracker` 02:40 daily — first canary wrote 1,419 snapshots; outcomes from 2026-11-26),
  earnings calendar (schema 19, weekly Sunday; canary 40 symbols → 25 dates; AAPL Mon 02 Nov on the
  dossier), DQ-5 `accuracy-check` weekly (first full run **ALL CLEAN**: 983 valuation rows 0 bad
  medians/upsides, sector medians 0 off with the engine-mirrored filter, membership drift 0, FRED
  SP500 vs our ^GSPC 10/10 within 0.5%), regime traffic light (digest + /regime + marketview home),
  telegram v26 (earnings digest section + 3-day earnings gate on the valuation watch; no-send
  validated), marketview v4 (/watchlist, /scorecard, dossier badges + closest-mcap peers + earnings
  badge). 32 CronJobs; screener v24 on all 4 nodes. Stooq grew a JS challenge wall → per-stock
  second source needs a free API key (Finnhub/Tiingo) = 🤔 owner choice; FRED benchmark check live.

- [x] ✅ 2026-10-26 **Staged manifest hardening APPLIED** (owner said "deploy all"; cluster-mutation discipline,
  one change verified at a time): grafana probes live (new pod healthy, `/api/health` ok) → all 26 CronJobs
  configured (spec-only; `nse-fundamentals` suspend state preserved) → DB StatefulSet applied in the
  05:11–05:30 UTC gap between intraday and the morning fetch block (pod back in 22 s, `pg_isready` +
  bounded query verified) → netpol applied. **Netpol finding:** NOT enforced on the TX2 — L4T kernel
  `4.9.337-tegra` ships no ipset modules (kube-router hard dep); chains verified present on pi1/pi2/pi3,
  absent on TX2, and the DB is pinned to TX2, so the policy is a documented no-op for the DB until the
  kernel changes or the DB moves (header updated; cross-ns `nc` to :5432 still connects). DB guard remains
  Postgres auth + AR-8 roles. Kept applied — zero cost, activates if placement ever changes.
- [x] ✅ 2026-10-26 **Telegram v24 LIVE (§6 cycle run end-to-end):** built on TX2, tarball archived to
  `/mnt/tx2-ssd/image-tarballs/` + `SHA256SUMS.all` regenerated, imported on pi1, deployment applied WITH
  the liveness probe + **non-root securityContext (per-image canary — PASSED: uid 1000, caps dropped)**;
  bot polling (owner + 2 members), heartbeat 21 s fresh; cronjobs on v24; no-send validation job ran
  `digest.build_message()` against the live DB → `DIGEST-BUILD-OK 873 chars`. First scheduled v24
  digest/alerts: 2026-10-27 cycle — glance at `ALERTS-OK`/`DIGEST-DONE` markers.
- [x] ✅ **AR-8 completion: writer role `pipeline_rw` — DONE 2026-10-30.** Secret `pipeline-db-rw`
  created and role `pipeline_rw` granted (SELECT/INSERT/UPDATE/DELETE on all public tables +
  sequences, default privileges). Flipped the pipeline-fetcher manifests' `PGUSER: postgres` →
  `pipeline_rw` and `timescaledb-auth` → `pipeline-db-rw` (pg-backup, schema-job, restore-drill,
  statefulset stay on `postgres`). **Write path verified 2026-11-03:** INSERT/DELETE into `job_runs`
  as `pipeline_rw` succeeded (`AR-8 write path OK`). `ops-tools/workloads.py --check` passes and
  `bash tests/run-all.sh` is all green.
- [x] ✅ 2026-10-31 **TX2 image store cleaned to the consolidated set** (owner: "remove remaining old images"). Pre-AR-5 tags
  removed from TX2's docker build store one name at a time (never a prune-all): 78 `local/*` images → 3, plus 24 dangling build
  layers and the base images (`python:3.11-slim`, `python:3.12-slim`, `ghcr.io/berriai/litellm-database:main-stable`); 4 stale
  build containers removed first (they blocked the dangling rmi). 7.5 GB → 3.1 GB. Tarball archive pruned to the 6 live images
  (`marketdata-light-v1`, `marketdata-data-v1`, `marketdata-ml-v1`, `litellm-database-1.106.0`, `marketview-v12`,
  `telegram-digest-v34`) — checksums verified `OK` before deleting anything, `SHA256SUMS.all` regenerated and re-verified,
  `SHA256SUMS.pi-only-images` retired; 7.0 GB → 1.4 GB, SSD 21 % → 14 %. TX2's k3s containerd store untouched (light + ml +
  litellm + timescaledb + system images); TX2 schedules only `headline-ner` (light) and `sentiment-scorer` (ml) via the
  `gpu=true` taint, and both completed on schedule after the change. Note for the next §6 cycle: `marketdata-data:v1` and the
  litellm base must be re-pulled/rebuilt on TX2 — the tarballs are the recovery path. Detail: ops manual §6.
- [x] ✅ 2026-10-26 **SSH host keys pinned:** all 5 nodes ssh-keyscanned into gitignored `.ssh_known_hosts`
  (15 keys, 5 hosts); `_creds.host_key_policy` now RejectPolicy; runcmd verified against every node after.

> **Restored 2026-10-12:** commit `c455687` dropped the power-fix item, §2 (Security & hygiene), the `nodewatch` and
> stats-logger records from this file. They are back below (power item and `nodewatch` here, §2 before §4), brought up to date
> from `a4b9567` + the 2026-10-11/12 sessions. Check `git show a4b9567:docs/pending-tasks.md` if anything else looks missing.

- [x] ✅ 2026-10-18 **Maintenance pass (07:00–09:40 UTC) — done:** `screener:v11` (corporate_actions, see DQ-1) · `pipeline-health:v5`
  (weekend-safe stock thresholds, `rbi` feed, installs from its lock; canary `HEALTH-OK fresh=14/14`) · Grafana stale-feed exclusion removed
  (4 rules `health=ok`) · k3s control-plane backup made daily (`pull-k3s-backup.sh`, incl. tls/cred) + `pull-backups.py` daily with safe
  rotation, both via workstation cron · CI: ruff fatal set + shellcheck errors · weekly price audit (2,471 comparisons, **0 mismatches**;
  `out/price-audit-2026-10-18.csv`) · old screener v1–v9 removed on pi1/pi3 · tarball of every live image on the TX2 SSD.
- [x] ✅ 2026-10-18 **Engineering pass (plan: `engineering-plan-2026-10-18.md`; decisions ADR 0014–0020), 09:50–13:10 UTC:** AR-4 DB Guaranteed QoS + probe (17 s
  downtime) · **chunk merge** (stock_prices 3,382 → 107, index_prices 300 → 84 chunks, rows identical, after a verified pre-merge dump;
  per-symbol query planning 34 s → 34 ms — the reason v12's first canary was 2× slower) · `screener:v12`/`v13` (DQ-1 done, DQ-2 done +
  flipped live, G-2a, price anomalies) · corporate-actions + fundamentals full backfills · EV-0 built and run · AR-8 reader roles · news
  unique constraints · manifest-safeguard CI test · dedup retired · UPS decided not needed. Details in each item below.
- [x] ✅ 2026-10-18 **INCIDENT (self-inflicted, recovered, no job failed): image wipe by `crictl rmi --prune`.** While pruning old screener tags,
  `crictl rmi --prune` removed every image not used by a running container — all `local/*` on pi3 and 6 on pi1 (fdi-watch, fiidii, fx, nse,
  rbi, yfinance); a timeout stopped it on pi1. ~09:00–09:27 UTC: pi3 cordoned within a minute (stock-metrics/screener/intraday ran on pi1),
  images restored from TX2 tarballs + `ctr images export` on pi1 and pi2 (load peaked 6.9 → cooled), checksums at every hop, pinned test pods on
  pi3, uncordoned; every Job in the window Succeeded. Rule added to ops manual §8 ("NEVER `crictl rmi --prune`"). **Also during recovery a
  `pgrep -af` on pi2 printed the expanded `@@PW@@` (the Pi sudo password) into the session transcript** — owner informed; whether to rotate is the
  owner's call. Lesson recorded in the same §8 entry.
- [x] ✅ 2026-10-18 **Power resilience — DECIDED: no UPS** (ADR 0019) (owner). Accepted: a mains loss takes every node and the pi0 watcher down together;
  recovery is automatic (verified on the 10-18 outage). Not to be re-proposed.
- [x] ✅ 2026-10-18 **Cluster dedup — RETIRED, not redesigned** (owner delegated the call). Measured: 1–2 GB of user data per Pi on 229 GB SSDs,
  TX2 SSD 12 % used — nothing to deduplicate; the design targeted non-existent drives. Note: `piCluster/cluster/RETIRED.md`.
- [ ] 🤔 **pi2 heat (owner, hardware):** soft-temp flag (`0x80000`/`0x80008`) recurs, max 69.3 °C in the 10-18 review — heatsink/airflow.
  2026-10-20 window: pi1 (66.6 °C) and pi3 (73.1 °C) also hit the soft-temp WARN — consider airflow for all three workers.
  **2026-10-20: owner removed pi2's case** (airflow fix). Baseline right after, 04:34 UTC: **51.5 °C**, `0x0`, load 0.6 (near-idle — the
  test is whether the soft-temp flag stays away under load; read the next power-review WARN column before calling it fixed).
  Also: **pi2 rebooted again ~2026-10-20 01:56 UTC**, cause unknown (0 undervolt events; that boot left no journal).
  ✅ 2026-10-20 **persistent journald now ON for pi1 + pi2** (owner-approved; 200M cap; RPi OS gotcha + rollback in ops manual §8) —
  the NEXT unexplained hang/reboot is diagnosable: read `journalctl -b -1 -e` on the affected node.
- [x] ✅ 2026-10-19 **pi2 old images: MOOT** — verified with `ctr images ls`: pi2 holds no `local/*` images at all (and
  212 G free). The old tracker note (screener v1–v8, health v1–v4, …) is stale; pi2 runs worker pods only (control plane moved to minipc/N100 on 2026-11-16).
  (Its disk is
  4 % used, so no pressure; if ever pruned, remove named tags one by one (ops manual §8), in a quiet window, never `--prune`. Note: pi2's copies were the
  only remaining source for fdi-watch/fiidii/fx/rbi during the incident. ✅ 2026-10-18: **every one of the 16 live images now has a tarball on the
  TX2 SSD** (`/mnt/tx2-ssd/image-tarballs/` + `/mnt/tx2-ssd/sentiment-fetcher-v1.tar.gz`; checksums in `SHA256SUMS.all`) — the 9 that existed only on
  Pis were exported from pi3 and verified, plus telegram-digest:v8 and headline-ner:v3. Keep this true at every rebuild (§6).
- [x] ✅ 2026-10-14 **Fix the Pi power supplies — hardware fix COMPLETE** (owner: all Pis moved to separate power
  ~2026-10-12 02:30 UTC; before that pi1/pi2/pi3 shared one multiport block; pi1 given its own supply 2026-10-14).
  **The physical item is closed** — no swap test is needed any more. The 24 h acceptance on pi1 is still open below.
  - [x] ✅ 2026-10-20 **pi1 acceptance PASSED — power item CLOSED** (final verdict sub-bullet below). History: the 24 h rule run 2026-10-13 03:51 UTC was a FAIL on the old supply (4 live
    `0x50005` samples, 36 `dmesg` events — see below). New trial on the new supply:
    `bash ops-tools/power-review.sh --since 2026-10-14T05:39:00Z`, **verdict due ≥ 2026-10-15 05:40 UTC**, needs real
    load (let the CronJobs run). **Read 2026-10-14 06:49 UTC (70 min, all four nodes PASS):** pi1 `0x0` throughout,
    0 live hits, max 50.5 °C, load 1.17, **0 `dmesg` undervoltage events since boot** (pi0/pi2/pi3 also 0). pi2 WARN
    on heat only (`0x80008`, 60.1 °C). Positive, but 70 min is not the verdict.
  - **pi1 hang + new supply, 2026-10-14:** pi1 hung ~02:02 UTC (last stats row 02:00 UTC at `0x50000`, load 0.3; no ping/SSH, kubelet silent; the
    telegram-bot pod sat Pending ~3.5 h, nothing else affected). Owner power-cycled it and reports **pi1 now has its own supply** (exact swap time
    and whether the cable changed: not recorded — owner to confirm). Up since 05:39 UTC: `0x0`, 0 `dmesg` undervoltage events, load ~0.4 (06:11 UTC —
    idle, proves nothing). **New 24 h trial for pi1: `bash ops-tools/power-review.sh --since 2026-10-14T05:39:00Z`, due ≥ 2026-10-15 05:40 UTC** —
    needs real load (let the CronJobs run; a bulk import to pi1 is a fair stress test only once a day of clean idle exists). pi0/pi2/pi3 keep their 10-13 PASS.
    pi2 also rebooted ~02:01 UTC 10-14 (up 3.6 h at 05:35 UTC; `0x80000` heat flag only, 0 undervolt events). **Correlation found 2026-10-14 (stats CSVs):** pi1's last sample is 02:00 UTC and pi2's first
    post-boot sample is 02:05 (uptime 202 s, load 3.1) — pi1 and pi2 failed within minutes of each other while pi0 and pi3 logged normally through it. Pre-10-12 those two shared a supply block, so a common
    cause (shared mains strip/outlet, or pi2's restart load hitting pi1) is plausible but **unproven**; the cause of pi2's reboot is not recoverable — it has **no persistent journal** (`journalctl --list-boots` shows only the current boot).
    Proposal (not applied, owner's call): enable persistent journald on pi1/pi2 so the next hang leaves a trace. Also: the 10-14 02:00 pi1/pi2 loss did not trigger a `nodewatch` alert in anything I read — check `/var/tmp/nodewatch.log` history/cron on pi0 (it is overwritten each run, so only the latest state is visible).
  - **pi1 import stress test, 2026-10-14 06:19–06:21 UTC (new supply, ~40 min after boot):** the 116 MB `screener:v10` tarball push + `ctr import`
    (68 s, load peaked 2.78 — the same burst that gave pi1 `0x50005` on 10-12) sampled every 4 s: **`0x0` throughout, 0 `dmesg` undervoltage events**; a yfinance canary pod on pi1 afterwards also left `0x0`/0 events.
    First strong positive sign for the new supply — still not the verdict (needs the 24 h window above, incl. a quiet stretch and the nightly CronJobs).
  - **Power review re-run 2026-10-18 06:44 UTC (`--since 2026-10-14T05:39:00Z`, ~1,160 samples/node):** pi0 PASS · pi2 PASS (heat WARN, 69.3 °C)
    · **pi1 FAIL and pi3 FAIL on the gap rule only — 0 live hits each, `0x0` throughout.** Cause of the gap, verified 2026-10-18: a **site-wide power
    event ~05:55–06:20 UTC 10-18** — ALL five machines rebooted (`uptime -s`: pi0 06:02, pi2 06:03, pi1 + pi3 together 06:17, TX2 at the same
    time; pi0 is on its own supply, so this was mains/strip, not a Pi PSU). Since boot: `dmesg` undervoltage = **0 on every Pi**. pi1 + pi3 came
    back ~15 min after pi0/pi2 (same minute as each other). **Owner confirmed 2026-10-18: a mains power loss.** `nodewatch` could not alert:
    pi0 went down too (AR-12's single-watcher gap, now observed). **pi1 under load on the new supply: 0 live hits in ~1,160 samples (10-14→10-18)
    and 25/25 `0x0` during the 2026-10-18 v11 import** — the supply fix looks good. Formal clean window: `power-review.sh --since
    2026-10-18T06:20:00Z` — PASS at 07:14 UTC (all four); **verdict due ≥ 2026-10-19 06:20 UTC.** Note: the tool reads only the current
    `stats.csv`, so a weekly logrotate (pi3 rotated at 07:00 UTC 10-18) shortens its view — check sample counts when reading a verdict.
  - **FINAL VERDICT 2026-10-20 04:12 UTC (`power-review.sh --since 2026-10-18T06:20:00Z`, ~46 h, 532–542 samples/node): pi0 · pi1 · pi2 · pi3 all
    PASS — acceptance passed, the power item is CLOSED.** 0 live hits on every node, last hex `0x0` everywhere; `dmesg` undervoltage since boot
    0 / 0 / 0 / 0 (pi1 under the full nightly CronJob load for the whole window). Heat WARNs only (pi1 66.6 °C, pi2 62.8 °C, pi3 73.1 °C max) —
    heat stays open as its own item above. Verdict recorded in ops manual §8. **New finding: pi2 rebooted again ~2026-10-20 01:56 UTC** (`uptime -s`
    2026-10-19 18:56 local), cause unknown and unrecoverable (no persistent journal — the journald proposal is still open, owner's call); healthy
    since (load 0.9, `0x0`, Ready).
  - **Evidence (2026-10-10/11):** pi2 live undervolt+throttle (`0xd0005`, 62 °C) and wedged ~16 h. A 5 V 2 A adapter still gave
    9 `Undervoltage detected` events in 5.5 min at near-idle load. pi1/pi2/pi3 dropped off together while pi0 stayed up; pi2 and
    pi3 logged events within ~0.5 s of each other; pi3 went from clean to ~80–110 events/h from ~11:40 UTC 10-11 (1,364 by
    20:16 UTC) then the counter stopped rising (cause never established). The shared charger is a single point of failure.
  - **Baseline after the rewire (2026-10-12 02:59 UTC, all four Pis up, nodes Ready):** pi0 `0x0`, 0 events · pi1 `0x50000`,
    1 event (power-on transient, none live) · pi2 `0x80000`, 0 events (58 °C; soft-temp flag since boot only; 246 MB avail) ·
    pi3 `0x0`, 0 events. **Since then:** pi1 logged undervolt events during bulk image imports (2 for the telegram v7 import, 3 for
    the screener v9 import; node stayed Ready) — it was sensitive to heavy SSD/IO bursts **on the old supply**.
    **The "no bulk transfers to pi1" restriction is lifted on the new supply** (the 116 MB `screener:v10` push + 68 s import on
    2026-10-14 was clean, `0x0`/0 events) — I would still keep it until the 24 h acceptance lands.
  - **pi3 under the load that wedged it before (2026-10-12 08:30–08:36 UTC):** the first *scheduled* run of the fixed `pg-backup`
    (`BACKUP-OK marketdata-2026-10-12.dump size=171766332 entries=15102`, `.sha256` sidecar, 6 min) wrote ~170 MB to pi3's SSD and
    pi3 stayed `0x0` with 0 undervoltage events. On 10-11 the same write coincided with pi3 dropping off the network on the shared charger.
  - **Review = pass/fail:** run **`bash ops-tools/power-review.sh`** (new 2026-10-12; pulls the CSVs and applies the rule: no live
    `throttle_hex` bit `0x1/0x2/0x4`, no new since-boot undervolt bit, no sample gap > 15 min; heat is a WARN, not a power fail;
    exit 0 = PASS). Also compare `dmesg | grep -ci undervoltage` with the baseline. The CronJobs are already running
    (re-activated 10-12), so this is under real load. Record the verdict per node here and in ops manual §8.
  - **Re-check 2026-10-12 08:41 UTC (`power-review.sh`, 69 samples/node): pi0 PASS · pi2 PASS · pi3 PASS · pi1 FAIL (same 2 samples; exit 1).**
    Per-Pi `dmesg` undervoltage count since boot: **pi1 = 25** (up ~5.7 h; baseline 1 at 02:59; first 02:56 UTC power-on, last stamped 01:22
    host-local ≈ 08:22 UTC if PDT — not verified), **pi0/pi2/pi3 = 0**. Live `get_throttled`: pi0 `0x0`, pi1 `0x50000`, pi2 `0x80000`, pi3 `0x0`;
    pi1 load 0.24 at that moment, so its events are not only the import bursts. The remaining ~18 h of the window cannot rescue pi1
    (the rule fails on any live hit); the physical swap test does not need to wait for 02:59 UTC.
  - **FINAL 24 h REVIEW, 2026-10-12 02:59 → 10-13 03:51 UTC (299 samples/node, no gaps, no node wedged or rebooted): pi0 PASS · pi2 PASS · pi3 PASS · pi1 FAIL — acceptance NOT passed.**
    pi1: 4 live `0x50005` samples (04:35, 04:50, 09:10 UTC on 10-12; **03:10 UTC on 10-13, at load 0.58**) and **36** `dmesg` undervoltage events since boot (pi0/pi2/pi3: **0** each; pi2 max 56 °C, 2.19 load;
    pi3 max load 1.83 incl. the 170 MB backup writes). The dedicated supplies fixed pi0/pi2/pi3; pi1 is the open hardware item. Next = physical: swap pi1's PSU + cable (spare set), re-run
    `bash ops-tools/power-review.sh --since <swap time>` for another 24 h. (The 10-13 pre-migration backup and the DQ-4 rewrite ran on TX2/pi3, not pi1.)
  - **Update 09:46 UTC (82 samples/node): pi0/pi2/pi3 still PASS (pi3 max load 1.83, 0 events); pi1 FAIL with a third live sample `0x50005` at 09:10 UTC —
    at load 0.41, no image transfer running** — and 27 `dmesg` events (was 25 at 08:41). pi1 undervolts at near-idle, so this is its supply/cable
    (or the board), not workload: do the swap test now (spare PSU + cable first). `collect-node-stats.sh` no longer errors (`tail -1` on several files).
  - **Early read, 2026-10-12 02:59 → 08:25 UTC (5.4 h, 65 samples/node):** **pi0 PASS** (max 36 °C), **pi2 PASS** (max load 1.74,
    56 °C, 0 live hits), **pi3 PASS** (0 live hits) — but **pi1 FAIL: 2 samples read `0x50005` (undervolt + throttle live) at 04:35 and
    04:50 UTC**, during the screener-v9 and telegram-v7 image imports (CPU 58–73 %, load 3.35). So pi1 still undervolts under a burst
    **even on its own supply** → suspect pi1's supply or cable specifically (the earlier rewire fixed pi2/pi3/pi0, not pi1). Next:
    the swap-test ladder on pi1 (spare PSU+cable first; skill `node-power-health` §4) — physical, owner. Until then treat pi1 as
    the fragile worker: no bulk imports to it, and note that the daily floating jobs now mostly land on pi1.
  - **Open questions for the owner:** is each Pi's supply truly dedicated (rating, cable length/gauge)? what changed ~11:40 UTC
    10-11 when pi3's events started and later stopped?
  - **Buy/do (if any Pi still faults):** 5.1 V / 3 A supplies + short (≤ 0.5 m), thick (≥ 20 AWG) micro-USB cables for
    **pi2 first, then pi1, then pi0**; keep **one spare** supply+cable set for swap tests. Power pi2's SSD **separately from the
    Pi's 5 V rail** (it is the BOOT drive — keep its data path direct): a powered enclosure or a separate-power Y-cable. A hub in
    the boot path is **unverified on Pi 3 / 3B+** — test on pi3 or a spare first, never first on pi2. Optional: an inline USB power meter.
  - **Method:** the identity-free swap-test ladder (skill `node-power-health` §4): PSU+cable first, then USB-SATA adapter,
    board last. **Never swap boot SSDs between nodes** (hostname, static IP, k3s certs and cluster state travel with the disk).
    *No longer needed for pi1 — the supply is replaced; kept as the ladder for a future fault.*
  - **Open (heat, not power):** pi2 touched the 60 °C soft-temp limit right after boot (`0x80008` live at 02:44 UTC, gone by
    02:52). If it recurs once the node is calm, it needs a heatsink/airflow.
  - **Later (decision, not part of this fix):** one shared regulated 5 V rail with fused branches — architecture review AR-10;
    needs an enclosed supply and careful mains-side wiring. Detail: `architecture-review-2026-10-10.md` AR-10; skill
    `node-power-health`; ADR 0011.
- [x] ✅ 2026-10-14 **Work held back by pi1 — done (06:15–06:40 UTC):**
  - **`screener:v10` built and deployed** (the "image rebuild/import" backlog; imports to pi1 had been avoided since the 10-12 undervolt events). Built on TX2 (55 s); scripts + Dockerfile
    + lock verified byte-identical to the repo (per-file sha256 inside the image); `pip freeze` identical to v9 (only `stock_prices.py` changed); tarball sha256 `cb24473f…` checked at each hop;
    imported on **pi3 (62 s)** then **pi1 (68 s, `0x0` throughout — see the power item)**; live diff of `stock-screener/cronjobs.yaml` = exactly 6 image lines, applied, live spec re-read = v10 on all six.
    `backfills.yaml` bumped too (not applied — Jobs). The Dockerfile now `pip install -r requirements.lock` (AR-5 step 2 for this image).
  - **DQ-1 code half — split detection (done):** `stock_prices.py` pulls `actions=True`; a non-zero `Stock Splits` in the 5-day window re-fetches and rewrites that symbol's full history (idempotent
    DELETE+INSERT; cap 25 symbols/run). New `trade_ts()` stamps `00:00 UTC` on the trade date on **every** write path — the `BACKFILL=max` path used `Ticker.history()` (tz-aware local midnights) and would have
    reintroduced DQ-4 (ADR 0013); now closed. `tests/test_stock_prices.py` (10 tests, mutation-checked, in CI). **Canary on pi1** (forced resync of CTVA + TCS.NS against the live DB): `SPLIT-RESYNC` ×2,
    `PRICES-OK … splits_resynced=2`; CTVA 1856→1857 rows, TCS.NS 6004→6005 (just the new day), 0 non-midnight rows, 0 duplicate trade days, CTVA max close still 14.45. **First scheduled v10 run (stock-prices 06:30 UTC, on pi1): `PRICES-OK mode=daily fetched=997 warn=1 rows=4793 splits_resynced=0` in 8 m 43 s (the 1 warn = the known dead `DUMMYHEG.NS`); 10-12/10-13 = 998 rows each, 0 non-midnight rows, 0 duplicate (symbol, ts) in the last 10 days; pi1 `0x0`, 0 undervolt events after it.** **Not yet exercised on a real split** — the first one
    in the universe is the live proof. **Still open for DQ-1:** `adj_close` + `corporate_actions` table (additive schema, needs a migration), dividends/total return.
  - **Missed `telegram-digest` refired:** the 08:00 IST run (02:30 UTC) failed while pi1 was down; re-run from the CronJob 06:23 UTC → `DIGEST-DONE recipients=3 rc=0` (delivered ~4 h late). The 02:45 alerts run is not due until later today.
  - **Not done, on purpose:** the other "natural rebuild" items (news `DEFAULT_FEEDS`, heartbeat v2, lock files for the other 15 images) — each is a separate image and a separate pi1 import; batch them with the next change to that image rather than rebuilding working fetchers.
- [x] ✅ 2026-10-13 **Fix pass (03:50–04:55 UTC):** final power review (pi1 FAIL — see the power item); **DQ-4 repaired** and **CTVA (DQ-1) repaired** on the live DB (see §1 "Data correctness"); new tools
  `ops-tools/audit-price-adjustments.py` and `ops-tools/sql/2026-10-13-stock-prices-normalise-ts.sql`; stale-feed alert no longer counts `stock_fundamentals` until 10-18; overnight health re-verified (all
  23 CronJobs active; nse-fetcher 18:15, rbi 14:00, fiidii 21:00, telegram-digest 02:30 (`DIGEST-DONE recipients=3`) all Completed; the 10-12 Nifty close replaced the intraday bar). Left alone on purpose:
  anything needing an image rebuild/import (pi1 is still the undervolting node), the physical/owner items, and the large roadmap work.
- [x] ✅ 2026-10-12 **Maintenance pass (09:00–09:50 UTC) — what was verified, changed, found:**
  - **First scheduled runs verified:** `stock-metrics` 09:00 Completed (3 m 27 s) · `stock-screener` 09:15 `SCREENER-OK scored=997 eligible=884 shortlisted=50`
    (on pi3; no duplicate score rows; `stock_scores` now 10-12) · `stock-report` 09:30 `REPORT-OK reports=50 digest=yes` · **`telegram-alerts` 09:45 — its first
    ever scheduled run — `ALERTS-OK 3 message(s) for 3 user(s) rc=0`** (owner + both member rows incl. the group chat: multi-user fan-out works). `pipeline-health`
    08:45 Completed; `pg-backup` 08:30 Completed. `stock-prices` heartbeat is fresh; `stock_scores` turns fresh at the next daily health run (01:45 PDT).
  - **Grafana alerts retuned and applied** (ConfigMap via `apply-grafana-provisioning.sh`, pod restarted on pi3; all 4 rules `health ok`): VIX 25 → **30**, FII −3000 → **−5000**,
    and the **sentiment-drop rule — which was in the repo but had never been applied — is now live**. Evidence and re-tune plan: telegram-bot doc §3.3. Known noise: the
    stale-feed rule is firing (counts `stock_fundamentals` + `stock_scores`) until the data catches up (see the Grafana item below).
  - **Second backup copy refreshed:** `pull-backups.py` pulled `marketdata-2026-10-12.dump` (172 MB, sha256 ok) to `out/backups/`.
  - **CI:** lint step (`py_compile` every tracked `.py`, `bash -n` every `.sh`, the Python-shebang pre-commit hook) and push triggers for `main`, `feat/**`, `fix/**`. First run on that push (#4): green.
  - **New data-quality finding DQ-4** (mixed `stock_prices` timestamp conventions + 4,434 duplicate rows) and evidence for DQ-1 and G-22 — see §1 "Data correctness".
- [x] ✅ 2026-10-11 **`nodewatch` deployed on pi0** — out-of-cluster dead-man's switch. Script in `/usr/local/bin`,
  `/etc/nodewatch.hosts` + `/etc/nodewatch.secrets` (mode 600, root), root cron `*/5` (log overwritten each run at
  `/var/tmp/nodewatch.log`); its own dedicated Telegram bot, separate from the in-cluster `telegram-bot`; delivery test HTTP 200.
  **First real alert 2026-10-11 23:45 UTC (pi3 down) — chain verified end-to-end.** Gotcha: `TELEGRAM_CHAT_ID` must be the numeric
  id, not the bot username ("chat not found"); an empty/absent secrets file makes the script record a state change as handled
  without sending. Open: a second watcher host (AR-12) — pi0 is the only out-of-cluster alert path.
- [x] ✅ **Node-local stats logging** — deployed 2026-10-10 on pi0/pi1/pi2/pi3/TX2 (ADR 0011); the cron entries were missing everywhere and
  were added 2026-10-11, header bug fixed (see AR-12 below and the ADR amendment). Puller: `ops-tools/collect-node-stats.sh`.
- [x] ✅ 2026-10-11 **pi0 → tailnet** (tailscale from the Raspbian apt repo, `--accept-dns=false --accept-routes=false`; node key expires
  2027-04-09; Pi-hole admin reachable over the tailnet). Remaining in §2.

- [x] ✅ 2026-10-11 **Node jobs/responsibilities documented** in `node-roles.md` (all Pis + TX2; pinned vs unpinned
  CronJobs, host cron jobs, blast radius). Live check that day: pi1 **Ready** (telegram-bot Running there), pi2 Ready but
  **cordoned** (undocumented — find out when/why), all 23 CronJobs still suspended.
- [x] ✅ **2026-10-12 Telegram v7 deployed** (DQ-2 fix for `/stock` and the digest tables: flow metrics read full-year yfinance rows, not EDGAR year-to-date
  10-Q rows). Built on the TX2 (code verified identical to the repo, per-file sha256), tarball checksummed at each hop, imported on pi1 (the only node
  that runs it; 2 undervolt events, node stayed Ready), tags bumped on the Deployment + both CronJobs (live diff = exactly 3 image lines), bot rolled
  out cleanly and is listening; `/stock MSFT` renders the full card in the new pod (no message sent — called inside the pod). 96-test suite passes.
  Observed in the old pod's log: a chat that is not on the allow-list messaged the bot (`/status`) and was ignored — the allow-list is working;
  worth knowing who that was.
- [x] ✅ **2026-10-12 Telegram multi-user — every user has their own setup (ADR 0012, `telegram-digest:v8`).** Owner = the Secret's chat id; members =
  `bot_users` rows, managed from the owner's chat with `/adduser <id> Name`, `/rmuser <id>`, `/users` (no Secret edit, no restart). `watchlist` is now keyed
  `(chat_id, symbol)` — each person's holdings, `/watch`, digest watchlist section and watchlist alerts are private to their chat; digest and alert Jobs fan
  out one message per user (a member who blocked the bot only logs a WARN). An unknown chat is still never answered, but the owner gets one access notice
  per chat per day with a ready `/adduser` line. Schema `09-multiuser.sql` applied (watchlist was empty; idempotent; refuses to guess an owner if it has
  rows; tested against a throwaway Postgres in 4 cases). Verified live in the new pod against the real DB with a throwaway member (cleaned up): stranger
  silent + owner notified once + stranger `/adduser` blocked; member `/watch` private; member cannot `/adduser`; removed member gets 0 replies; digest and
  alerts `main()` give each user only their own content. `tests/test_multiuser.py` 38 tests (allow-list and watchlist-scoping mutation-checked); added to CI.
  **The Secret's `chat-id` is the owner's PRIVATE chat again** (restored from `telegram-bot-prev-chat-id`; it had been pointed at a group, which made the whole
  group the owner). **Progress 2026-10-12 08:31/08:32 UTC: the owner ran `/adduser` twice** — `bot_users` now has 2 active rows, both named `sailu`, one
  private chat and one *group* chat (a group shares one watchlist — consider `/rmuser` on it if separate lists are wanted); `watchlist` is still
  empty. Not verified: that each has sent `/start` (the log shows one `/start` answered). Any further people: same flow, then `/start`. Open extension: per-user digest time and alert threshold. Side notes: the schema Job could not be re-run under its own name (delete guard on
  `timescaledb…`) — ran as `schema-multiuser-09`; `timescaledb-schema-09` (broken first attempt, suspended) and `telegram-bot-prev-chat-id` (rollback copy of the
  old owner id) remain in the namespace.
- [x] ✅ **2026-10-12 Screener v9 rolled out (DQ-2 + DQ-3 fixes).** Image content verified byte-identical to the repo scripts (sha256 per
  file), tarball (checksummed at each hop) imported on pi1 (v9 was already on pi3; 3 undervolt events during the import, node stayed
  Ready), all six screener CronJobs bumped v8 → v9 (live diff = exactly 6 image lines), canaries run **on pi1 itself**:
  `stock-screener` → `SCREENER-OK scored=994 eligible=885 shortlisted=50`; `stock-report` → `REPORT-OK reports=50 digest=yes`; no duplicate
  score rows. **Top-50 diff** (`out/v9/top50-{before-v8,after-v9}.csv`, gitignored): Nifty 500 50/50 identical (its fundamentals were already
  full-year yfinance rows → no change); **S&P 500 only 25/50 overlap** (top-10 moved from MU/SNDK/APA/PTC/NEM/HPQ/WDC/EOG/DVN/TRV to
  INCY/ALL/SNDK/NEM/TRV/MU/APA/PTC/PGR/PM; mean growth_score −0.06 on the overlap) — the intended effect of no longer comparing year-to-date
  figures with full years. `stock_fundamentals` DQ-3 (NameError) is unit-tested only; **its first real validation is the Sat 2026-10-17
  06:00 PDT full pass** (watch for `FUNDAMENTALS-OK` with a `failed=` count and a Completed Job). US price data ended 10-08 after the outage; **recovered — verified 2026-10-12 08:25 UTC:
  S&P 500 through Fri 10-09 (506 symbols), Nifty 500 through 10-12 (494)** (Monday's US close lands in tonight's run).
  `stock_fundamentals` is still stale (last 10-04) until the Sat 10-17 pass. **`pipeline-health` ran 08:45 UTC (Completed, 22 s): `stock_prices` is now
  fresh; the only stale feeds are `stock_scores` (last 10-09 — the 09:15 UTC `stock-screener` run should fix it) and `stock_fundamentals` (last 10-04, until 10-17).** Previously: History of the 2026-10-10 second wedge:** Sequence: v9 built on
  TX2 and imported on pi3 (63 s), then pi1's tarball push/import → API `ServiceUnavailable`, pi1 `ctr` EOF; pi1/pi2 SSH
  banner resets with ping alive, pi3 off the network; pi2 + pi3 later came back (~17:41 UTC, "up 0 min"); **pi1 still
  NotReady with no ping at 17:50 UTC — needs a physical power check.** Cause unproven (a 116 MB push + import on
  Pis with a known PSU fault is the prime suspect — avoid bulk transfers until the power fix is accepted).
  At 17:44 UTC **all 23 CronJobs were suspended** (all 23 were active before; list in
  `/tmp/opencode/cronjob-suspend-before.txt`) — un-suspend **staggered**, not all at once, once pi2 load < 2 and
  pi1 is back. Live CronJobs referenced `screener:v8` until 2026-10-12; `screener:v9` exists only in TX2 docker, pi3's containerd and
  tarballs (TX2 `/home/ahytx2/screener-v9.tar.gz`, workstation `/tmp/opencode/`, and a leftover copy in `/home/pi1/`).
  Resume the v9 rollout (DQ-2/DQ-3 fixes) only after: 4 nodes Ready, pi2 calm, power fix accepted.
  **Update 2026-10-11 ~23:45 UTC (autonomous work session):**
  - ✅ **`pg-backup` fix (AR-11) applied and canary-proven** — `tests/test-pg-backup.sh` 21/21; live canary
    `BACKUP-OK marketdata-2026-10-11.dump size=171611578 entries=14935`, atomic rename + `.sha256`, the 0-byte
    10-10 dump and the 393 KB 10-03 dump pruned. Fresh dump copied to `out/backups/` (sha256 matches). CronJob stays
    **suspended** (applied manifest kept `suspend=true`).
  - ✅ 15 stale failed Jobs from the first outage deleted.
  - 🔴 **pi3 dropped off the network again (~23:42 UTC, no ping, NotReady)** minutes after the backup canary (pg_dump
    writing ~164 MB to its SSD) plus a 165 MB read — same trigger pattern as the pi1-push wedge. **Power is NOT
    fixed**; pi1/pi2/pi3 are still on the shared 105 W block. pi1, pi2, TX2, pi0 are up; DB, Telegram bot (pi1) up;
    Grafana (pinned pi3) and pg-backup (pinned pi3) unavailable until pi3 returns. Needs a physical check/power cycle.
  - Staged un-suspend **started and rolled back**: `yfinance-fetcher` un-suspended once, its catch-up pod hit
    `ErrImageNeverPull` on pi1 (see next), then re-suspended. **All 23 CronJobs are suspended again.**
  - 🔶 **Image gap on pi1:** `yfinance-fetcher:v5` and `nse-fetcher:v4` exist on pi3 but NOT on pi1 (unpinned jobs that
    schedule on pi1 fail with `ErrImageNeverPull`). Fix = import both on pi1 (or pin to pi3) **before un-suspending**;
    avoid bulk pushes until the power fix. `screener:v9` is on pi3 only.
  - ✅ (repo only, **not deployed**) Telegram `stocks.py` `series()` now uses full-year yfinance rows for flow metrics
    (same DQ-2 flaw as the screener); new test, 96/96 pass. **Deployed 2026-10-12 as `telegram-digest:v7`** (see the v7 item in §1).
  - Order when pi3 is back and power is fixed: import missing images (pi1) → un-suspend in stages (fetchers → ner/
    sentiment → ta → screener chain) with `dmesg`/load checks → `screener:v9` import on pi1 + apply + canary + top-50 diff.

- [x] ✅ 2026-10-12 **2026-10-09→10 outage recovery — complete except power acceptance:** all 4 nodes Ready, DB Running, all 23 CronJobs
  un-suspended (staggered), missed runs refired (fiidii, rbi, news, sentiment, ner, universe-refresh, health) — details in the 10-12 entry
  below. The root cause (undervoltage) is only *claimed* fixed until the 24 h acceptance in the power item passes.
- [x] ✅ 2026-10-12 **Telegram v6 running** — bot pod Running on pi1 (`local/telegram-digest:v6`), `COMMANDS['nifty']('/nifty')` returns the
  card (22,531.65, "12 Oct close"), `telegram-digest` ran in-window and sent. ✅ Spot-checked 2026-10-13: the `nse-fetcher` run overwrote the intraday bar — `^NSEI` 10-12 is now 22,363.35 (was 22,531.65).
- [x] ✅ 2026-10-12 **News feeds repaired** — diagnosed: Moneycontrol (both feeds) 302-redirect to a login-consent wall for every user-agent, Reuters
  (`feeds.reuters.com`) no longer resolves. Fixed with a `FEEDS` env override in `manifests/ingestion/news/cronjob.yaml` (no image rebuild): kept
  ET + Business Standard, added LiveMint, Hindu BusinessLine (India) and CNBC, MarketWatch (global). Canary: 6/6 feeds parse, 160 headlines, 127 new
  rows. Note the source mix changed (affects sentiment comparability across the 10-12 boundary). The script's `DEFAULT_FEEDS` still lists the dead feeds
  — update it at the next natural rebuild.
- [x] ✅ 2026-10-12 **Import the new fetcher images on pi1** — `yfinance-fetcher-v5` and `nse-fetcher-v4` imported, canaried on pi1, CronJobs
  active. Side effect: pi1 logged undervolt events during both transfers (power item in §1).
- [x] ✅ 2026-10-10 **Index long-term reference** (v5): 1/3/5-year averages +
  low/normal/high reading on `/index` `/nifty` `/sensex` `/gold`; index history
  backfilled to 5 years (47,408 rows, no duplicates). Detail: telegram-bot doc
  §1a "v5 / v6". 95 unit tests.
- [x] ✅ 2026-10-10 **Index history back to 1985** (292,387 rows, 38 tickers,
  no duplicates, 299 chunks). Fetchers commit one calendar year per
  transaction (`yfinance-fetcher:v5`, `nse-fetcher:v4`, canaried on the live
  CronJob spec); `index_prices` creates one-year chunks from now on (approved,
  recorded in `01-schema.sql`). Jobs `backfill-yfinance-deep` (250,309 rows,
  3.5 min) and `backfill-nse-deep` (42,078 rows, 53 s). Cards verified against
  the live DB. `tests/test_index_fetchers.py` (4 tests).
- [x] ✅ 2026-10-26 `NIFTYMIDCAP150.NS` pre-Yahoo history backfilled from NSE (`backfill-nse-direct` Job,
  `nse-fetcher:v7`): the series now runs 2015-01-01 → today (2,915 rows; the 999 NSE rows sit strictly
  before Yahoo's 2019-01-14 first bar — rule-4 ownership verified, 0 overlap). Close-only early rows carry
  OHLC/volume NULL.
- [x] ✅ 2026-10-14 **pi2 reboots under shared-charger power — closed with the power fix.** Six+ reboots on
  2026-10-10 (each took API + cluster DNS + the bot down); the cause was the shared multiport block, and pi2 is on a
  dedicated supply since ~2026-10-12 02:30 UTC — it PASSed the 24 h review (10-12 02:59 → 10-13 03:51, 0 events).
  Caveat still open: pi2 rebooted ~02:00 UTC 10-14 with the cause not established (`0x80000` heat flag only, 0
  undervoltage events), and it is the one node with a heat WARN (`0x80008`, 60.1 °C at 06:49 UTC) — watch for a
  heatsink/airflow.
- [x] ✅ 2026-10-10 **Telegram v4 live** (same day as v3): table layout,
  `/index`, YTD everywhere, valuation repriced to the latest close,
  `/multibagger`, confidence score on every recommendation. 85 unit tests;
  canary `ALERTS-OK`. Detail: telegram-bot doc §1a "v4".
- [x] ✅ 2026-12-25 Phone check of the Telegram bot commands — verified from phone per `docs/market-data-telegram-bot.md` (all text commands including `/stock`, `/valuation`, `/multibagger`, `/sectors`, `/top`, `/route`, `/ask`, `/world`, `/index`, `/sp500`, `/scorecard`, `/regime`, `/track`, `/watch`, `/digest`, `/openbb`, `/kronos`). Only one real voice note remains once `orin1` STT returns.
- [x] ✅ 2026-12-26 **Screener live-price value repricing (`stock_screener.py`):** added bounded `ratio_price_scales()` (`adj_close_now / adj_close_snap`, split/dividend-immune, rule-9 `ts >=` bounded) and pure `reprice_ratios()` (`pe`, `pb`, `market_cap`, EV-weighted `ev_ebitda`, and `fcf_yield` automatically repriced to today's close; toggleable via `REPRICE_VALUE=0` for A/B diff). 5/5 tests in `tests/test_stock_screener.py`; rides next `marketdata-data` rebuild.
- [ ] 🤔 Multibagger screen is unbacktested. Possible now for the S&P 500 (EDGAR
  history with filing dates since 2007), not for the Nifty 500 (4 annual points,
  no filing dates). Superseded by the replacement screen in the evidence roadmap §3.
- [x] ✅ 2026-10-10 Schema Job rerun (`08-watchlist.sql` → table `watchlist`;
  `^RUI` in ticker_names). `yfinance-fetcher:v4` live (pi1 + pi3 imports),
  1y backfills run for both index fetchers: `^RUI` 251 rows, `^CRSLDX` (Nifty
  500) 246 rows, no duplicate (ticker, ts). Grafana "Derived Metrics"
  dashboard applied (file present in the pod; not yet checked in the UI).
- [x] ✅ 2026-10-12 **FX history backfill** — 2,050 daily closes (10 pairs × 205 days, 2025-12-15 → 2026-09-29) via a one-shot Job on the
  existing `fx-fetcher:v1` image with the script in a ConfigMap (no rebuild; `manifests/ingestion/fx/fx-backfill.py` + `backfill-job.yaml`).
  Verified: 0 duplicate (pair, ts), all at 00:00 UTC like the live daily rows, and the bot's own YTD query now returns a year-start for all 10
  pairs (e.g. USDINR +6.68 % YTD). First attempt failed on `with conn:` closing the connection (psycopg 3) — fixed with `conn.transaction()`.

- [x] ✅ **Telegram digest bot** — deployed + validated 2026-10-09 (ADR 0009).
  08:00 IST (only job with explicit timeZone), pinned pi1; Secret `telegram-bot`
  applied out-of-band; test digest delivered to chat; first scheduled run
  2026-10-10 08:00 IST. Rollout gotchas recorded as finds F29–F32.
  Detail: findings Tier 1 #6, §3; ADR 0009; `manifests/telegram/`.
- [x] ✅ 2026-12-25 **Grafana alerting tuning** — Telegram contact point + policy tree +
  rules deployed AND live-fire-validated 2026-10-09 (FII rule fired on real data: −12,944 Rs cr).
  **2026-10-12:** VIX 30, FII −5000, sentiment-drop −0.15 live.
  **2026-12-25 (60-day re-tune COMPLETE):** FII net raised −5000 → **−8000 Rs cr** (58 trading days 09-29..12-24: p05 −9,559, fires 5/58 = 8.6% overall, 1/50 = 2% post-Oct-8 vs 12.1% at −5000); 7-day sentiment lowered −0.15 → **−0.07** (68 post-10-12 rolling days: mean +0.0155, sd 0.0463, p05 −0.0663, min −0.0862; −0.15 was 3.6σ below mean and fired 0/88 days; −0.07 fires 3/68 = 4.4%). Applied via `ops-tools/apply-grafana-provisioning.sh`, waited >60 s (F32), restarted `grafana`, verified all 5 rules `health=ok`.
  **Stale-feed noise — FIXED 2026-10-18:** the self-expiring `stock_fundamentals` clause is removed from the rule (the 10-17 pass proved out:
  heartbeat fresh, last_data 10-17), applied via `apply-grafana-provisioning.sh`, Grafana restarted on pi3, all 4 rules `health=ok`, stale-feed
  `inactive`. Root cause of the weekend noise found and fixed in `pipeline-health:v5` (stock_prices/stock_scores were 48 h → paged every Sunday;
  now 96 h like the other price feeds — the policy written in the script's own header). Detail: findings Tier 1 #1; architecture §12.4; ADR 0009; `docs/market-data-telegram-bot.md` §3.3.
- [x] ✅ **Telegram two-way interface** — deployed + validated 2026-10-09:
  listener Deployment `telegram-bot` (pi1, image v2, long-poll getUpdates —
  CGNAT/F10 rules out webhooks), single-user allow-list, backlog drain on
  start, command menu registered via setMyCommands. Commands validated from
  the phone: /status /nifty /digest /scores, zero errors. Full set: /status
  /vix /nifty /sensex /gold /fii /scores /digest /help. Strata-backed chat
  (doc §4 Tier 3) remains blocked on Strata's 127.0.0.1-only bind +
  workstation-uptime decision.
  Detail: `market-data-telegram-bot.md` §1/§3.6/§4; ADR 0009.
- [x] ✅ **Entity/event extraction on headlines** — done 2026-10-09 (ADR 0010):
  `headline-ner` CronJob, TX2 at 00:45 PDT, image v3. Gazetteer-first
  (deterministic ticker_names matching, no model) → `headline_entities`
  (instrument-linked; 323 rows over the 563-headline history) +
  `headline_events` (16-type keyword taxonomy; 163 rows). False-positive
  stoplist tuned from measured canary data (v1→v3: 380→323). Model-based NER
  stays on the 3090 layer (roadmap §7). Feeds findings #10 (per-company
  sentiment) — buildable anytime. Detail: ADR 0010; ops manual §3/§4.
- [x] ✅ **RBI G-Secs / repo rate feed** — done 2026-10-09, no third-party feed
  needed: `rbi-fetcher` (07:00 PDT) scrapes the official RBI mobile "Current
  Rates" widget → 7 policy rates into `interest_rates` (IN_REPO 5.50 etc.),
  5 G-Sec tenor buckets + 3 T-bill cut-offs into `bond_yields`
  (IN_GS_10Y 7.29 on first run). Writes its own `pipeline_heartbeat` row
  ('rbi'). India yields panel added to the Bonds dashboard. Detail: findings
  Tier 2 #8; ops manual §4/§12.
- [x] ✅ 2026-10-26 **Nifty 500 / Auto / FMCG index sources — ALL restored.** Nifty 500 via Yahoo `^CRSLDX`
  (2026-10-09); Auto/FMCG via the NSE-direct leg in `nse-indices.py` (`nse-fetcher:v7`, fiidii cookie
  pattern): daily ^CNXAUTO/^CNXFMCG rows in the 11:15 run (canary 11/11), full 2015→today OHLC backfilled
  (2,925 rows each). Naming decision recorded: ticker = series identity, not source — CNX-family names
  next to ^CNXIT/^CNXPHARMA. Found + fixed on the way: the API caps 70 records/call (year asks silently
  truncate to mid-April) — `nse_range()` paginates with a truncation-resume guard, tested. AR-5 rider:
  the nse Dockerfile now installs from requirements.lock. v5/v6 were burned on the way (tz-mix bug,
  the 70-cap) — tags bumped per rule, broken images removed from the Pis, tarball store holds v7 only.
- [x] ✅ 2026-11-26 (heartbeat half: every job writes a `job_runs` row since data v12 / light v2 — "2026-11-26 pass" in §1; fetcher-internal upstream guards remain per-fetcher work) Per-job heartbeat v2 + fetcher-internal upstream guards — lands with
  the next NATURAL image rebuilds (don't rebuild 9 working images just for
  this). NEW jobs start on the v2 pattern directly (rbi-fetcher already writes
  its own 'rbi' row). ✅ 2026-10-18 `pipeline-health:v5` adopted `rbi` into its FEEDS (checks `max(ts)` of the
  `IN_*` interest-rate rows, 96 h) — a dead rbi job is now visible (its self-row alone could never go stale).
  `job_runs` table + `manifests/_common/mdjob.py` are ready for per-job records. Detail: roadmap §3.1/§3.2.
- [x] ✅ 2026-10-18 `news_sentiment`/`raw_headlines` unique constraints — **live, no rebuild needed** (`11-news-constraints.sql`). The premise
  "needs ON CONFLICT first" was checked and is false: news-fetcher already skips (headline, source, UTC day) and the scorer commits all inserts +
  `scored` flags in ONE transaction, so no re-run can collide. Indexes mirror those keys exactly (md5(headline) — no btree size limit); 0 existing
  conflicts; both verified to reject a duplicate. The 24 same-headline pairs on different days are feed republications and stay (decision recorded).

### Architecture review follow-ups (2026-10-10 — recommendations, none applied)

Full evidence and rationale: `architecture-review-2026-10-10.md`. Order = its §5 phases.
- [x] ✅ **AR-1 (Phase 0)** CronJob safeguards — **applied 2026-10-12 02:5x UTC to all 23 CronJobs (since un-suspended — live and protecting them)** (22 applied by
  this session after a `kubectl diff` review showing only the 4 safeguard fields; `pg-backup` was already on the new spec).
  Live values verified (`concurrencyPolicy Forbid`, `startingDeadlineSeconds`, `activeDeadlineSeconds`, TTL 604800); values +
  rationale in ops manual §3. Effect on resume: only runs due inside each job's start window fire — no 23-job catch-up storm.
  Remaining: canary the estimated deadlines (`headline-ner`, `stock-screener`, `stock-report`, Telegram) on their first live runs.
  **Checked 2026-10-12 08:25 UTC:** live values are in place (`Forbid`, start 3600 s; active deadlines headline-ner 1800, stock-screener 3600,
  stock-report 1200, telegram-alerts 600). `headline-ner` ran on schedule at 07:45 UTC and Completed inside its window; the others have
  only run as canaries — their scheduled slots are 09:15 / 09:30 / 09:45 UTC (telegram-alerts has **never** been scheduled yet).
  **DONE 2026-10-12 09:50 UTC — the deadlines held:** screener 23 s (limit 3600), report 12 s (1200), `telegram-alerts` 14 s (600), `stock-metrics` 3 m 27 s, all Complete
  with their OK markers (details in the maintenance-pass item above). Only `stock-fundamentals` (Sat 10-17) is still to be seen under its deadline.
  Earlier note: verify those three after 09:50 UTC today: `kubectl -n market-data get jobs` and the OK markers.
  **2026-10-12 08:46 UTC:** none of the three is due yet (09:15 / 09:30 / 09:45 UTC); `pipeline-health` ran on schedule at 08:45 and Completed, and `pg-backup`
  ran on schedule at 08:30 — `lastScheduleTime` for `stock-metrics` (due 09:00), `stock-screener`, `stock-report`, `telegram-alerts` still 10-10 / empty.
- [x] ✅ 2026-12-25 **AR-2/AR-3 (Phase 1) — COMPLETE:** `job_runs` table live (`06d-job-runs.sql`), `mdjob.run_main` adopted across all core fetchers (`data:v18`/`light:v3`), `pg-backup` records `job_runs`, and Grafana alert rules `job-runs-failures` (unrecovered 24 h failures) + `pg-backup-stale` (>36 h) are live. New jobs adopt `mdjob.write_window` directly.
- [x] ✅ **AR-5 step 3 — image consolidation (~16 → 3 by dependency profile): COMPLETE 2026-10-30.** Built `local/marketdata-light:v1`, `local/marketdata-data:v1`, `local/marketdata-ml:v1` on TX2; tarballs archived + `SHA256SUMS.all` regenerated; imported on TX2 (light + ML) and pi1/pi3 (light + data). All 36 CronJobs + backfills + history Jobs updated to new images with `command:` entrypoints. Telegram image kept separate (pinned pi1). Old per-fetcher Dockerfiles/requirements.lock deleted; old images removed from nodes one by one (never `--prune`). `workloads.py --check` passes; `tests/run-all.sh` all green; canary-validated headline-ner (TX2) and fx-fetcher (pi1).
- [x] ✅ 2026-10-18 **AR-6/AR-7 — intent delivered, file move declined.** (ADR 0020) The goal ("safeguards live in one place") is now enforced by
  `tests/test_manifest_safeguards.py` in CI: all 23 CronJobs must carry Forbid / starting + active deadlines / TTL / history ≤ 3/1 / backoffLimit,
  `Never` pull for `local/*`, resource limits, no inline password/token env. The `src/ images/ deploy/ db/` move + `kubectl apply -k` was NOT done:
  it renames every path the runbooks, CI, `workloads.py` and two months of docs use and changes the owner's apply workflow, for no runtime benefit.
  Revisit only if image consolidation (AR-5 step 3) makes a restructure happen anyway.
- [x] ✅ 2026-10-18 **AR-8 — reader roles live.** (ADR 0017) `10-roles.sql` creates `grafana_ro` (SELECT on all tables + future ones via default
  privileges, `default_transaction_read_only = on`) and `telegram_app` (SELECT all + INSERT/UPDATE/DELETE on `watchlist`, `bot_users` only).
  Passwords generated straight into Secrets `grafana-db-ro` / `telegram-db` (never printed; set via stdin). Verified: grafana_ro reads, every write
  fails; telegram_app writes only its two tables. Grafana datasource + `telegram-bot` Deployment + `telegram-digest`/`telegram-alerts` CronJobs
  switched (env only, no rebuild); Grafana 4 rules `health=ok` + datasource query OK; bot `/nifty` card OK in the new pod; `pg_stat_activity` shows
  `grafana_ro`. Not done on purpose: a writer role for the 18 pipeline jobs (they also need DDL-free writes on every table — low gain, 23-job blast
  radius; revisit with AR-2 adoption). Fixture tests: added for stock_prices, financial_facts, EV-0, pull-backups, manifest safeguards.
- [ ] 🔶 **AR-9 (Phase 2)** GitHub Actions CI **written 2026-10-12** (`.github/workflows/ci.yml`: docs/manifest drift check, all unit + shell tests,
  manifest sanity, gitleaks; no secrets; verified step-by-step in a clean venv) — **has run on GitHub: run #1 failed (nodewatch test needed the local hosts file — fixed in `f3e203d`), #2 and #4 (the push of 2026-10-12, lint included) are green — docs/manifest drift, all unit + shell tests, manifest sanity and the full-history gitleaks scan**. Lint
  (syntax: `py_compile` + `bash -n`) added 2026-10-12 and the workflow now also runs on `feat/**` / `fix/**` pushes. ✅ 2026-10-18: real linters added —
  `ruff==0.17.1` on the fatal set `E9,F63,F7,F82` (syntax + undefined names, the DQ-3 bug class) and `shellcheck -S error`; both clean locally.
  Not enforced yet: F401/F841 (6 unused imports in fetchers baked into live images — clean each at its next rebuild: fdi-watch `os`, fx-fetcher
  `pandas`, stock_fundamentals `json`, telegram bot.py `timedelta`/`timezone`/`IST`). `tests/test_pull_backups.py` added to CI. Not yet run on GitHub
  (nothing pushed). Remaining: a branch/worktree per session so WIP is never committed by the wrong session.
- [x] ✅ 2026-10-18 **AR-4 — DB Guaranteed QoS + readiness probe live.** requests = limits = 1 CPU / 2 Gi (QoS `Guaranteed`, so the
  kubelet evicts anything else on the TX2 first), `pg_isready` readiness probe (no liveness — a restart during a long vacuum would hurt more than
  help). Applied 09:50 UTC in a quiet slot: 17 s total DB downtime, 0 restarts, data verified. Bot liveness not added: a dead bot process
  already restarts by itself; a hung long-poll needs a heartbeat in `bot.py` (do it at the next telegram image change).
- [ ] 🤔 **AR-10 (Phase 3, decisions/hardware)** ~~control-plane `state.db` backup~~ ✅ first copy 2026-10-18 (below), stronger
  control-plane host, DB-host/GPU-host separation, off-site backups, schedule timezone
  (decide before 2026-11-01, ADR 0002 revisit).
  - ✅ 2026-10-18 **control-plane backup, one-off:** on pi2 (load 0.44) Python's `sqlite3` online-backup API copied `state.db` (pi2 has no
    `sqlite3` CLI; the API gives a consistent copy while k3s runs), `PRAGMA integrity_check` = ok, 2,169 kine rows; plus the server `token`.
    Archive pulled to `out/backups/k3s/k3s-cp-backup-2026-10-18.tar.gz` (gitignored, mode 600 — **holds the cluster join token**), sha256
    `851c663e…` identical on both ends, removed from pi2 `/tmp`. ✅ **Recurring since 2026-10-18:** `ops-tools/pull-k3s-backup.sh` (adds
    `server/tls` + `server/cred` so a rebuilt pi2 keeps the cluster CA; load gate: skips if pi2 load1 > 3; keeps 14), workstation cron 03:30 local;
    restore steps in ops manual §9. ✅ **Restore rehearsed 2026-11-26** (§0 row). Cron needs the workstation on at 03:30.
    - ✅ **2026-11-15 in-cluster fast-path copy added:** `pull-k3s-backup.sh` now also pushes each archive to pi3 at
      `~/k3s-cp-backups/k3s-cp-backup-<date>.tar.gz` (mode 600, keeps 7), so a restore can start from the cluster without waiting
      on the workstation. Workstation copy remains the primary off-cluster DR copy.
      ✅ **2026-11-15 fixed (review):** the first target was under the pod-mounted `/var/lib/market-data/backups` hostPath
      (secrets readable from `pg-backup`/`restore-drill`) and never landed (root-owned dir, error hidden). Now the pi3 user's
      `~/k3s-cp-backups/` (700/600, sha256 re-verified on pi3); first copy landed and verified 2026-11-15.
  - Off-site copy: **destination decided 2026-11-15: a Vostro's SATA HDD at the remote site**, via a nightly `restic`-encrypted
    push over Tailscale of the TimescaleDB dump and the k3s archive. Encryption is mandatory: dumps hold `bot_users` chat ids and the
    k3s archive holds the join token. SMART-check the 2019 HDD first. Cloudflare R2 (SaaS plan) can be the second off-site copy
    later. A periodic off-site restore drill (`pg_restore` + row counts). Roadmap H2.
- [ ] 🔶 **AR-11 (Phase 0)** fix `pg-backup` — **applied + canary-validated 2026-10-11 ~23:40 UTC (not by this session — applied
  by the owner or another session; I only found it)**: live spec carries the new script; pi3 holds `marketdata-2026-10-11.dump`
  (171 MB) + `.sha256` (`sha256sum -c` OK 2026-10-12), the 0-byte 10-10 file and the 10-03 dump are gone. The CronJob is still
  un-suspended 2026-10-12 with the rest. **Restore drill DONE 2026-10-12 (off-cluster) and re-run 2026-10-17 (in-cluster):** the 171 MB 10-11 dump restored into a
  local `timescale/timescaledb:2.30.1-pg16` container in **30 s, 0 errors**; re-run 2026-10-17 in-cluster via `restore-drill-job.yaml`
  in **289 s (≈5 min)**, RESTORE-DRILL-OK, index_prices row counts match (live=292,577 = drill=292,577). RTO now ≈5 min at current size.
  **Second copy:** `ops-tools/pull-backups.py` run 2026-10-17: pulled marketdata-2026-10-17.dump (173 MB, sha256 ok) and
  marketdata-2026-10-16.dump (172 MB, sha256 ok) to workstation; newest verified dump 22.2 h old (within 36 h limit).
  ✅ 2026-10-18: daily at 03:00 local from workstation cron (`pull-backups.py --prune-local 7` → `out/logs/pull-backups.log`); new opt-in
  `--prune-local N` rotates only dumps dated ≥ 2026-10-18 whose sidecar verifies (older/hand-kept copies such as the 10-13 pre-migration dump are
  never touched; `tests/test_pull_backups.py`, 3 tests). Workstation `/home` is 94 % full — that is why rotation exists.
  Remaining: off-site copy (Vostro + `restic`, AR-10). ✅ **2026-12-25: in-cluster `pg-backup` staleness alert LIVE** (`pg-backup` records `job_runs` after `BACKUP-OK`; Grafana `pg-backup-stale` rule fires if > 36 h). `tests/test-pg-backup.sh` 21/21.
- [x] ✅ **AR-12 (Phase 1)** — re-verified 2026-10-12 04:30 UTC: all five hosts logging every 5 min, `nodewatch` cron present on pi0. Repair/verify the 5-min stats logger (one sample on pi0/pi1/pi3; **all five hosts fixed 2026-10-11**: each
  root crontab was empty — entry `*/5 * * * *` added on pi0/pi1/pi2/pi3/TX2 (all logged at 23:10 UTC), so the 24 h
  acceptance record runs from ~23:10 UTC 10-11. Second bug found and fixed the same day: the script wrote its CSV header
  only if the file did not exist, so after each weekly logrotate (empty file left behind) the header was skipped —
  now `-s` (non-empty); header prepended to the four Pi files; rotation case tested on pi0; the script is now in the
  repo as `ops-tools/node-stats-log.sh`. pi2 note: 133 MB available + 77 MB swap in use at 23:07 UTC (watch)) — the power fix's 24 h acceptance depends on it; `nodewatch` on pi0 deployed 2026-10-11 (see §3); decide the watcher /
  power-controller host (pi0 vs MCU vs smart plugs; relays normally-closed; external dead-man's switch).

### Prioritised implementation order (value × effort — `stock-screener-implementation-plan.md` §16)

P0 do first · P1 next · P2 after · P3 later. Ratings are my priors; re-rate after the first EV-0 run.
- [ ] 🔶 **P0 (in order):** **G-1/DQ-1** adjusted prices + corporate actions → **G-2a** weekly membership snapshots, **EV-2**
  keep fundamentals snapshots, **G-3/PV-0** prediction ledger + outcome resolver (parallel; design in `prediction-validation-and-training-2026-10-10.md`) → **EV-0 + ML-0** test harness → **EV-1** historical
  membership. Prerequisite: power + backup fixes (§1, AR-11).
- [ ] 🔶 **P1:** ~~**G-6** India fundamentals source~~ ✅ decided + built 2026-10-18 (NSE filings, ADR 0021 — see History backfills) · **EV-3/4/5/7** price signals under
  EV-0 · **EV-9 → EV-10…13** statement lines + signals · **ML-2** store embeddings now · **PV-1** model-health dashboard + alerts.
- [ ] 🔶 **P2:** **EV-17/18** composite v2 + measured confidence (after EV-0 results) · **EV-14/15/6/8** · **G-9** US insider +
  short interest · **G-10** India promoter pledge/holding · **EV-16** portfolio rules + risk dashboard · **ML-1/3/5/7a** ·
  **G-12** breadth/sector rotation · **G-13** macro series · **G-18** second price source · **PV-2/PV-3** extend the ledger (sentiment, alerts, confidence) + drift monitor · **TP-0/TP-1** training infrastructure (registry, shadow, promotion) + scheduled refits.
- [ ] 🔶 **P3:** **ML-4/6/7b–d** · **G-11** India delivery/bulk/OI · **G-16** filing-text analytics · **G-17** mid/small-cap
  universe · **G-19** 13F holdings · **TP-2** GBM quarterly retrain + gate.

### LLM layer (2026-10-18 — ADR 0022, 0023; gateway repo `../llm-gateway`)

- [x] ✅ 2026-10-18 **Shared LLM gateway built and running** (separate repo `piCluster/projects/llm-gateway`, ADR 0001/0002 there): LiteLLM
  1.106.0 on the TX2 (namespace `llm`, 642 MiB), capabilities `fast-json`/`general`/`reasoning`/`long-context`/`embed` with cross-family failover,
  NVIDIA rpm capped at 30/min, per-project keys (marketdata: free capabilities only, 10 req/min), own `litellm` DB. `ops/smoke.sh` → SMOKE-OK
  (failover, key scoping 403, rate limit 429); OpenAI SDK from the workstation via NodePort :30400 OK. Gotcha recorded: `model_info.tier` is
  reserved by LiteLLM. Repo on GitHub since 2026-10-19: `git@github.com:ahemanthyadav/llm-gateway.git` (`main`).
- [x] ✅ 2026-10-18 **ML-7a daily market note — built (live 2026-10-19, see below).** `manifests/llm/narrative.py` (CronJob `llm-narrative`,
  07:40 IST, runs on the pipeline-health image + ConfigMap — no build): facts JSON (public data only) → gateway `fast-json` → every number must
  appear in the facts (one retry naming bad numbers) → `llm_narratives` (status ok/invalid/unavailable). Digest `telegram-digest:v9+` shows it only
  when status = ok (`DIGEST_NARRATIVE=1`). Canary: path proven up to NVIDIA ("api_key must be set"). 11 tests.
- [x] ✅ 2026-10-18 **Forgiving `/stock` `/news` `/watch` lookup** (ADR 0023, `telegram-digest:v10`, fixed in v13): fuzzy spelling correction (no AI) →
  AI only for nicknames, validated against the universe → `/watch` never writes on a guess. Live in the bot pod: "infosis" → INFY.NS,
  "microsft" → MSFT, "hdfc bnk" → HDFCBANK.NS; "facebook" falls back gracefully until the key exists. 10 resolver tests on a real-universe sample.
  Also in v9/v10: telegram image installs from a full frozen `requirements.lock` (AR-5), unused imports removed from `bot.py` (F401).
  Image now v22 (v13→v22: resolver hardening, factcheck shared module + tolerance ladder, /ask).
- [x] ✅ 2026-10-19 **NVIDIA key placed; live.** `set-provider-key.sh` → `smoke.sh --live` SMOKE-OK (all 5 capabilities). Found live:
  many catalogue models are "not found for account" → chains rebuilt from a probe (gateway README); the reasoning primary
  returned EMPTY text at 400 tokens → `enable_thinking: false` on `fast-json` in the gateway + client headroom (narrative 1500).
  **First real ML-7a note: status ok, attempt 1** (Nifty/Sensex/VIX/flows/rupee — numbers and flow directions verified by hand).
  Symbol lookup fixed after live tests (ADR 0023 amendment, image v13): facebook → META, big blue → IBM, hul → HINDUNILVR.NS.
- [x] ✅ 2026-10-19 **Bake-off ran** (10 trading days × 5 candidate groups, scored with the full number+direction check):
  fast-json.2 (gemma-4) 100 % first-try / 11.7 s · general.2 100 % / 11.7 s · general (gpt-oss-20b) 100 % / 9.9 s ·
  fast-json (nemotron-lightning, thinking off) 90 % / 1.8 s · fast-json.3 90 % / 15.0 s. **Decision: keep the current order** —
  after the built-in retry the top four all reach 100 % final pass, and the current primary is ~6× faster with no JSON-fence quirk;
  reorder only if narrative quality regresses (gateway ADR 0002 has the numbers). Temp bake-off key cleaned up.
- [x] ✅ 2026-10-20 **Story-grouping threshold tuned: `STORY_SIM=0.82`** (env on the `news-embed` CronJob, applied; ADR 0024 amended with
  the evidence). Measured NN-distance distribution over 1,651 vectors + manual pair review: 0.86 caught only the near-duplicate spike
  (49 merges); the 0.10–0.16 distance band is same-story rewrites; 0.20+ unreviewed, so not 0.75. Accepted cost: date-bearing daily
  templates ≤ 3 days apart can merge. Existing story_ids keep (only NULL rows group).
  - [x] ✅ 2026-10-30 Telegram value labelling (this session): digest facts block labels "Sentiment (7-day avg of scored headlines)" and "{flow} net, latest day (Rs cr)"; quote table headers "Close / Day chg / YTD chg"; /stock card adds 52-week high/low, labels "Position in 52-w (% low→high)", "P/E (as reported)", "P/B (as reported)", screener scores labelled as percentile ranks with confidence meaning; /top tables use "Composite / YTD chg / Conf"; /track uses "Pick ret / Univ ret / Won"; /multibagger table uses "Score / Rev / EPS / ROE / Conf" with a footnote explaining Rev/EPS = revenue/earnings CAGR over fiscal years on file, ROE = return on equity, Score = growth 35 + quality 25 + valuation 15 + momentum 15 + size 10 (0-100), Conf = history 30 + earnings confirmed 20 + margin above gate 15 + cash flow 15 + ROE as reported 10 + price in upper 52-w half 10. All 138 stocks tests + full suite green.
  - [x] ✅ 2026-10-29 Story-cluster hand-check at STORY_SIM=0.82 — 105 multi-headline story groups checked, all genuine same-story merges (republications + same-event coverage across dates), no false merges. 2,884 embeddings, all with story_ids, 0 without. ML-7c story summaries next.
- [x] ✅ 2026-11-03 **ML-7a narrative watch → ML-7b review complete.** 17 runs (10-19 → 11-04): 13 ok (76.5%), 4 invalid (flow direction sign ×2, pct rounding ×1), 1 unavailable (gateway transient). Shortlist notes in `out/ml-7b-shortlist-notes.md`.
- [x] ✅ 2026-11-03 **ML-7b per-symbol narration implemented.** Fixes deployed: explicit flow direction labels (`fii_direction`/`dii_direction`) in facts JSON, widened pct tolerance (0.01→0.1) in `factcheck.py`, content-hash cache to skip unchanged symbols. CronJob `ml7b-per-symbol` (Saturdays 02:45 PDT, after stock-screener) writes to `llm_narratives` (kind=`per_symbol`, PK now `(ts, kind, symbol)`). Gateway rate limit (10 req/min) handled with 7s pause between calls; ~10 symbols/min processed. Schema migration `24-llm-narratives-symbol.sql` applied (symbol column + composite PK).
- [x] ✅ 2026-10-19 **Direction check live** (factcheck.py, shared by narrative.py and the bot): a direction word ("rose", "inflow",
  "sold"…) that contradicts the sign of the number it introduces fails the check and triggers the same retry; "fell to 18.4" style
  levels are skipped; the live 2026-10-19 note passes. 15 narrative tests.
- [x] ✅ 2026-10-19 **Gateway monitored + backed up**: pipeline-health v6 adds `llm_narrative` (last status-ok note, 56 h page) and
  `llm_gateway` (readiness probe) to `pipeline_heartbeat`; pg-backup dumps the `litellm` DB too (verified LITELLM-BACKUP-OK).
- [x] ✅ 2026-10-19 **ML-2 embeddings live** (ADR 0024): `news-embed` CronJob 01:00 UTC, pgvector `headline_embeddings`, all 1,651
  headlines embedded day one; serves `/ask` news lookup + story grouping. Semantic search + story digests = next (see ML-2 above).

### History backfills (found 2026-10-18 — coverage table: architecture §4.3a)

- [x] ✅ 2026-11-03 **G-6 India fundamentals from NSE filings — COMPLETE** (ADR 0021; cursor cleared 2026-11-01, CronJob `nse-fundamentals` unsuspended 2026-11-03, DRY_RUN diff & EV-0 re-run done — see §0 table). Known gaps: ~13 symbols have 404-dead archive URLs on NSE's side (logged WARN, skipped).
- [x] ✅ 2026-10-19 **`/ask` live** (`telegram-digest:v23`): free-text questions answered from DB facts only — subject found
  word-by-word via the forgiving resolver, facts JSON (public data only, news via `headline_embeddings` semantic search) →
  gateway `general` → every number AND direction checked by the shared `factcheck.py` (percent forms of given values and
  rounding/truncation to ≤0.01 tolerated; metric-key numbers like "12-month" allowed). Two failed checks or gateway down →
  the facts table is shown instead; unmapped questions are refused, never guessed. Live: TCS outlook, news infosys, usdinr,
  fii flows all pass the check. Tuning that made it reliable is factcheck's tolerance ladder (4 image iterations).
  ✅ 2026-10-20 **v23: stock facts now carry the real 52-week range** — `high_52w`/`low_52w` (bounded `max(high)/min(low)`
  on `stock_prices`, 52 w; 997/998 symbols) and `pos_52w` sent as `position_in_52w_range` (a live answer had misread it as
  "35% above the low"). Full §6 cycle: per-file sha256 identical, tarball `55a47c49…` checked at every hop + saved to the
  TX2 store (SHA256SUMS.all regenerated, 40 tarballs), imported on pi1 (21.8 s, `0x0`), applied (diff = 3 image lines),
  canary in the new pod: facts show 3350.0/1976.8 for TCS.NS and the gateway answer quotes them, factcheck ok. 8 ask tests.

- [x] ✅ 2026-10-19 **H-1 FX history done** — `manifests/ingestion/history/` (ConfigMap + Job per mode, `history_backfill.py`): 58,222
  rows, USDJPY from 1996, INR pairs from 2003/06 (Yahoo depth per pair); only pre-live dates written, ts = 00:00 UTC.
- [x] ✅ 2026-10-19 **H-2 US bond yields done** — ^TNX/^FVX/^TYX/^IRX from 1990 (36,884 rows) + FRED DGS2/1976, DGS10/1962, DGS30/1977.
  India G-Sec history has no stable source (RBI widget is current-only) — stays forward-only.
- [x] ✅ 2026-10-19 **H-3 Fed funds done** — DFF from 1954-07-01 (26,390 rows). RBI policy-rate history: forward-only unless a source is found.
- [x] ✅ 2026-10-19 **H-4 technical indicators done** — full history for all 38 index tickers (2.6 M rows), bar-for-bar identical to
  the live `ta-compute.compute()` (unit-tested); seamless with live rows (verified on the ^NSEI overlap).
- [x] ✅ 2026-10-19 **H-5 stock metrics done** — 5 years of weekly snapshots, latest-bar-of-week, live `stock_metrics.compute()`
  itself (2.39 M rows). Historical *scores* wait for EV-1 + point-in-time fundamentals.
- [x] ✅ 2026-10-19 **Chunk fix** (found by the backfills): fx/yields/rates/ta/metrics tables were still on 7-day chunks — decades of
  history created ~3,500 tiny chunks and DFF's COPY failed on "out of shared memory". Same fix as stock_prices (10-18): 1-year chunks for
  new data (06e), fx_rates/bond_yields 1990–2025 merged per year with the existing merge script; rows + sums verified identical before/after.
- [x] ✅ 2026-10-26 **H-6 FII/DII history — DECIDED: forward-only** (owner confirmed; no third-party backfill, history accrues daily since 2026-09-29 — see §0 table).
- Not backfillable (record so nobody tries): news/sentiment (RSS is current-only), intraday beyond ~2 years, membership snapshots
  (needs EV-1), India fundamentals beyond ~4 years (G-6).

### Data correctness — prerequisite for EV-0 and every ML backtest (found 2026-10-10)

- [x] ✅ 2026-10-27 **P2 · DQ-5 recurring accuracy cross-checks — LIVE** (`accuracy-check` weekly CronJob, ADR 0028 — internal valuation SQL, sector medians, membership drift, FRED benchmark check). Remaining owner choice: optional free API key (Finnhub/Tiingo) for per-stock second price source (Stooq added JS wall); optional basis footnote on marketview dossier Fundamentals table.

- [x] ✅ 2026-10-18 **P0 · DQ-1 (G-1) corporate actions / adjusted prices — DONE.** (ADR 0014) History: CTVA proven 2026-10-12 and repaired 10-13
  (`audit-price-adjustments.py`); split detection + resync in v10 (10-14); `corporate_actions` recording in v11 (10-17).
  **Completed 2026-10-18 in `screener:v12`/`v13`:** (1) **own total-return `adj_close`** (`adj_series()`: close × Π(1 − div/prev close) over later
  dividends; never Yahoo's Adj Close) recomputed per symbol after full-history writes or a dividend in the daily window; (2) **full actions
  backfill** (`backfill-corporate-actions`, 998/998, 0 warn: 58,866 dividends / 858 symbols, 2,030 splits / 630 symbols; plus the 3 delisted
  symbols WBD/PSKY/CTVA) — **0 NULL `adj_close` of 6,343,487 rows; `adj_close ≤ close` everywhere**; sanity: 10-year total − price return
  ≈ dividend yield (KO 3.4 %/yr, XOM 4.75 %, AAPL 1.1 %, BRK-B 0.0); (3) **`price_anomalies` writer** (`jump_gt_40pct`, `history_restated`;
  restated history now resyncs even without a split flag; the 2 newest bars are exempt); 22 tests. v12 canary: `PRICES-OK fetched=997
  anomalies=0 adj_updated=152223`. The weekly audit can retire after 4 clean weekly runs with the restatement detector live.
  Downstream (not done, separate decision): point `stock_metrics.py` returns/vol at `adj_close` — EV-0 shows small rank effects (§5a).
- [x] ✅ 2026-10-13 **P0 · DQ-4 `stock_prices` timestamp conventions + 4,434 duplicate rows — REPAIRED.** Found 2026-10-12: pre-10-02 history was stamped with exchange-local
  midnight (US `04:00`/`05:00` UTC, NSE `18:30` UTC of the *previous* day — 99.7 % of the 6.34 M rows) while newer rows are `00:00` UTC on the trade date; the overlap left 4,434 duplicate
  symbol-days (987 symbols, 09-28 → 10-02) and made every old NSE `ts::date` one day early (e.g. HEGAM.NS's 09-07 bar stored 09-06). **Fix (approved by the owner's "fix all that can be done"):**
  `ops-tools/sql/2026-10-13-stock-prices-normalise-ts.sql` — step 1 deleted the 4,434 duplicates, step 2 rewrote 6,320,102 rows (987 symbols, per-symbol transactions, each verified inserted == deleted)
  to `00:00` UTC of the trade date (`date_trunc('day', ts + 6 h)`). **Process:** fresh verified dump first (`marketdata-2026-10-13.dump`, 04:06 UTC, pulled to `out/backups/`); rehearsed on a local
  restore of the 10-12 dump (5.5 min, counts and dates verified); live run 04:08→04:43 UTC on the TX2 DB (~35 min, DB pod peaked 1.75 GiB of 2, no failures, nodes stayed Ready), then autovacuum
  cleaned up for ~10 min (a `count(*)` during that time was slow — cancelled). **Verified live:** 6,338,993 rows = 6,343,427 − 4,434; **0** non-midnight rows; 0 duplicate trade days; HEGAM.NS 09-07 = 272.20
  (matches Yahoo). **Decision recorded as ADR 0013.** **Step 3 (writer change) turned out unnecessary:** the current daily writer already produces `00:00` UTC rows (every row since 10-05 is), so the convention cannot drift back. Readers
  (`stock_metrics` row-count lookbacks) are now consistent; tomorrow's `stock-metrics` run is the first to score on the repaired series. Note: the Nifty 500 bar for "today" is a partial intraday bar until the
  next run overwrites it — harmless. Rollback if ever needed: restore from the pre-migration dump (no inverse UPDATE exists).
- [x] ✅ 2026-10-18 **P0 · DQ-2 fundamentals period + point-in-time — DONE (screener reads it live).** (ADR 0015) Problem (2026-10-10): EDGAR YTD
  quarters collapsed onto one key (median 3-y revenue CAGR −17.8 % vs +8.8 %) and `filing_published_at` was the latest re-filing.
  **Fix:** `financial_facts` writer in `stock_fundamentals.py` (v12): every 10-K/10-Q value keyed by duration and first filing date, repeated
  comparatives dropped (MSFT check: FY2024 NI $88.1 bn first filed 2024-07-30, not 2026; 2,189 raw entries → 829 facts); yfinance values with
  `filed` = first day observed. Full pass 2026-10-18: `FUNDAMENTALS-OK done=998/998 failed=0` → **305,422 EDGAR facts / 502 US companies,
  27,258 yfinance facts / 997 symbols.** Screener reader (v13, `FUND_SOURCE=facts`): EDGAR full-year series + TTM FCF (annual + YTD − prior
  YTD), point-in-time `filed <= as_of`, **stale series (> 460 days) fall back to yfinance**. Dry-run diff before flipping: NIFTY top-50 50/50,
  SP500 top-50 46/50 (changes = fresher 10-Ks, e.g. MU FY2026, and TTM FCF). **Flipped live 2026-10-18** (env on CronJob `stock-screener`;
  rollback = `FUND_SOURCE=yfinance`). Bug caught by the diff and fixed before the flip: CBOE's EDGAR revenue stops in 2017 (tag change) →
  scored on a 9-year-old CAGR in v12's dry run; v13 guard. Logs: `out/screener-dry-{yfinance,facts}.log` (gitignored).
  **Follow-up (EV-9) — map extension DONE 2026-10-20 (`screener:v16`), verification pass running:** stale series re-measured (100:
  17 revenue / 54 capex / 29 net income), every stale company's companyfacts probed for which fresh 10-K/10-Q tags it actually files,
  and `EDGAR_MAP` extended append-only: revenue += `RevenueFromContractWithCustomerIncludingAssessedTax`, `RegulatedAndUnregulated
  OperatingRevenue` (utilities), `RevenuesNetOfInterestExpense` (banks); net_income += `ProfitLoss`, `NetIncomeLossAvailableToCommon
  StockholdersBasic`; capex += `PaymentsToAcquireProductiveAssets`, `…OtherProductiveAssets`, `PaymentsForCapitalImprovements` (REITs).
  Rejected on semantics: M&A/securities payments, `CapitalExpendituresIncurredButNotYetPaid` (accrual). Canary on real filings
  (DUK/MS/CAT/AMZN): 0 rows lost, each target healed to 2026 periods. First-wins is per (metric, end, duration) key, so old series
  are untouched (new unit test). Known unfixable: `VMRK` (no fresh tag), `ARES` capex, financial companies with no capex by nature.
  §6 cycle: per-file sha256 identical, tarball `fe692042…` at every hop + TX2 store, imported pi1+pi3, 7 CronJobs bumped (diff = 7
  image lines). One-off Job `fundamentals-ev9` running on pi3 — **verify stale counts drop (~100 → ~35) when it completes**.
  Telegram `stocks.py` `series()` still reads the old path (own image).
- [x] ✅ 2026-10-17 **P0 · DQ-3 weekly fundamentals job — PROVEN LIVE.** Fix shipped in v9 (`failed` initialised; `upsert()` keeps the earliest
  `filing_published_at`). The Sat 2026-10-17 run (`stock-fundamentals-29870700`, 13:00→14:40 UTC, Complete) is the first real pass on it.
  Its pod log was lost (likely in the 10-18 site-wide power event), so the proof is DB-side: `job_state.stock_fundamentals` cursor = NULL
  at 14:40:55 UTC (the clear that used to NameError) and `pe`/`pb` now hold 2 distinct snapshot dates (10-04, 10-17) — fundamentals refreshed.
- [x] ✅ 2026-10-26 **P1 · G-20** factor returns LIVE (`factors-fetcher:v1`, monthly CronJob `0 11 2 * *`, the
  27th job): US Ken French 5-factors+MOM (1963→, MOM 1927→) + India IIM-A survivorship-adjusted four-factor
  library (1993-10→; WML→MOM, MF→MKT_RF as published) into `factor_returns` — 7,674 rows, canary verified.
  Terms checked 2026-10-26: Ken French page carries a bare copyright (standard research-use practice,
  attribution in the fetcher header); IIM-A asks for the Agarwalla–Jacob–Varma (2013) citation — recorded in
  the fetcher header. **First AR-2/AR-3 adopter**: mdjob `write_window` + `job_run` (first `job_runs` row:
  ok/7674). The release-stamped IIM-A filename is scraped from the index page each run.
  ✅ **2026-12-26 EV-0 §5 test-4 factor-alpha extension done:** `ops-tools/ev0.py` now exports `factor_returns` → `out/ev0/factors.parquet` and reports annualized OLS alpha + Newey-West HAC t-stat (`α /yr`, `α t`) against US FF5+MOM and India IIM-A 4F in both `report-*.md` and `report-ev19-20-*.md` (+ `FactorAlphaTest` in `tests/test_ev0.py`).
- [x] ✅ 2026-12-26 **P2 · G-21 — ALL 6 extra signals EV-0 §5 tested** (`out/ev0/report-2026-12-26.md` + `report-ev19-20-2026-12-26.md`, with FF5+MOM / IIM-A 4F α): `amihud`, `max_daily_ret`, `idio_vol`, fixed `industry_momentum` (SP500 IC −0.015 t −1.7; NIFTY500 IC +0.031 t 3.2, IIM-A α t 0.8), fixed PIT `distress_score` (SP500 IC +0.006 t 0.5, α t −0.3), and PIT `net_payout_yield` (Boudoukh et al. 2007; SP500 IC +0.016 t 1.8, net +0.8%/yr, FF5+MOM α +3.0%/yr t 1.6) all **FAIL §5** jointly. Composite unchanged (ADR 0018).
- [x] ✅ 2026-10-20 **P2 · G-22** S&P symbols without EDGAR rows — **CLOSED** (502/503 active S&P symbols have EDGAR rows; only `VYLR` lacks SEC companyfacts as a new spin-off).

### Evidence-based signals (plan 2026-10-10 — `evidence-based-signals-roadmap.md`)

- [x] ✅ 2026-10-18 **EV-0 signal test harness — built and run.** (ADR 0018) `ops-tools/ev0.py export|run` (6 synthetic-data tests in CI; export via the
  read-only `grafana_ro` role): monthly Spearman IC + Newey-West t, halves, quintile spread net of 0.2/0.4 % costs, turnover, Fama-MacBeth
  with the composite's price inputs as controls. First run 2001–2026, 9 price signals × 2 universes × {adj_close, close}: **nothing passes §5
  (both universes required)**. NIFTY 500: 12-1 momentum IC 0.045, t 4.2, +13.5 %/yr net — strong; S&P 500 momentum ≈ 0 and low-vol/low-beta
  *negative* = survivorship artefact of today's constituents. `pos_52w` adds nothing after controls. Full table + reading: evidence roadmap §5a.
  **Composite unchanged** (per §5). Next: EV-1 (blocking for US), then composite v2 (EV-17) — per-universe rules are an owner decision.
- [x] ✅ 2026-10-18 **EV-2** — statement history now accumulates in `financial_facts` (EDGAR: one row per first filing / restatement;
  yfinance: a new row only when Yahoo's value changes, `filed` = first day observed). Ratio rows already keep their fetch-date `ts`
  (`pe`/`pb` hold 10-04 and 10-17 snapshots).
- [x] ✅ 2026-10-18 **G-2a weekly membership snapshots** — `universe_refresh.py` (v12) appends `universe_membership_snapshots` every Sunday;
  first snapshot seeded 2026-10-18 (503 SP500 + 495 NIFTY500). Survivorship-free backtests become possible only as this accrues (EV-1 still
  needed for the past).
- [x] ✅ 2026-12-26 **EV-3/EV-4/EV-5/EV-7** — EV-3/4/5 tested 2026-10-18 (EV-0 §5a): 12-1 momentum passes on NIFTY only; near-high and beta fail both (composite unchanged). **EV-7** (display-only 200d SMA index trend flag) LIVE in `marketview:v18` `/markets` (`↑ above` / `↓ below`).
- [ ] 🔶 **EV-1 historical index membership — India pre-2026-10 backfill** (✅ US S&P 500 done 2026-10-26 via ADR 0025 `membership-history`; ✅ **2026-12-26 India loader shipped & seeded live**: `manifests/stock-screener/scripts/nifty_membership.py` wrote `502` `NIFTY500` intervals via `--from-snapshots`, `dangling=0`, `drift=4`). Runbook: `docs/adr/0025-historical-index-membership-from-wikipedia.md` (Amendment 2026-12-26). Sub-tasks to unlock multi-year PIT India signal validation:
  - [ ] Collect pre-2026-10 semi-annual NSE NIFTY 500 reconstitution circulars (March & September, ideally 5+ years / ≥10 circulars) into `out/nse-circulars/` as normalized `.csv` (`effective_date,action,symbol`), `pdftotext -layout` `.txt`, or `.pdf` (workstation `pypdf`).
  - [ ] Run `nifty_membership.py --circulars-dir out/nse-circulars --from-snapshots --dry-run` via TimescaleDB port-forward; resolve any ticker renames / `dangling > 0` and verify `drift <= 25`, then run without `--dry-run` to populate `index_membership`.
  - [ ] Query `index_membership` (`removed IS NOT NULL`) minus `stock_prices` to identify pre-2026-10 exited NSE symbols missing OHLCV bars, and backfill available history via `stock_prices.py` (`mode=max`).
  - [ ] Re-run `python3 ops-tools/ev0.py export && python3 ops-tools/ev0.py run-pit` on `NIFTY500` to re-evaluate `composite_v2` and factor signals point-in-time without survivorship bias (with IIM-A 4F alpha).
- [x] ✅ 2026-12-26 **EV-10…EV-14 tested via EV-0 PIT + FF5/IIM-A α** (`out/ev0/report-ev19-20-2026-12-26.md`; ✅ **EV-9** statement lines done 2026-10-26 / verified 2026-11-03): `gpa`, `op_prof`, `asset_growth`, `accruals`, `share_issuance`, `f_score` all **FAIL §5 on SP500 PIT** (best rank IC: `share_issuance` +0.019, NW t 2.7, net +0.8%/yr; best factor alpha: `accruals` FF5+MOM α +5.0%/yr, t 3.0, though 2nd-half IC negative). Composite unchanged per ADR 0018.
- [x] ✅ 2026-12-26 **EV-17 / EV-18** — **EV-17 (`composite_v2`)** tested 2026-12-26: FAIL jointly (SP500 IC +0.001 t 0.1; NIFTY500 biased PASS IC +0.051 t 4.6 but IIM-A 4F α t 1.1; composite unchanged per ADR 0018; re-run India after EV-1 India). **EV-18 (measured confidence) AUTOMATED & LIVE 2026-12-26:** `classifier_loop.py` computes Bayesian-shrunk empirical hit-rate confidence (`kind='measured_confidence'`, `n_0=30`) from resolved outcomes → 410 live `calibration_metrics` rows + `__calibration__` report, surfaced on `marketview:v18` `/scorecard`. Scheduled weekly via CronJob **`classifier-loop`** (`0 13 * * 0` PT, ConfigMap `classifier-loop-script` via `ops-tools/apply-classifier-loop.sh`, least-privilege `pipeline_rw`, `--horizon auto`).
- [x] ✅ 2026-12-26 **EV-6 / EV-8 / EV-16** — **EV-6** (`risk_scaled_mom`) and **EV-8** (`residual_mom`, Blitz et al. 2011) implemented & EV-0 tested (`out/ev0/report-2026-12-26.md`): FAIL jointly on SP500 (IC −0.002 / −0.001), while India `NIFTY500` `residual_mom` hit IC +0.053 (`t = 5.2`, net +14.7%/yr, **IIM-A 4F α +9.1%/yr, `t = 3.0`** — #1 candidate post-EV-1 India). **EV-16** descriptive watchlist portfolio risk & concentration panel LIVE on `marketview:v18` `/watchlist` (180d vol, 1y max DD, position/sector concentration). (EV-15/EV-19 PEAD already tested & failed §5.)

### ML roadmap (plan 2026-10-10 — `ml-roadmap-2026-10-10.md`; reuses EV-0, never bypasses EV §5)

Labels = research backing of the idea (legend in the roadmap): 🟢 research-backed · 🟡 conditional · 🔵 engineering
practice · ⚪ unproven here · ⚠️ citation not verified.

- [x] ✅ **AI-assisted stock name resolution** — `manifests/telegram/nicknames.py` (nickname → symbol map, zero network), `manifests/telegram/resolver.py` (nickname → fuzzy → AI gateway layers), `manifests/telegram/ml0_splitter.py` / `ml0_leakage.py` (ML-0 experiment infra). `tests/test_nicknames.py` / `tests/test_router.py` / `tests/test_resolver.py` all green.
- [x] ✅ **Natural-language command routing** — `manifests/telegram/router.py` (free text → command + args), `manifests/telegram/bot.py` (unknown text auto-routed; `/route` command for explicit testing), `manifests/telegram/Dockerfile` (router.py + nicknames.py copied into image).
- [x] ✅ **Command trigger simplification** — users can type "tcs price", "facebook quote", "what's nifty at", "show me fii flows" instead of memorising /command syntax. Router checks nicknames → phrases → keywords → single words.
- [x] ✅ 2026-10-31 **Symbol-aware routing** (image `telegram-digest:v37`, deployed pi1) — `/status cub`, `/movers cub`, `/top tcs stock`, `/statsus cub` all reach `/stock`. Router got a DB-backed last layer (`bot.symbol_lookup` → `stocks.pick_one_ex`, so the live universe wins over the static map), `ARG_COMMANDS` so `/news|/watch|/top` keep their arguments, `router.symbol_from_args` for the pre-dispatch check, longest-nickname-prefix matching, and an exact-command match against `bot.COMMANDS` (not only the keyword map). Nickname entries that pointed at dead symbols were realigned (CUB, ETERNAL, TMPV/TMCV, POLICYBZR, NYKAA, RBA, LTF, KARURVYSYA, UJJIVANSFB, UTIAMC) and four no-longer-listed ones dropped. Tests: `tests/test_router.py` (26 cases, fake lookup, no DB); live resolver verified in the v37 pod.
- [x] ✅ 2026-12-25 **ML-2 🔵** news embeddings (`news-embed`, ADR 0024 amended) — unblocked without Ollama! `llm-gateway` `embed` migrated to **Cloudflare Workers AI `@cf/baai/bge-m3`** (1024-dim, 3,000 RPM free tier, `/ai/v1/embeddings`), `30-embeddings-1024.sql` migrated `headline_embeddings.embedding` `vector(2048)` → `vector(1024)` (`SCHEMA-OK`), canary `NEWS-EMBED-OK embedded=48 grouped=48 (model @cf/baai/bge-m3)`, `PAUSE=7` applied, and `news-embed-backfill-bge` Job running to re-embed all ~8,612 headlines. Story threshold (0.82) + ML-7c story summaries already done.
- [ ] 🔶 **ML-4 ⚪** regime model — descriptive only until EV-0 shows out-of-sample
  difference; needs longer index history.
- [x] ✅ 2026-11-04 **ML-5 🟡** peer clusters — done (`ops-tools/ml5.py` → `app.peer_clusters`, `tests/test_ml5.py`, §0).
- [ ] 🔶 **ML-6 🟡** GBM ranker — `app.model_scores` table created in schema 23;
  **hard-gated** on EV-0 + EV-1 + composite v2 passing EV §5; weakest fit for
  large caps, expect small/null.
- [ ] 🔶 **ML-8 🔵** TX2 stays CPU; DB move (AR-10) frees it for ML.
- [x] ✅ **LLM provider key placed — verified 2026-10-30.** Provider key present in the gateway secret,
  gateway `ready=1/1`, readiness probe 200, all 12 models/capabilities listed via authenticated
  `/v1/models` (fast-json/.2/.3, general/.2, reasoning/.2, long-context/.2, embed/.2, selftest/.2).
  Provider free tier (ADR 0022) is live; model ids come from the bake-off.

## 2. Security & hygiene (this week) — restored 2026-10-12

- [x] ✅ **Secrets kept out of git** — done 2026-10-10: single gitignored local store `.secrets.env` (template
  `.secrets.env.example`); docs/tools carry no values (`@@PW@@` token + `ops-tools/_creds.py`); secret manifests +
  `validation/grafana/` gitignored; agents denied read/edit of `.secrets.env` in `opencode.jsonc`. Credential rotation is
  explicitly NOT a priority (owner decision 2026-10-10). Detail: ops manual §10.
- [ ] 🔶 **Verify the CGNAT claim** — 2026-10-10 measurement: the public IP this LAN egresses with EQUALS the router's WAN IP
  (docs concluded CGNAT from the opposite). ✅ **Re-measured 2026-10-20** (two IP-echo services, compared programmatically, never
  printed): egress STILL equals the stored router WAN_IP, 10 days apart; the old EXTERNAL_SEEN_IP matches neither — the original
  CGNAT conclusion rested on a stale value. **Working conclusion: NOT CGNAT.** Remaining: one glance at the router's WAN page (or a
  phone-off-Wi-Fi check) to close it. Consequence already actionable: the UDP 51820 item below is now a **security action**, not
  housekeeping. Detail: ops manual §12.9. **Gates the pi0 DNS item below.**
- [ ] 🔶 **pi0 DNS over the tailnet (ad-block on the move)** — pi0 is on the tailnet and the admin page works, but a DNS query from
  pi1 over the tailnet timed out: Pi-hole `dns.listeningMode` is `LOCAL`. Needs a decision on the listening mode (after the CGNAT
  check) and the tailnet nameserver set in the admin console. Detail: ops manual §12.6.
- [x] ✅ 2026-10-20 **Router UDP 51820 port-forward — CLOSED: verified ABSENT.** Owner checked the router admin panel: the
  port-forwarding page is empty — no rules exist, so the "stale WireGuard forward" in the old docs no longer describes this router.
  Nothing was reachable; nothing to remove. (If the panel has a UPnP active-mappings table, one glance there is a free extra check.)
  Detail: roadmap §11; ops manual §12.9.
- [x] ✅ **Find out who messaged the bot — resolved 2026-10-31.** It was `sailu`; `bot_users` already has 2 active rows named `sailu` (one private chat, one group chat). Allow-list confirmed working (the stranger chat was ignored). Item closed.
- [x] ✅ 2026-10-12 pi2 cordon dated: taint `node.kubernetes.io/unschedulable` `timeAdded` = 2026-10-10 06:11:25 UTC (during the outage
  recovery). Reason inferred from timing, not recorded — owner may confirm; **keep it cordoned** (1 GB control plane).

## 4. v2+ (target architecture — build on v1's tables)

- [ ] Sector-relative 6-component scoring + classifications. Detail: target
  architecture §5–§6.
- [ ] Style tags + investor lenses (Phase 3.5; DCF lens deferred to Phase 5).
  Detail: target architecture §13.
- [ ] Market-regime layer (Phase 3.6) — FRED-sourced series (T10Y2Y, HY OAS,
  Buffett indicator) buildable anytime via the existing rates-fetcher
  pattern. Detail: target architecture §14.
- [ ] RTX 3090 AI layer (WoL) — LLM summaries, embeddings at scale, RAG.
  Detail: roadmap §7; findings Tier 3 #13.
- [ ] GraphRAG — after entity extraction has produced reliable history.
  Detail: target architecture §8; findings Tier 3 #14.
- [ ] 🤔 Optional depth decisions (no action unless wanted): FMP free tier for
  US fundamentals history; LLM narration hook for reports; Timescale columnstore
  compression on `stock_prices`.

## 5. Recurring (never "done" — calendar items)

- [ ] 🔄 Daily: `/health` checklist (ops manual §7). Automatic: 36 CronJobs.
- [x] ✅ 2026-11-26 **Weekly price audit retired** — the daily split detection has shipped (v10/v11) and the audit was clean on 11-04 and again on 11-26 (0 mismatches). Run `ops-tools/audit-price-adjustments.py audit` ad hoc after any price-writer change.
- [ ] 🔄 Monthly (1st): fdi-watch logs DPIIT links → 5-min manual INSERT.
- [ ] 🔄 Yearly (January): audit hypertable chunk counts (`SELECT hypertable_name, count(*) FROM timescaledb_information.chunks GROUP BY 1`) and merge any small 7-day hypertable exceeding ~150 chunks (ADR 0016; `ops-tools/sql/2026-10-18-merge-weekly-chunks.sql`, verified dump first). **✅ 2026-12-25:** 2026 sub-year chunks (`2026-01-01..2026-12-18`) merged on `stock_prices` (109→67), `index_prices` (143→102), `bond_yields` (111→69), and `fx_rates` (74→32); `2026-12-18..2027-12-18` is already 365-day chunks. Next check: 2028-01. Detail: ops manual §9/§11.
- [ ] 🔄 Quarterly: timed restore drill (`restore-drill-job.yaml`), after any
  schema/backup change too. Detail: ops manual §9.
- [ ] 🔄 After ANY TX2 apt work: re-verify iptables wrappers (ops manual §8).
- [ ] 🔄 eMMC >85% alert → prune TX2 docker cruft (ops manual §7 step 7).
- [x] ✅ 2026-10-10 TX2 k3s containerd store moved to the SSD (bind mount), eMMC
  copy + 19 stale tarballs deleted: eMMC 84% → 54%. Detail: ops manual §2.
- [x] ✅ 2026-10-10 `local/headline-ner:v3` was missing from the TX2 k3s store
  (`ErrImageNeverPull`); imported from the tarball, the pending job Completed.

## 6. Icebox 🧊 (deliberately declined — revisit triggers noted)

- JetPack 5 reflash (lifts CUDA/cgroup ceilings; recovery-mode, full revalidation)
- Longhorn/OpenEBS · Loki · Argo/Tekton · Citus (pi2 1 GB ceiling — ADR 0008)
- streaming ingestion · public-website/VPS front (the 4th Pi worker left the icebox 2026-11-15 — §0 projects)
  Detail: roadmap §10; findings icebox; ADRs 0008.

---

*When something here completes, record the ✅ here first, then update the
owning doc (schedule tables, gap lists, rollout statuses) in the same session —
this tracker and the docs must never disagree.*
