# Incident 2026-12-24 — `fetch-data` memory cascade takes down pi1/pi2/pi3; no DB backup since 12-19

**Status:** 🟡 diagnosed; code fixes F1–F5 written, not deployed (2026-12-24). Fix table: §8.4. Was: delete `fetch-data` or
replace it with a lightweight fetcher (§5).
**Severity:** high — 3 of 4 Pi workers down overnight, pi3 frozen ~9 h, **no TimescaleDB dump since 2026-12-19**.
**Cluster side** (nightly recurrence 12-19→12-24 incl. the 12-21 pi3 "hardware" outage, velero, kubelet procedure): workspace `PI-MEMORY-CASCADE-INCIDENT-2026-12-24.md` (outside this repo).
**Times:** UTC first, Pacific (PST, UTC−8) in brackets. The minipc ping monitor logs in UTC; Telegram shows local time.

## 1. Summary

The `fetch-data` CronJob (added 2026-12-19, OpenBB SDK, `requests 512Mi / limits 1Gi`, no node pinning) runs on
the 905 MB Pi workers. Each run uses up the memory of whichever Pi it lands on. The Pis have **no memory
reservations and no memory eviction threshold**, so the kubelet never evicts it: the node thrashes until it freezes.
Kubernetes then retries the pod on the next Pi (`backoffLimit: 2`), so one run took down pi2, pi3 and pi1 in turn.
pi3 froze until about 16:22 UTC [08:22], and `pg-backup` (pinned to pi3) could not run at 09:30 UTC [01:30].

The job has **never succeeded**: it writes a `job_runs` row at start-up and there is none; none of its tickers
exist in `index_prices`. It dies while importing OpenBB.

## 2. Timeline (night of 2026-12-23 → 24)

| UTC [PST] | Event | Source |
|---|---|---|
| 06:00 [22:00] | `fetch-data-29968200` starts; pod `t97qd` scheduled to **pi2** | job list |
| ~06:02 [22:02] | pi2 `NotReady` | minipc monitor |
| 06:07 [22:07] | taint-eviction deletes `t97qd`; retry #2 (`tm9mj`) scheduled | k3s server log (minipc) |
| ~06:10 [22:10] | **pi3** `NotReady`; 06:15 alertmanager + llm-prometheus evicted with `tm9mj`, re-created on pi3 later | monitor, k3s log |
| ~06:50 [22:50] | retry #3 → **pi1** `NotReady` | monitor |
| 07:00 [23:00] | job hits `activeDeadlineSeconds` (3600) — but its last pod is stuck on pi3 | job conditions |
| 07:24 [23:24] | pi2 reboots by itself; pi1's pods (telegram-bot, marketview, velero, minio …) evicted | `uptime -s`, k3s log |
| ~07:25 [23:25] | **pi3 freezes**: ping DOWN, stays down. Last timesync clock stamp 23:28 PST | monitor, pi3 boot log |
| 09:30 [01:30] | `pg-backup-29968410` cannot start on pi3 → `DeadlineExceeded` at 10:00 | job conditions |
| 11:00 [03:00] | workstation `pull-backups.py`: cannot connect to pi3:22; newest dump 12-19 → STALE | `out/logs/pull-backups.log` |
| 15:50–16:20 [07:50–08:20] | Telegram `CLUSTER ALERT pi3 ping=DOWN` every 5 min (only the tail of the outage was noticed) | Telegram |
| 16:21 [08:21] | pi3 boots again; 16:22 job finally marked `Failed` (stuck pod released) | `uptime -s`, job conditions |
| 16:25 [08:25] | nodewatch: `backup-pull:pg-dumps` DOWN (dump older than 36 h) | Telegram |
| 23:35 [15:35] | nodewatch adds `backup-pull:k3s-backup` (36 h since the last good pull — that one is healthy, should clear on the next pull) | Telegram |

The **previous night (12-22 → 23)** shows the same pattern: pi2 + pi3 `NotReady` 06:00–08:00 UTC, pi2 ping DOWN at
08:00 UTC, and almost every job started on 2026-12-23 failed.

## 3. Root causes

1. **A job too large for its nodes was deployed without a test run.** `fetch-data` loads the full OpenBB SDK
   (image `local/marketdata-data`, ~1.58 GB) to fetch ~50 rows (10 US tickers × 5 days). An agent session deployed
   it on 12-19 and the workspace tracker marked it "✅ COMPLETE" with "⏳ Test pipeline end-to-end (next scheduled
   run)" still open. That first run, and every run since, has been the outage.
2. **The Pi kubelets have no memory protection.** `k3s agent` on the Pis runs with no `system-reserved`, no
   `kube-reserved`, and hard-eviction thresholds for disk only (`imagefs`/`nodefs`), **no `memory.available`**.
   Allocatable memory = the whole 905 MB, so the scheduler places a 512 Mi-request pod next to existing load, and
   under pressure the kernel thrashes instead of the kubelet evicting a pod. The hardware watchdog does not fire,
   because the system is unusable but not dead.
3. **Retries spread the damage.** `backoffLimit: 2` + `restartPolicy: OnFailure` + taint eviction moved the same
   oversized pod to the next Pi each time.
4. **Single-node backup.** `pg-backup` is pinned to pi3 (hostPath). When pi3 is down at 01:30 the night's dump is
   simply lost.

## 4. What `fetch-data` was, and why it is not needed

- Purpose: first step of the yfinance → OpenBB migration (workspace tracker task 8 / item 15). Fetches daily OHLCV
  for AAPL, MSFT, NVDA, AMZN, GOOGL, TSLA, META, BRK.B, AVGO, TSM via OpenBB's free `nasdaq` provider and writes
  them to **`index_prices`** (the wrong table: that table holds indices such as `^GSPC`; stocks go in `stock_prices`).
- **Redundant:** `stock-prices` (yfinance) already writes these symbols to `stock_prices` daily (verified
  2026-12-24: AAPL, MSFT, NVDA, AVGO, BRK-B current through 2026-12-23).
- **Its goal is blocked anyway:** a real OpenBB migration needs a paid provider (Polygon/Bloomberg) for
  non-US symbols.
- **Drift:** live CronJob schedule is `0 22 * * *` (image v16); the repo manifest
  `manifests/ingestion/fetch-data/cronjob.yaml` says `45 22 * * *` (image v17).

## 4b. Why it cannot run on a Pi — measured 2026-12-24

Measured on the workstation in a venv built from `manifests/images/data/requirements.lock` (openbb 5.0.0,
Python 3.12), fetching the job's 10 tickers for 6 sessions:

| Approach | Peak RSS | Wall time | Rows |
|---|---|---|---|
| OpenBB SDK, first start (rebuilds its static package for 24 extensions) | **~1,030 MB** | 26 s | 60 |
| OpenBB SDK, build already cached | ~850 MB | 10 s | 60 |
| Direct GET to Nasdaq's quote API (stdlib `urllib`, gzip, browser-like headers) | **21 MB** | 2.5 s | the same 60 |

- The Dockerfile only runs `pip install`; it never runs `openbb-build`, so **every container start is a first
  start** (~1 GB peak) on a node with 905 MB in total. Memory protection (§5.3) would stop the freeze, but the job
  would then sit `Pending` or be evicted — it still could not work on a Pi.
- OpenBB's `nasdaq` provider is itself one request per symbol:
  `GET https://api.nasdaq.com/api/quote/<SYM>/historical?assetclass=stocks&fromdate=<d>&todate=<d>&limit=<n>`,
  reading `data.tradesTable.rows` (values are strings such as `"$345.67"`, `"12,929,930"`, dates `MM/DD/YYYY`).
  Nasdaq stalls requests without browser-like `Accept`, `Accept-Encoding: gzip` and `Accept-Language` headers.
- So the job can work **on the Pis as they are** if `fetch_data.py` makes that call directly instead of
  importing the SDK (requests ~64 Mi, limit ~128 Mi).

## 5. Fix (proposed — needs owner go-ahead)

1. **Before the next 22:00 [06:00 UTC] run:** suspend `fetch-data`
   (`kubectl -n market-data patch cronjob fetch-data -p '{"spec":{"suspend":true}}'`).
2. **Then, owner's choice:**
   - **(a) Make it work: drop the SDK** — rewrite `fetch_data.py` to call the Nasdaq endpoint directly (§4b:
     21 MB, 2.5 s, identical rows), keep its idempotent DELETE+INSERT writer, lower the CronJob to
     ~64 Mi request / 128 Mi limit, and test with a `--from=cronjob` run before re-enabling. Owner to confirm the
     target table (`index_prices` today; stocks normally live in `stock_prices`, which `stock-prices` already fills
     for these symbols, so writing there would overwrite yfinance rows and drop `adj_close`).
   - **(b) Delete it** — CronJob + `manifests/ingestion/fetch-data/` + `fetch_data.py`, if a second price source
     for these 10 symbols is not wanted.
3. **Memory protection on every Pi agent** (protects against any future heavy job), one node at a time
   (pi1 → pi3 → pi2 last, wait for `Ready` between):
   ```
   --kubelet-arg=system-reserved=memory=100Mi
   --kubelet-arg=kube-reserved=memory=100Mi
   --kubelet-arg=eviction-hard=memory.available<100Mi
   ```
   Allocatable becomes ~600 Mi per Pi. Current requests fit (pi3 320 Mi, pi2 256 Mi, pi1 160 Mi + a typical
   256 Mi job). An oversized pod then stays `Pending` or is evicted, instead of freezing the node.
4. **Recover the backup:** after the above, `kubectl create job -n market-data pg-backup-manual
   --from=cronjob/pg-backup`; verify `marketdata-2026-12-2x.dump` + `.sha256` on pi3 and the next workstation pull.
5. **Follow-ups:** persistent journal on the Pis (`Storage=persistent`) so a freeze leaves logs; have
   `llm-prometheus` scrape the node exporters (it scrapes only the gateway + redis, and its storage is `emptyDir`);
   consider an alert when `pg-backup` fails, not only when the pulled dump is 36 h old.

**Rejected:** raising `pg-backup`'s 1800 s deadline (pi3 was down, not slow); moving `fetch-data` to the TX2
(keeps a job that has never worked and duplicates `stock-prices`).

## 6. Lessons

- A new CronJob is not "complete" until one run has succeeded:
  `kubectl create job -n market-data <name>-test --from=cronjob/<name>`, then check `job_runs` and the target table.
- Before scheduling on the Pis, compare the pod's memory **request and limit** with the node's free memory
  (~500 MB in practice), not with 1 GB.
- The monitor's UTC timestamps hid how long pi3 was down: the Telegram alerts seen covered the last 30 min of a
  ~9 h outage.

## 7. Evidence commands

```bash
kubectl -n market-data get jobs --sort-by=.status.startTime            # failures from 2026-12-23
kubectl -n market-data get job fetch-data-29968200 -o jsonpath='{.status.conditions}'
ssh minipc 'journalctl -u k3s --since "2026-12-24 05:50" --until "2026-12-24 08:30" | grep taint_eviction'
ssh minipc 'grep -E "DOWN|NotReady" /var/log/cluster-ping-monitor.log'
ssh pi3 'uptime -s; ls -la /var/lib/market-data/backups | tail'
kubectl describe node pi3 | grep -A3 Allocatable                       # memory = whole RAM
```

## 8. Data-source evaluation (2026-12-24 ~20:00 PST) and fixes

Checked every table's newest timestamp (bounded `max(ts)`), `pipeline_heartbeat`, 8 days of `job_runs`, Job objects and
the control-plane log. Root causes for `stock-fundamentals`, `factor_returns` and `prediction_outcomes` were run down
separately (read-only) the same evening.

### 8.1 Status by feed

| Feed / table | State | Cause |
|---|---|---|
| prices (`stock_prices`, `index_prices`, intraday, NSE), macro (FX, yields, rates, RBI, FII/DII), derived (metrics, TA, scores, valuations, reports, screener, snapshots), `llm_narratives`, weekly earnings/research | ✅ current | — (daily bars dated 12-23 are expected before the 22:45 run) |
| **News chain**: `raw_headlines`, `news_sentiment`, `headline_entities`, `headline_events` | ❌ stale since **2026-12-20 07:38 UTC** | `news-fetcher` (23:15 LA) sits inside the nightly `fetch-data` freeze window; its 12-20 pod was evicted at 22:52 LA and no run has succeeded since. Sentiment/NER then have nothing new and hit their deadlines. Older RSS items are probably not recoverable |
| `headline_embeddings` | ❌ stale since 2026-12-19 09:02 UTC | `news-embed` (01:00 LA) evicted 12-20, failed 12-24; the gateway `embed` chain may also contribute (unverified) |
| `stock_fundamentals` (weekly) | ❌ 12-19 run failed | **pi1 froze**: the job's pod plus the new **`velero/minio`** pod (no requests/limits) shared pi1 from 10:29 LA; pi1 went `NotReady` 11:02, rebooted ~13:07; `restartPolicy: OnFailure` + `backoffLimit: 1` ended the Job. Its `limits.memory: 1Gi` exceeded the node, so the cgroup could never OOM-kill it. Cursor `job_state.last_key='NXST'` (~1345/2235 symbols) — the 12-26 run resumes. Only this one run failed (11-28, 12-05, 12-12 were ok) |
| `factor_returns` | ⚠️ latest 2026-09-30 | **Scheduling gap, not a bug.** Ken French publishes month N around the 2nd week of N+2 (October appeared 12-08); the job ran on the 2nd of each month, so it always missed it → ~3 months behind. All 5 recorded runs were ok |
| `prediction_outcomes` | ✅ by design | `ts` is the **snapshot** date; 30-day outcomes resolve 30 days later, so latest `ts` = today − 30 d. `resolved_at` is current (12-24 10:42 UTC). First 91-day outcomes 2027-01-25 |
| `prediction_snapshots` | ⚠️ days lost | `prediction-tracker` failed 12-23 (and 12-08, 12-17 missing); `snapshot()` only takes each source's latest run date, so a missed day is never backfilled |
| `commodity_prices` | empty by design | data-gaps DG-16 |
| `calibration_metrics` | empty | ADR 0033 loop apparently not implemented (unverified) |
| `fetch-data` → `index_prices` | ❌ never worked | §1–4b |

### 8.2 Monitoring gaps found

- `pipeline_heartbeat.stock_fundamentals` used `max(ts)`, but `ts` is the fiscal period end and includes future
  periods (2030-09-30) — **it could never go stale**.
- Not covered at all: `headline_embeddings`, `factor_returns`, `prediction_outcomes`.
- A job whose pod dies never reaches `_finish()`, so its `job_runs` row stays `running` forever (8 such rows,
  oldest 2026-11-08).
- `rows_written` is 0 for every `run_main` script by design, so `ok` does not prove data was written.
- Thresholds of 96–192 h hid most of the above; only news/sentiment showed `fresh=false`.

### 8.3 Second unbounded workload: `velero/minio`

Installed 2026-12-19 18:27 UTC with no manifest in any repo and no docs on its purpose. `minio` has **no
requests/limits** and no `nodeSelector`; it now runs on pi2 using ~215 MiB. Velero has **no backups and no
schedules**. It sat next to `stock-fundamentals` on pi1 when pi1 froze on 12-19. Owner decision: remove it, or
give it limits (e.g. 128Mi request / 384Mi limit) and pin it off the Pis.

### 8.4 Fixes

| # | Fix | State (2026-12-24) | Where |
|---|---|---|---|
| F1 | `fetch_data.py` v2: stdlib Nasdaq client, no OpenBB/pandas. Live fetch-only test: 10/10 tickers, 50 closed bars, **22 MB peak, 2.3 s** | ✅ code + tests (`tests/test_fetch_data.py`, 10) | `manifests/ingestion/fetch_data.py` |
| F2 | `fetch-data` CronJob: 64Mi/128Mi, `backoffLimit: 1`, deadline 600 s, `FETCH_DAYS=7` | ✅ manifest | `manifests/ingestion/fetch-data/cronjob.yaml` |
| F3 | `factors-fetcher` weekly (`0 11 * * 1`) instead of the 2nd of the month | ✅ manifest + schedule tables in 4 docs | `manifests/ingestion/factors/cronjob.yaml` |
| F4 | `stock-fundamentals`: limit 1Gi → 640Mi, `restartPolicy: Never`, `backoffLimit: 2` (fresh pods resume from the cursor). 640Mi is an estimate; peak not measured | ✅ manifest | `manifests/stock-screener/cronjobs.yaml` |
| F5 | Heartbeat v7: fundamentals freshness from `job_runs`; new feeds `headline_embeddings` (48 h), `factor_returns` (1920 h), `prediction_outcomes` (`resolved_at`, 48 h); sweep `running` rows older than 12 h to `fail`. Queries verified read-only on the live DB (they flag fundamentals 302 h, embeddings 139 h, factors 2068 h; 8 rows to close) | ✅ code + tests (`tests/test_health.py`, 3 → 8) | `manifests/health/pipeline-health.py` |
| F6 | Kubelet memory protection on pi1/pi2/pi3 (§5.3) — stops any future oversized pod from freezing a node | 🔲 needs owner go-ahead; one agent at a time, pi2 last | node config |
| F7 | `velero/minio`: remove, or limits + pin off the Pis (§8.3) | 🔲 owner decision | cluster |
| F8 | Suspend `fetch-data` until F1/F2 are deployed | 🔲 needs owner go-ahead | cluster |
| F9 | Deploy: build `local/marketdata-data` (F1) and `local/marketdata-light` (F5) on the TX2 with new tags, bump **every** manifest referencing them, distribute tarballs to pi1/pi2/pi3, apply F2–F5, one test run each (`--from=cronjob/...`) | 🔲 needs owner go-ahead (`/rebuild` cycle) | AGENTS.md rule 6 |
| F10 | Fresh DB backup: manual `pg-backup` once pi3 is stable | 🔲 needs owner go-ahead | cluster |
| F11 | `prediction-tracker`: backfill a missed snapshot day instead of only the latest run date | 🔲 design follow-up | `manifests/stock-screener/scripts/predictions.py` (~L92) |
| F12 | Return a row count from `run_main` scripts so `rows_written` means something | 🔲 follow-up | `manifests/_common/mdjob.py` |
| F13 | Image drift: live `stock-fundamentals` runs `marketdata-data:v15`, manifests say v17; live `fetch-data` schedule 22:00 vs manifest 22:45 | 🔲 resolved by F9's re-apply | — |

Gates run 2026-12-24: the new/changed tests pass; `ruff` (fatal set) clean on changed files. `tests/run-all.sh` and
`workloads.py --check` fail on **pre-existing, unrelated** working-tree changes by another session (missing
`langfuse` module in `test_ask`/`test_ml7b`/`test_narrative`/`test_news_embed`; telegram-digest v51 vs v54 doc drift).
