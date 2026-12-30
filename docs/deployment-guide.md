# Deployment Guide — how a change goes live

> **Purpose:** the start-to-finish path from "code edited" to "running on the
> cluster, validated, documented". This is the wrapper; the copy-paste depth
> lives in the ops manual (§6 image cycle, §7 health checklist, §8 recovery)
> and the skills (`cluster-mutation`, `canary-validate`, `commit-and-changelog`).
> **Last verified: 2026-12-29** (`local/marketdata-data:v24` + `local/marketdata-rust:v3` + `local/marketdata-light:v5` rolled to `pi1`/`pi2`/`pi3`; `local/marketdata-openbb:v3` amd64 + `openbb-api` + `loki` + `kube-state-metrics` live on `minipc`; `telegram-digest:v59` + `marketview:v19` live on `pi1`; `/valuation` fixed and live).

## 0. What "deploy" means here

No registry (ADR 0004). `arm64` images (`marketdata-data`, `marketdata-light`,
`marketdata-ml`, `telegram-digest`, `marketview`) are built natively on the TX2 as
`local/<name>:vN`, archived to `/mnt/tx2-ssd/image-tarballs/`, imported into each
target node's containerd, and referenced with `imagePullPolicy: Never`. The
dedicated `amd64` OpenBB image (`local/marketdata-openbb:vN`) is built on `amd64`
(Admin WS or `minipc`) with `openbb-build` pre-baked, imported only into `minipc`
containerd, and archived to `minipc:~/image-tarballs/`. **The image tag in the
manifest is the deploy mechanism**: a same-tag rebuild rolls nothing and is
invisible to the cluster. Every code change therefore means a tag bump — and a
tag that ever held wrong bits is burned (never rebuild it; bump again).

## 1. Decide what kind of change you have

| Change | What deploying takes |
|---|---|
| Fetcher / bot / job **code** | Tag bump + full image cycle (§3 below) + apply + canary |
| **Manifest-only** (schedule, env, resources) | Apply + verify live spec + canary — no image work |
| **Schema** | Edit `manifests/timescaledb/schema-configmap.yaml`, apply, run `schema-job.yaml` — never psql ad hoc |
| **Docs-only** | No cluster action; gates + push (§6) |
| Grafana dashboards | Provisioned ConfigMaps — apply + pod restart (ops manual §3b) |

## 2. Pre-flight (every deploy)

```bash
export KUBECONFIG=~/.kube/pi-cluster.yaml          # every new shell
python3 ops-tools/workloads.py --check             # docs tables agree with manifests
bash tests/run-all.sh                              # full suite, never piped through tail
python3 ops-tools/runcmd.py pi2 pi2 'uptime; free -m | head -2'   # pi2 load < 2 target, > 3 = stop (§8 cool-down)
```

One change at a time; know the rollback before you apply (`cluster-mutation`
skill). Nothing here ever prints a secret: `ops-tools/*.py` expand `@@PW@@`
from the gitignored `.secrets.env` only inside commands that consume it.

## 3. Image cycle (code changes) — condensed from ops manual §6

1. **Bump the tag everywhere** the image is referenced: the cronjob/deployment
   yamls **and** the doc tables (`workloads.py --check` catches stragglers).
   Telegram is three references: `cronjob.yaml` ×2 + `deployment.yaml`.
2. **Fresh build dir on the TX2**, ship exactly what the Dockerfile COPYs
   (`putfile.py`); a stale leftover file silently ships old code.
3. **Build** natively (`runcmd.py tx2 … docker build`). Warm cache ≈ seconds;
   a cold pip layer exceeds the 120 s channel timeout → `nohup` + poll
   (a TIMEOUT from runcmd does **not** mean the build died).
4. **Verify the image contents** — md5sum every COPY'd file in-image against
   the repo. This catches the build-before-commit race: v33 (2026-10-30) was
   built minutes before the last commit landed and carried a stale
   `stocks.py`/`bot.py`; the check burned the tag before it ever ran.
5. **Archive**: `docker save | gzip` straight into
   `/mnt/tx2-ssd/image-tarballs/`, regenerate `SHA256SUMS.all` (the restore
   source after the §8 prune incident — never skip it).
6. **Distribute only where the workload can schedule**: pinned images
   (telegram, marketview → pi1) go to that node only; TX2-tainted images skip
   distribution; unpinned CronJobs go to **pi1, pi2 and pi3** (the Orins are
   tainted `gpu=orin:NoSchedule` and take no market-data images — verify the
   taints with `kubectl get nodes -o jsonpath=…spec.taints` before trusting
   this list; a node that can schedule the job but lacks the image fails with
   `ErrImageNeverPull`). `getfile.py` → `putfile.py` (into the **home
   directory**, never `/tmp`: on the Pis `/tmp` is a 453 MB RAM tmpfs — ops
   manual §6) → `k3s ctr -n k8s.io images import`. Imports take 1–2 min and
   push the node's load to ~6: run them detached (`nohup` + a done-marker) on
   every Pi, **always on pi2**. Verify with `ctr images ls | grep <tag>` before
   applying anything.
7. **Clean up**: delete the home-dir tarball copies and the build dir on the
   TX2, and the tarball from each node after import (the archive copy stays).

### 3b. `amd64` OpenBB image (`local/marketdata-openbb`, `minipc`-only)

The 9 OpenBB SDK CronJobs (`bls`, `cftc`, `deribit`, `finra`, `jodi`, `tmx`,
`uscongress`, `usda`, `ustreasury`) run pinned on `minipc` (`amd64`, 16 GB RAM,
`CriticalAddonsOnly` toleration) because OpenBB peaks at ~850 MiB–1.2 GiB RSS.

1. Stage `manifests/images/openbb/{Dockerfile,requirements.lock}`,
   `manifests/_common/mdjob.py`, and the 9 fetcher scripts into a clean build
   context on Admin WS (or `minipc`).
2. `docker build -t local/marketdata-openbb:vN <ctx>` — runs `openbb-build` at
   build time so containers skip static-package rebuild on start.
3. Verify every in-image script `md5sum` matches the repo, then run a container
   dry-run of `fetch_latest()` before importing.
4. `docker save local/marketdata-openbb:vN | gzip > marketdata-openbb-vN.tar.gz`,
   `scp` to `minipc`, `sudo k3s ctr -n k8s.io images import`, archive to
   `minipc:~/image-tarballs/` with `.sha256`, and remove obsolete tags one by one
   by name (never `prune`).
5. Apply the 9 `cronjob.yaml` manifests and canary with `--from=cronjob/<name>`
   (verify `node=minipc` and `job_runs.status='ok'`).

## 4. Apply + validate (`canary-validate` skill)

```bash
kubectl apply -f manifests/<dir>/cronjob.yaml      # and deployment.yaml for always-on
kubectl -n market-data get cronjob <name> -o jsonpath='{.spec.jobTemplate.spec.template.spec.containers[0].image}{"\n"}'
```

- **A sed'd yaml is not a deploy** — jsonpath the live object before believing
  anything.
- **Files can mix CronJobs and one-shot backfill Jobs** (`*/backfill-job.yaml`,
  `history/jobs.yaml`, `stock-screener/backfills.yaml`). After an image bump, apply
  only the `kind: CronJob` documents; applying a backfill Job launches it. The
  2026-11-15 v9 rollout extracted only the CronJob documents that use the data image (twenty-one) with a small yaml filter.
- CronJobs: `kubectl create job <name>-validate --from=cronjob/<name>`,
  poll-capture the logs (failed pods vanish in ~1 min), check the script's
  OK-marker, then **trust the database, not the exit code** (row counts /
  `pipeline_heartbeat`), then delete the job.
- Always-on (telegram-bot, marketview): the tag change rolls the pod —
  `rollout status`, then read the **new** pod's logs (`kubectl logs deploy/…`
  may still pick the terminating pod; name the pod).
- **Telegram caveat:** a digest/alerts canary fans real messages out to the
  owner + members off-schedule. Don't. Validation = in-image hash check +
  clean bot roll ("listening as @Marketfredbot …") + the owner exercising a
  changed `/command`; the next scheduled digest is the production proof.

## 5. Rollback

The previous image is still imported on the node (and archived on the TX2):
revert the tag in the manifest, `kubectl apply`, verify the live spec. For a
misbehaving CronJob mid-investigation: `kubectl -n market-data patch cronjob
<name> -p '{"spec":{"suspend":true}}'` — and remember to unsuspend (§7 checks
for leftovers).

### v59-specific rollback (`/valuation` fix, 2026-12-27)

If `/valuation` regresses on `v59`:

1. **Revert image tag** — change `local/telegram-digest:v59` → `local/telegram-digest:v58`
   in `manifests/telegram/cronjob.yaml` (×2) and `manifests/telegram/deployment.yaml`.
2. **Revert schema DDL** — if `lbo` column needs removing, re-run the Schema 25
   job after restoring the `CREATE OR REPLACE VIEW` form (before the `DROP VIEW CASCADE`
   edit). `v58` does not reference `lbo`, so the view can stay as-is; the column is
   harmless extra storage.
3. **Apply** — `kubectl -n market-data apply -f manifests/telegram/cronjob.yaml
   manifests/telegram/deployment.yaml`
4. **Verify live spec** —
   `kubectl -n market-data get cronjob telegram-digest -o
   jsonpath='{.spec.jobTemplate.spec.template.spec.containers[0].image}'`
   must print `local/telegram-digest:v58`.
5. **Verify pod** — `kubectl -n market-data rollout status deploy/telegram-bot` and
   `kubectl -n market-data logs -l app=telegram-bot` — expect `listening as @Marketfredbot`
   with no `UndefinedColumn` / `not enough values to unpack`.
6. **Suspend misbehaving CronJob** (mid-investigation only) —
   `kubectl -n market-data patch cronjob telegram-digest -p
   '{"spec":{"suspend":true}}'` — and **unsuspend** after fix (§7 checks for leftovers).

Rollback does **not** require rebuilding v58 — it is already imported on pi1 and
archived on TX2 (`telegram-digest-v58.tar.gz` in `SHA256SUMS.all`).

## 6. Record + push (every deploy)

1. Docs in the same session: image-tag tables (ops manual §3, architecture),
   the feed/bot doc header, `pending-tasks.md` (✅ + date), new failure modes
   → §8. A change not written down did not happen.
2. Gates again (`workloads.py --check` + `tests/run-all.sh`), conventional
   commit (`commit-and-changelog` skill), push over SSH.

## Worked example — telegram-digest v34, 2026-10-30

v33 was built, archived and imported on pi1 but never applied; the in-image
hash check (§3.4) showed its `stocks.py`/`bot.py` predated commit 36e6529 →
tag burned. v34: bumped 3 manifests + 4 docs, gates green (47 CronJobs
consistent, all tests), fresh `tg-build` on TX2, build 8 s warm, all 8 in-image
hashes = HEAD, tarball #79 archived + SHA256SUMS regenerated, imported on pi1
only (22 s), pi2 pre-flight 2.48 (< 3, proceeded), applied cronjobs → verified
live tags, applied deployment → rolled in ~10 s, new pod log clean. No digest
canary (telegram caveat above); owner-side `/sp500` is the functional check.
