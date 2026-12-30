# Node roles — who runs what, and who is responsible for what

> **Purpose:** one place that answers "what does each machine do, what breaks if it dies, and what must I
> never do to it". Detail stays in the linked docs; this file is the index per node.
> **Last verified: 2026-12-29** — live `kubectl`: k3s-cp (N100, bare metal; node `minipc`) is the control plane (tainted `CriticalAddonsOnly=true:NoExecute`); workers pi1/pi2/pi3/tx2 Ready against k3s-cp (kubelet memory protection F6 active on pi1/pi2/pi3). Orins removed from k3s 2026-12-14; both **UP** (9–13 d uptime) running voice-services standalone (no k3s). **47 CronJobs** in manifests and live cluster, 0 suspended (18 on `data:v24` after deleting `sdmx-fetcher` + `edgar-fetcher`, adding ECB/BoE/BoJ rates to `rates-fetcher`, adding weekly `classifier-loop` + `nifty-membership-india`, and migrating 5 heavy pure-DB Pi jobs to `local/marketdata-rust:v3` per ADR 0034; 5 on `local/marketdata-rust:v3`, 11 on `light:v5`, 9 OpenBB on `minipc` via `local/marketdata-openbb:v3`, 2 on `telegram-digest:v59`, `sentiment-scorer` on `ml:v3`, `pg-backup`). `grafana` (persistent `/var/lib/market-data/grafana`, 17 provisioned dashboards), `loki` (`grafana/loki:3.1.0`, `llm` ns), `openbb-api` (`:6900`), and `kube-state-metrics` (`llm` ns) run pinned on `minipc`; `llm-prometheus` runs pinned on `tx2` (persistent `/mnt/tx2-ssd/prometheus-data`, 15d/2GB retention, 9/9 targets up, 14/14 rules ok); `alertmanager` runs pinned on `pi3`; `marketview:v19` is tailnet-exposed on `pi1`; `fluent-bit` DaemonSet runs 5/5 in `llm` ns.
> **2026-12-22 workload rebalance:** Grafana moved pi3 → minipc/N100; Telegram bot moved pi2 → pi1; alertmanager moved pi2 → pi3 (`llm-prometheus` later pinned to `tx2` for SSD persistence and 1 GB Pi safety); NVIDIA device plugin daemonset removed (Pi 3s have no GPU). Persistent journald enabled on pi1/pi2/pi3. Cluster ping monitor runs every 5 min on minipc with Telegram alerts to the owner chat.
> **TX2:** root disk cleaned 95% → 87% (2026-12-22). k3s-agent manually stopped 18:29 EST during disk cleanup, restarted 18:37 EST; node Ready again.
> **pi1/pi3:** both recovered from Dec 21 brownout/outage; loads now 0.32 / 0.52 (down from 16–20 crash levels). PSU replacement **declined by user** — brownout risk remains if load climbs.
> Not re-verified: per-Pi thermal detail, TX2 fixed config re-verification (ops manual §2 still to do).
> No IP addresses here (AGENTS.md rule 8): node names only; real values live in the gitignored `.hosts.env`.

## 1. At a glance

| Node | Hardware | In k3s? | Primary job | Pinned workloads | If it dies |
|---|---|---|---|---|---|
| **pi0** | Pi 1 B+, 512 MB, SD | **No** | LAN DNS (Pi-hole + unbound), out-of-cluster watcher | none (not a k8s node) | LAN ad-block DNS gone; the dead-man's switch goes silent |
| **k3s-cp** (node `minipc`, N100 bare metal) | N100 mini PC, 4 cores / 16 GB shared with Coolify (Docker), amd64 | **Control plane** | k3s server (API, scheduler, datastore, CoreDNS) + host `kronos-inference` (`:8081`) + `k3s-watchdog.sh` (`*/2`) | `grafana`, `loki` (`llm` ns), `openbb-api` (`:6900`), `kube-state-metrics` (`llm` ns), plus 9 OpenBB jobs (`local/marketdata-openbb:v3`, amd64, via `CriticalAddonsOnly` toleration) | Cluster loses API + Grafana + Loki + OpenBB API/fetchers + k8s metrics; restore from k3s control-plane backup (ops manual §9) |
| **pi1** | Pi 3 B, 1 GB, 233 GB SSD | Worker | Telegram bot + marketview host; general ingestion pool | `telegram-bot`, `telegram-digest`, `telegram-alerts`, `marketview` | Bot stops answering; digest/alerts not sent; unpinned jobs land on pi3/orin2. PSU replacement **declined by user 2026-12-22** — brownout risk remains if load climbs (current load 0.32, mem ~500 MB avail). Power supply replaced 2026-10-14; 24h acceptance PASSED 2026-10-20. Persistent journald enabled 2026-12-22. |
| **pi2** | Pi 3 B+, 1 GB | Worker (after control-plane move) | CPU jobs fallback; formerly the control plane | none (uncordoned 2026-12-22; runs llm-redis 2x + minio) | Unpinned jobs land here if image imported; pi2 no longer holds cluster API (see §4) |
| **pi3** | Pi 3 B, 1 GB, SSD | Worker | pg-backup + alertmanager; general ingestion pool | `pg-backup` (**Recovered 2026-12-22** — was NotReady since 2026-12-21 06:51 UTC; shared power path with pi1 down 07:31), `alertmanager` | Grafana moved to minipc/N100 2026-12-22 (freed ~300 MB); `llm-prometheus` runs on `tx2`. Unpinned jobs land on pi1/pi2. Persistent journald enabled 2026-12-22. PSU replacement **declined by user 2026-12-22**. |
| **tx2** (`ahytx2-desktop`) | Jetson TX2, 7.7 GB, eMMC + 224 GB SSD | Worker (tainted `gpu=true`) | **The database**, NLP jobs, LLM gateway, Prometheus, image build host | `timescaledb`, `llm-gateway` (ns `llm`), `llm-prometheus` (ns `llm`, `/mnt/tx2-ssd/prometheus-data`), `llm-redis` (ns `llm`), `sentiment-scorer`, `headline-ner` | **Every pipeline write fails** (DB down); data is safe on the Retain PV |
| **orin1** | Jetson Orin Nano, 8 GB, 932 GB SSD, 1×GPU | **Standalone** (not in k3s) | **STT standalone** (whisper.cpp GPU on port 8000) | Native `whisper-server` via systemd | **UP** (verified 2026-12-26 via `collect-node-stats.sh`, ~9 d uptime) |
| **orin2** | Jetson Orin Nano, 8 GB, 476 GB SSD, 1×GPU | **Standalone** (not in k3s) | **TTS standalone** (Piper GPU on port 8001) | Docker + `--runtime=nvidia` via systemd | **UP** (verified 2026-12-26 via `collect-node-stats.sh`, ~13 d uptime) |

### 1b. Target layout (applied 2026-11-16; §1 above is the live state)

| Node | Role | What changed |
|---|---|---|
| **k3s-cp** (node `minipc`) | k3s control plane only | k3s server installed directly on the N100's Ubuntu 26.04 (bare metal, no Proxmox/VM; Coolify runs alongside in Docker), tainted `CriticalAddonsOnly=true:NoExecute` (amd64: never runs marketdata pods). pi2's `state.db` + token + TLS restored onto it. |
| **pi2** | Worker, CPU jobs | Stopped being the control plane; uncordoned; k3s-agent repointed to k3s-cp (K3S_CP_IP:6443) |
| **pi1, pi3** | Workers, CPU jobs + pinned workloads | k3s-agent repointed to k3s-cp |
| **4th Pi 3** (870 EVO boot) | Worker, CPU jobs | New; joins after the control-plane move |
| **tx2** | TimescaleDB, `llm-gateway`, image builds | Keeps all workloads (DB, NLP jobs `sentiment-scorer`, `headline-ner`, LLM gateway, image builds) — AR-10 on hold |
| **orin1** | GPU only: voice (STT/TTS) + market-data inference | Reserved for `stt-service`/`tts-service`; later market-data inference (sentiment-scorer, headline-ner, embeddings) per AR-10 |
| **orin2** | GPU only: voice (STT/TTS) + robotics | Floating jobs leave; may go mobile without affecting the cluster |
| **Vostros** (remote, not in k3s) | Off-site encrypted backups, site-down watcher, restore drills | New (AR-11, AR-12); **vostro1** additionally runs headless Coolify v4.7.13 (experiments/home apps) — installed via official Coolify script, no k3s, no hand-rolled Compose; `http://<VOSTRO1_TAILNET_IP>:8000` (see `.hosts.env`) |

Both Orins were to get the soft taint `gpu=orin:PreferNoSchedule` (CPU jobs prefer the Pis but may overflow onto an
Orin). **Live since 2026-11-16 the taint is the hard `gpu=orin:NoSchedule`** (verified 2026-11-19): nothing overflows,
and the image obligation for floating jobs is pi1 + pi2 + pi3 only. Order and steps: `pending-tasks.md` (control-plane migration ✅, Orins GPU-only, 4th Pi, AR-10/11/12) and
the workspace `hardware/ROADMAP.md` + `hardware/CONTROL-PLANE-MIGRATION.md`.

## 2. Per node

### pi0 — DNS + watcher (not a cluster node)
- **Does:** Pi-hole v6 + unbound for the LAN (DNS on :53, admin web on :80/:443); Tailscale (joined 2026-10-11,
  `--accept-dns=false --accept-routes=false` so it never rewrites its own resolver).
- **Host jobs (root cron, every 5 min):**
  - `/usr/local/bin/node-stats-log.sh` → `/var/log/node-stats/stats.csv` (ADR 0011). Fixed 2026-10-11 — the crontab was empty.
  - `/usr/local/bin/nodewatch.sh` → pings the cluster hosts (pi0..pi3, tx2, k3s-cp) + TCP-probes the k3s API at
    `k3s-cp:6443`, Telegram message only on state change with exponential backoff (ADR 0033). Deployed 2026-10-11; updated 2026-11-16 to
    probe k3s-cp after the control-plane move; sends alerts via the `telegram-alerts`
    bot; secrets in `/etc/nodewatch.secrets` (mode 600).
    It is the only alert path that does not live inside the cluster it watches (remote Vostro watcher mode `--remote` available per AR-12).
    `orin1`/`orin2` are standalone (removed from k3s 2026-12-14) and verified **UP** 2026-12-26 (~9–13 d uptime). Tracker §1.
- **Not responsible for:** anything in k3s. It does not run an agent.
- **Watch:** 512 MB RAM — keep it lean (no extra daemons). Past throttle flags `0x50000` seen before 2026-10-11;
  `0x0` since the reboot; 0 undervoltage events in `dmesg` at 08:41 UTC 2026-10-12 (up ~6 h). Power: on its own supply since ~02:30 UTC 2026-10-12 (was the shared multiport charger; tracker §1).
- **Live 2026-11-15:** up 28 d, load 1.57/0.74/0.48 (highest relative load of any host — it is the LAN's DNS for
  every device), 426 MiB RAM (269 MiB available), Pi-hole v6 listening on :53 (UDP+TCP v4).
- **Open:** DNS over the tailnet (Pi-hole `listeningMode` is `LOCAL`), dedicated PSU, router UDP 51820 forward.

### pi1 — Telegram + marketview + ingestion worker
- **Pinned (nodeSelector `kubernetes.io/hostname: pi1`):** `telegram-bot` Deployment (long-poll listener, owner + `bot_users`
  allow-list — ADR 0012), `marketview` Deployment (web app — ADR 0027, lives in the sibling repo `../marketview`),
  CronJobs `telegram-digest` (08:00 IST — `timeZone: Asia/Kolkata`) and `telegram-alerts` (02:45).
  Pinned so image imports are needed on one node only.
- **Unpinned jobs:** eligible for any of the **31 floating CronJobs** (§3.1) — **only if the image is imported on pi1** (no registry).
  Since 2026-11-19 orin2 is GPU-only (tainted `gpu=orin:NoSchedule`), floating work no longer lands on orin2 — pi1 and pi3 are the
  primary landing zones for floating jobs; pi2 is a valid fallback when its image is imported.
  `telegram-digest:v42` (2026-11-12) and `marketview:v14` on pi1 only (pinned).
- **Images on the node (2026-11-15, authoritative `ctr -n k8s.io images ls`):** pi1 holds the **full set** — `marketdata-data`
  v1–v8, `marketdata-light:v1`, `marketview` v1–v14, `screener` v10–v18 + v20–v28, `telegram-digest` v8–v22 + v34–v42,
  `yfinance-fetcher` v5/v6, `nse-fetcher` v4/v7, `fx-fetcher:v1`, `intraday-fetcher:v1`, `rates-fetcher:v1`,
  `yields-fetcher:v1`, `ta-compute:v1`, `news-fetcher:v1`, `rbi-fetcher:v1`, `fiidii-fetcher:v2`, `factors-fetcher:v1`,
  `fdi-watch:v1`, `research-fetcher:v1`, `pipeline-health` v4–v6.
  Old tags are kept for rollback — remove **one by one, by name**; never `--prune`
  (AGENTS.md rule 6; the 2026-10-18 prune incident).
  ⚠ **Use `ctr -n k8s.io images ls`, not the kubelet's `node.status.images`** — the kubelet list is an incomplete
  view (on 2026-11-15 it showed pi1 as *missing* `telegram-digest:v42` and `marketdata-light:v1`, both of which are
  present in containerd and in daily use).
- **Host jobs:** node-stats logger — root cron added 2026-10-11 (the crontab was empty; AR-12).
- **Live 2026-11-15:** up 28 d 13 h, load 0.73/0.64/0.62, 905 MiB RAM (378 MiB available), `throttled=0x0`,
  `/` at 8 % (17 G of 229 G).
- **Power (2026-10-14):** pi1 was the only Pi failing the power review (live undervolt + throttle `0x50005`, 36 dmesg events). Supply replaced 2026-10-14 (~02:30 UTC). Import stress test
  2026-10-14 06:19–06:21 UTC (116 MB screener:v10 tarball push + ctr import, load peaked 2.78): **`0x0` throughout, 0 dmesg undervoltage events**. 24 h acceptance PASSED 2026-10-20 — item CLOSED (tracker §1). Bulk imports on pi1 are now permitted, though it remains the tightest-RAM worker.
- **Also holds:** a leftover `screener:v9` tarball in the SSH user's home (tracker §1). Planned second copy of DB dumps (AR-11) — not done.
- **Watch:** accumulates undervolt events; was NotReady during the 2026-10-10 wedge. Agent runs with
  `--disable-apiserver-lb` (direct to the control plane).

### pi2 — worker (after control-plane move)
- **Does:** plain CPU worker for ingestion/jobs; no longer runs the k3s server. k3s-agent repointed to k3s-cp
  (`K3S_URL=https://k3s-cp:6443` → LAN IP `K3S_CP_IP`), uncordoned after the move.
  **Control-plane backup was taken from pi2 before the move** (pi2 `state.db` + token + TLS restored onto k3s-cp);
  recurring `pull-k3s-backup.sh` now targets k3s-cp, not pi2 — retarget per `hardware/CONTROL-PLANE-MIGRATION.md` step 5.1.
- **Scheduling:** uncordoned — workload pods may run on pi2 if its image is imported.
- **Rules (AGENTS.md rule 2):** never restart more than one agent at a time; if load > 3 sustained, follow ops manual §8
  cool-down first. k3s-cp's health now gates everything else, not pi2.
- **Power:** the node that showed live undervolt + throttle (`0xd0005`) and wedged ~16 h on 2026-10-09→10. On its own supply since ~02:30 UTC 2026-10-12. Power review PASS 2026-10-20 04:12 UTC. Heat flag `0x80000` (soft-temp since boot, no undervolt). Case removed 2026-10-20.
- **Host jobs:** node-stats logger — root cron added 2026-10-11 (crontab was empty; AR-12). Persistent journald enabled on pi2 2026-10-20.
- **Live 2026-11-16:** Ready worker against k3s-cp. `America/Los_Angeles` TZ — the CronJob controller's timezone
  (see §3.1) now runs on k3s-cp.

### pi3 — pg-backup + alertmanager + ingestion worker
- **Pinned:** CronJob `pg-backup` (01:30; dumps to a hostPath on pi3's SSD), the `restore-drill` Job
  (backups live on pi3's SSD), `alertmanager` Deployment.
  **Grafana moved to minipc/N100 on 2026-12-22** (freed ~300 MB on pi3; Grafana now runs on the amd64 16 GB control-plane node). `llm-prometheus` runs on `tx2` (persistent SSD storage).
- **Unpinned jobs:** a valid landing zone for all 31 floating CronJobs (§3.1) as long as the image is imported here.
  Since 2026-11-19 orin2 is GPU-only (tainted `gpu=orin:NoSchedule`), floating work no longer lands on orin2 — pi3 is a
  primary landing zone alongside pi1 and pi2. pi3 keeps the pg-backup role and holds the rollback image set
  (`marketdata-data` v1–v8, `marketdata-light:v1`, `telegram-digest` v34/v37/v42, `timescaledb`).
- **Responsibility:** the node-side copy of the DB dumps. `pg-backup` ran on schedule 2026-11-15 01:50 PST
  (`marketdata-2026-11-15.dump`, 539 MiB, `.sha256` sidecar at 01:52) — 28 dump files retained on the SSD.
  A second copy is pulled to the workstation with `ops-tools/pull-backups.py`; an off-site copy is still open (tracker §1, AR-11).
  Also holds the in-cluster **k3s control-plane backup** (`k3s-cp-backup-<date>.tar.gz`, mode 600, keeps 7) pushed
  nightly by `ops-tools/pull-k3s-backup.sh` to `~/k3s-cp-backups/` (pi3 user's home, dir 700 — deliberately NOT under the
  `/var/lib/market-data/backups` hostPath the backup pods mount) — a fast-path restore landing zone independent of the workstation copy.
- **Host jobs:** node-stats logger — was broken (empty `stats.csv`, empty crontab); root cron added 2026-10-11 (AR-12).
  Throttle flags `0x50000` (since boot, none live) on 2026-10-11.
- **Power:** its own supply since ~02:30 UTC 2026-10-12; review PASS — `0x0`, 0 `dmesg` undervoltage events. PSU replacement **declined by user 2026-12-22** — brownout risk remains if load climbs above ~15 (current load 0.52).
- **Also holds:** k3s control-plane backups (7 nightly archives). Persistent journald enabled 2026-12-22.
- **Live 2026-12-22:** up 16+ h, load 0.52/0.41/0.38, 905 MiB RAM (~347 MiB used, ~558 MiB available), `throttled=0x0`,
  temp 37.6°C, `/` at 12 % (25 G of 229 G). Recovered from Dec 21 outage (was NotReady since 2026-12-21 06:51 UTC).

### k3s-cp — control plane (N100 bare metal, node `minipc`)
- **Does:** k3s server — API on :6443, scheduler, controllers, datastore (kine/`state.db`), CoreDNS.
  Installed 2026-11-16 (k3s v1.36.4+k3s1, amd64; upgraded to v1.37.2+k3s1 on 2026-11-26) on the N100 mini PC; pi2's `state.db` + token + TLS restored onto it
  so existing agents keep trusting the CA without rejoining. Tainted `CriticalAddonsOnly=true:NoExecute` — amd64 host,
  must never run marketdata pods.
- **Host:** **bare metal, not a VM** — k3s server runs directly on the N100's Ubuntu 26.04 (hostname and
  Kubernetes node name `minipc`; `kubectl ... node minipc`, SSH user `minipc`). It sees the whole box (4 cores / 16 GB)
  and **shares it with Coolify** (Docker containers on the same host). Consequences: no Proxmox snapshot/`vzdump`
  safety net — `pull-k3s-backup.sh` is the only control-plane backup; a Coolify/Docker restart, upgrade or reboot of
  the N100 takes the API down with it; Docker and k3s both program iptables on this host, so don't flush rules.
  Coolify here is **experiments only** (decided 2026-11-16): production SaaS runs on the pve2 Coolify, and the N100 must
  never be added as a server to that Coolify (it would get root on the host holding the k3s CA keys + join token).
- **Scheduling:** tainted control-plane-only; no marketdata workloads schedule here.
- **Rules:** k3s-cp's health gates everything else. Never restart more than one agent at a time; if load > 3 sustained,
  follow ops manual §8 cool-down first.
- **Backup:** `ops-tools/pull-k3s-backup.sh` now targets k3s-cp (retarget from pi2 per
  `hardware/CONTROL-PLANE-MIGRATION.md` step 5.1). Workstation cron 03:30 local keeps 14 archives; pi3 keeps 7 as
  fast-path restore landing zone.
- **Live 2026-11-16:** Ready control-plane against k3s-cp. LAN IP `K3S_CP_IP` (agents reach it over LAN; no Tailscale
  in the cluster path).

### tx2 — database, NLP, gateway, build host
- **llm-gateway (2026-10-18):** the shared LLM gateway pod (namespace `llm`, ~650 MiB, its own `litellm` DB on the same TimescaleDB) — see `../llm-gateway`.
- **DB pod (2026-10-18):** QoS `Guaranteed` (1 CPU / 2 Gi requests = limits) + readiness probe (AR-4) — the kubelet
  evicts sentiment/NER pods before the database under memory pressure. Holds the image tarball store for every live image.
- **Pinned:** `timescaledb-0` StatefulSet (PV `timescaledb-tx2-ssd` on `sda4`, **Retain** — never delete casually),
  `llm-gateway` Deployment, CronJobs `sentiment-scorer` (00:15, FinBERT on CPU) and `headline-ner` (00:45, gazetteer
  matching → `headline_entities` and `headline_events`). Also the GPU smoke-test Pod (manual).
- **Scheduling:** label `hardware=gpu`, taint `gpu=true:NoSchedule` — only jobs that tolerate it land here, so unpinned
  CronJobs never do.
- **Build host:** all `local/*` images are built here (Docker, data-root on the SSD) and shipped as tarballs to the Pis
  (`/mnt/tx2-ssd/image-tarballs/`; the §6 cycle, `/rebuild`).
- **Fixed config — do not "clean up"** (ops manual §2): agent flags, containerd fragment, `/sbin/*tables-restore` wrappers,
  k3s pinned `v1.35.3+k3s1` (cgroup v1 ceiling), Docker `RequiresMountsFor=/mnt/tx2-ssd`, k3s containerd bind-mounted from
  the SSD. The node cannot run any pod without the USB SSD. Re-verify after ANY apt work.
- **Host jobs:** node-stats logger (also records `db_procs`, the DB-up signal) — root cron added 2026-10-11 (crontab was
  empty; AR-12).
- **Watch:** eMMC alert at > 85 % (**60 % after the 2026-10-10 move** — verified 2026-11-15 from inside `timescaledb-0`; `/dev/mmcblk0p1` 15.5 G used of 27.4 G, ~60 %); DB + 4 Gi scorer share 7.7 GB RAM. SSD (`/dev/sda4`, pgdata) at 16 % (23 G of 157 G).
- **GPU is NOT exposed to Kubernetes here:** the node carries the GPU-present label but advertises **no GPU
  allocatable capacity** — the NVIDIA device plugin runs only on orin1/orin2. TX2's GPU is reached through the GPU
  RuntimeClass path (GPU smoke test), not via device-plugin resource requests. Do not write a manifest that requests
  the NVIDIA GPU resource with `nodeSelector: hardware=gpu` — it will never schedule.
- **Live 2026-11-16:** Ready worker against k3s-cp (`K3S_URL` repointed from pi2 to k3s-cp). Disk checked: eMMC 60%, SSD 16%, load 0.2. **SSH key auth + passwordless sudo now configured** (`sudo -n` works without a sudo password). The fixed-config re-verification (ops manual §2) is still to do.

### orin1 — STT voice inference (standalone, removed from k3s 2026-12-14)

- **Does:** `stt-service` (Whisper `tiny` via faster-whisper on CPU) and `tts-service` (Piper),
  exposed inside the cluster only via ClusterIP Services (`stt-service.market-data.svc.cluster.local:8000`,
  `tts-service.market-data.svc.cluster.local:8001`).
- **Labels/taints (live):** `hardware=orin-gpu`, `tier=saas`, 1× GPU allocatable, taint **`gpu=orin:NoSchedule`**.
- **Status 2026-11-19: both services work end to end** (`stt-service:v3`, `tts-service:v2`). A sentence
  synthesized by `/speak` (OGG/Opus, the Telegram voice format) was transcribed back word for word by
  `/transcribe`. What the 2026-11-17 deployment actually was: `tts-service` crash-looped from the first minute
  (569 restarts — it called a Piper API that does not exist, and the file placed as the voice was not a Piper
  model and had no `.onnx.json` config), and `stt-service` answered every `/transcribe` with HTTP 500 (PyAV 19
  removed an argument faster-whisper 1.2.1 passes; pinned to `av==18.1.0`). The voice (`en_US-lessac-medium.onnx`
  + `.onnx.json`, 63 MB) is a hostPath at `/root/.local/share/piper/voices/` on orin1, not in the image.
  Both services accept an optional bearer token (`VOICE_API_TOKEN` from Secret `voice-api-token`, not created
  yet — tracker §1) and cap request size. **The bot uses `stt-service` for voice notes since `telegram-digest:v45`**
  (`tts-service` has no caller yet). Whisper's model is cached on the node (`/var/lib/voice/faster-whisper`,
  hostPath), so a restart needs no download.
- **Live 2026-12-26:** **UP** standalone (removed from k3s 2026-12-14; native `whisper-server` on `:8000` via systemd; ~9 d uptime). Previously down after 2026-11-27 power cut.
- **Monitoring (2026-11-19):** pi0's `nodewatch.sh` pings orin1 and orin2, and both run the `node-stats-log.sh`
  root cron (`/var/log/node-stats/stats.csv`, pulled by `collect-node-stats.sh`). Access is `ssh orin1` /
  `ssh orin2` from the admin workstation (key auth, `sudo -n`); `ops-tools/runcmd.py` has no password slot for
  them and does not need one.
- **Not responsible for:** TimescaleDB (stays on TX2), ingestion fetchers (run on Pis), Grafana. Orin is voice-only
  by design.
- **Resources:** Whisper `tiny` + CUDA on a 4 GB Orin Nano is workable but tight; 8 GB preferred. Voice models and CUDA
  context live in the container image, built on orin1 per §6 and distributed as tarballs.
- **Watch:** GPU memory is shared with system RAM on Orin Nano — do not co-locate other GPU workloads without re-checking RAM.

### orin2 — TTS voice inference + robotics (standalone, removed from k3s 2026-12-14)

- **Does:** GPU-only worker for voice (STT/TTS) + robotics. **No market-data CronJobs** — floating ingestion jobs run on pi1/pi3/pi2 (and the 4th Pi when it joins).
- **Labels/taints (live):** `hardware=orin-gpu`, `tier=saas`, 1× GPU allocatable, taint **`gpu=orin:NoSchedule`** — only GPU workloads that tolerate it schedule here.
- **Pinned:** none. Every pinned workload (tx2 GPU jobs, pi1 Telegram, pi3 Grafana/backup) stays where it is.
- **Image obligation:** None — orin2 runs no market-data CronJobs, so `marketdata-data`/`marketdata-light` image imports are not required on orin2.
- **Capacity:** 6 CPU / 7.6 GB RAM / 476 GB SSD — the most headroom of any worker, but reserved for GPU voice/robotics workloads.
- **Live 2026-12-26:** **UP** standalone (removed from k3s 2026-12-14; Piper GPU Docker container on `:8001` via systemd; ~13 d uptime). Previously down after 2026-11-27 power cut.
- **Monitoring (2026-11-19):** pi0's `nodewatch.sh` pings orin1 and orin2, and both run the `node-stats-log.sh`
  root cron (`/var/log/node-stats/stats.csv`, pulled by `collect-node-stats.sh`). Access is `ssh orin1` /
  `ssh orin2` from the admin workstation (key auth, `sudo -n`); `ops-tools/runcmd.py` has no password slot for
  them and does not need one.

## 3. Every scheduled job, by node

Two kinds of scheduled work exist: **Kubernetes CronJobs** (36, all in namespace `market-data`) and **host-level cron**
(on the machines themselves, outside k3s). *Verified live 2026-11-15.*

**Schedule timezone — read this before changing a cron expression.** Every CronJob names its zone in
`spec.timeZone` (since 2026-11-19; enforced by `tests/test_manifest_safeguards.py` `ExplicitTimeZone`): 34 use
**`America/Los_Angeles`** and two (`telegram-digest`, `llm-narrative`) use `Asia/Kolkata` (ADR 0009). So `0 23 * * *`
fires at 23:00 Pacific — 07:00 UTC in winter, 06:00 UTC in summer; the UTC instant of the 34 shifts an hour at each
DST change. `status.lastScheduleTime` is always reported in UTC.

**Why the zone is explicit — and why it is Pacific, not UTC.** A CronJob without `timeZone` follows the control
plane's clock. That was `America/Los_Angeles` on pi2; when the control plane moved to the N100 (2026-11-16) it became
UTC and all 34 schedules silently moved 8 hours. An earlier version of this section called that harmless. It was
not: `stock-prices` (23:30) and `yfinance-fetcher` (22:30) then ran in the Asian pre-open hours, where Yahoo no
longer returned the previous session's daily bar (the `sessions.py` guard drops the placeholder it returns
instead). From 11-16 to 11-19 Indian stock bars and Asian index closes (^N225, ^HSI, ^KS11) landed a day late; the
screener stamped Indian scores one day behind US scores, so everything that reads "the latest score date" saw US
names only — the prediction scorecard recorded **0 Indian snapshots** (662 a day before). The times were tuned for
Pacific (`manifests/_common/sessions.py`); **do not move a price-writer schedule into another market's pre-open
without re-testing that market's latest bar.**

**47 CronJobs in `manifests/` and live cluster (2026-12-29):** all 47 active, 0 suspended (`sdmx-fetcher` and `edgar-fetcher` deleted live + in repo 2026-12-25; ECB/BoE/BoJ rates added to `rates-fetcher` on `data:v24`; weekly `classifier-loop` + `nifty-membership-india` added; 5 heavy pure-DB Pi jobs migrated to `local/marketdata-rust:v3` per ADR 0034; `nse-fundamentals` unsuspended since 2026-11-15).

### 3.1 Kubernetes CronJobs — which node runs each

A CronJob is *pinned* when its manifest has a `nodeSelector`; otherwise it floats and the scheduler picks a worker that
has the image. **14 pinned + 33 floating = 47 CronJobs in `manifests/`.** Images are node-local (`imagePullPolicy: Never`, no registry — AGENTS.md
rule 6), so a floating job only works on a node that has imported its image.

| Node | CronJobs it runs | How |
|---|---|---|
| **tx2** | `sentiment-scorer` `15 0 * * *`, `headline-ner` `45 0 * * *` | pinned (`hardware: gpu` + toleration) |
| **pi3** | `pg-backup` `30 1 * * *` | pinned (`kubernetes.io/hostname: pi3`; dumps live on its SSD) |
| **pi1** | `telegram-digest` `0 8 * * *` (IST), `telegram-alerts` `45 2 * * *` | pinned (`pi1`) |
| **k3s-cp (`minipc`)** | 9 OpenBB jobs (`bls`, `cftc`, `deribit`, `finra`, `jodi`, `tmx`, `uscongress`, `usda`, `ustreasury`) | pinned (`kubernetes.io/hostname: minipc` + `CriticalAddonsOnly` toleration; `local/marketdata-openbb:v3`, amd64, 512Mi/2Gi) |
| **orin1 / orin2** | none | **Removed from k3s** (2026-12-14); now standalone systemd + Docker voice services |
| **pi1 or pi3 or pi2** | the 33 floating jobs (`arm64`) | valid landing zones (image must be imported) — floating work runs on pi1/pi2/pi3 only |
| **pi0** | none | not a k3s node |

Pinned jobs, last scheduled (UTC, 2026-11-16): sentiment-scorer 08:15 · headline-ner 08:45 · pg-backup 09:30
(`BACKUP-OK`, dump `marketdata-2026-11-15.dump` 539 MiB) · telegram-digest 02:30 · telegram-alerts 10:45.

**Floating jobs (33).** "Seen on" = the node of the retained pods. Every floating job's pods are on **pi1/pi3/pi2** as of 2026-12-14. Before 2026-11-13 they mostly landed on pi1/pi3; orin2 held the bulk from 2026-11-13 until floating jobs were moved off orin2 when it became GPU-only for voice/robotics (2026-11-19). Orin nodes were removed from k3s entirely on 2026-12-14. Floating jobs can reschedule to any of pi1/pi3/pi2 that hold the image. (`telegram-digest` is listed for completeness — it is the one pinned job in this table.)

| CronJob | Schedule (node-local) | Last scheduled (UTC, 2026-12-14) | Seen on |
|---|---|---|---|
| yfinance-fetcher | `30 22 * * *` | 12-14 06:30 | pi2 |
| fx-fetcher | `0 23 * * *` | 12-14 07:00 | pi2 |
| yields-fetcher | `15 23 * * *` | 12-14 07:15 | pi2 |
| rates-fetcher | `20 23 * * *` | 12-14 07:20 | pi2 |
| stock-prices | `30 23 * * *` | 12-14 07:30 | pi2 |
| news-fetcher | `45 23 * * *` | 12-14 07:45 | pi2 |
| rbi-fetcher | `0 7 * * *` | 12-14 15:00 | pi2 |
| nse-fetcher | `15 11 * * *` | 12-14 19:15 | pi2 |
| nse-fundamentals | `0 10 * * 0` | 12-14 18:00 | pi2 |
| fiidii-fetcher | `0 14 * * *` | 12-13 22:00 | pi2 |
| ta-compute | `30 0 * * *` | 12-14 08:30 | pi2 |
| news-embed | `0 1 * * *` | 12-14 09:00 | pi2 |
| pipeline-health | `0 1,7,13,19 * * *` | 12-26 10:05 | pi2 |
| ml1-anomalies | `0 14 * * *` | 12-14 10:00 | pi2 |
| classifier-loop | `0 13 * * 0` | weekly Sun (added 2026-12-26) | pi1/pi2/pi3 |
| stock-metrics | `0 2 * * *` | 12-14 10:00 | pi2 |
| stock-valuation | `10 2 * * *` | 12-14 10:10 | pi2 |
| stock-screener | `15 2 * * *` | 12-14 10:15 | pi2 |
| stock-report | `30 2 * * *` | 12-14 10:30 | pi2 |
| ml7b-per-symbol | `45 2 * * 6` | 12-14 10:45 | pi2 |
| prediction-tracker | `40 2 * * *` | 12-14 10:40 | pi2 |
| ml3-volatility | `0 3 * * *` | 12-14 11:00 | pi2 |
| llm-narrative | `40 7 * * *` (Asia/Kolkata) | 12-14 02:10 | pi2 |
| telegram-digest | `0 8 * * *` (Asia/Kolkata) | 12-14 02:30 | **pi1** (pinned) |
| accuracy-check | `30 12 * * 0` | 12-08 20:30 | pi3 (last run; next due Sun) |
| earnings-calendar | `0 12 * * 0` | 12-08 20:00 | pi3 (last run; next due Sun) |
| research-watcher | `0 13 * * 1` | 12-09 21:00 | pi3 (last run; next due Mon) |
| universe-refresh | `0 9 * * 0` | 12-14 17:00 | pi2 |
| intraday-fetcher | `10 * * * *` (hourly) | 12-14 19:10 | pi2 |
| factors-fetcher | `0 11 * * 1` | 12-02 19:00 | pi2 |
| membership-history | `30 11 2 * *` | 12-02 19:30 | pi2 |
| nifty-membership-india | `0 8 * * 1` | weekly Mon (added 2026-12-27) | pi1/pi2/pi3 |
| fdi-watch | `0 9 1 * *` (monthly) | 12-01 17:00 | pi2 |
| stock-fundamentals | `0 6 * * 6` | 12-14 14:00 | pi2 |

The weekly/monthly jobs (`accuracy-check`, `earnings-calendar`, `research-watcher`, `universe-refresh`, `factors-fetcher`,
`membership-history`, `fdi-watch`, `ml7b-per-symbol`, `stock-fundamentals`) only run on their weekday — a stale
`lastScheduleTime` on those is expected, not a missed run. Use `startingDeadlineSeconds` (already set on every job)
rather than the schedule age to spot a genuinely missed run.

Non-CronJob workloads: `timescaledb` StatefulSet (tx2), `llm-gateway` Deployment (tx2, namespace `llm`), `llm-prometheus` Deployment (tx2, namespace `llm`), `llm-redis` Deployment (tx2, namespace `llm`),
`grafana` Deployment (minipc, 17 dashboards), `loki` Deployment (minipc, namespace `llm`, `grafana/loki:3.1.0`), `openbb-api` Deployment (minipc, `:6900`), `kube-state-metrics` Deployment (minipc, namespace `llm`), `telegram-bot` Deployment (pi1, `v59`), `marketview` Deployment (pi1, `v19`, tailnet-exposed),
`alertmanager` Deployment (pi3, namespace `llm`), `llm-node-exporter` DaemonSet (all 5 nodes, namespace `llm`), `fluent-bit` DaemonSet (all 5 nodes, namespace `llm`, `fluent/fluent-bit:3.1.9`).
One-off Jobs (manual): `restore-drill` (pi3), `timescaledb-schema` (floating), backfills (floating), GPU smoke test (tx2).

### 3.2 Host-level cron and timers — outside k3s (root crontab unless noted)

| Node | Scheduled work |
|---|---|
| **pi0** | root cron `*/5`: `node-stats-log.sh` (stats CSV) and `nodewatch.sh` (liveness watcher → Telegram). `/etc/cron.d/pihole`: weekly `pihole updateGravity` (Sun, early morning) + daily log flush at 00:00. `/etc/cron.d/e2scrub_all`. |
| **pi1** | root cron `*/5`: `node-stats-log.sh`. `/etc/cron.d/e2scrub_all`. |
| **pi2** | root cron `*/5`: `node-stats-log.sh`. `/etc/cron.d/e2scrub_all`. |
| **pi3** | root cron `*/5`: `node-stats-log.sh`. `/etc/cron.d/e2scrub_all`. |
| **tx2** | root cron `*/5`: `node-stats-log.sh`. `/etc/cron.d/anacron` (+ Ubuntu daily/weekly: apport, update-notifier, etc.). |
| **orin1 / orin2** | **Removed from k3s (2026-12-14).** Now run standalone: `node-stats-log.sh` via root cron `*/5`; `stt-service` (orin1) and `tts-service` (orin2) as systemd + Docker services. Both **UP** (verified 2026-12-26 via `collect-node-stats.sh`, ~9–13 d uptime). |

All five Pis/TX2 also run the distro's daily jobs (logrotate — which rotates `stats.csv` weekly — man-db, dpkg) and systemd
timers (apt-daily, fstrim, e2scrub, tmpfiles). **Unattended upgrades are not installed** (checked on tx2 and pi2): the
apt timers only refresh package lists, so nothing upgrades itself — consistent with AGENTS.md rule 3.
**Root-crontab history:** until 2026-10-11 every host's root crontab was empty (the stats logger had never been
scheduled); fixed that day on all five (ADR 0011 amendment).

## 4. Dependencies and blast radius

- **DB (tx2) down** → every fetcher, the screener chain, Grafana panels, the bot's data commands all fail; data is safe.
- **Control plane (k3s-cp) down** → no API, no scheduling, CoreDNS gone; running pods keep running but nothing recovers.
- **pi3 down** → no nightly dump, no restore drill, and `alertmanager` stops routing Prometheus alerts (Grafana moved to `minipc` 2026-12-22).
- **pi0 down** → LAN DNS gone *and* the out-of-cluster alert path is silent (this is why a second watcher host is an open question — AR-12).
- **orin1/orin2 down** → no impact on market-data floating CronJobs (they run on pi1/pi2/pi3 — Orins removed from k3s 2026-12-14); only voice (STT/TTS) + robotics GPU workloads are affected (both UP standalone as of 2026-12-26).
- **Shared charger:** pi1/pi2/pi3 dropped together on 2026-10-10 while pi0 stayed up — the power supply is a single
  point of failure across all of them (tracker §1).
- **No registry:** an image missing on a node gives `ErrImageNeverPull`; keep the "which node has which image" list true.
- **Single image source of truth is now three nodes** (pi1, pi2, pi3). Every data/light image cycle must be imported on
  **all three**, or floating jobs start failing with `ErrImageNeverPull` on whichever node the scheduler picks.

## 5. Current state (live check 2026-12-26)

- **Nodes (2026-12-26):** k3s-cp (node `minipc`, N100 bare metal) is the control plane, Ready, tainted `CriticalAddonsOnly=true:NoExecute`;
  workers pi1/pi2/pi3/tx2 Ready against k3s-cp; orin1/orin2 **removed from k3s (2026-12-14)**, standalone systemd+Docker voice services;
  pi0 up (not a k3s node).
  Versions: server k3s-cp v1.37.2+k3s1; agents pi1/pi2/pi3 v1.37.2; tx2 pinned v1.35.3+k3s1 (cgroup v1).
- **CronJobs (47 CronJobs in `manifests/` and live cluster):** all 47 active, 0 suspended (`sdmx-fetcher` and `edgar-fetcher` deleted 2026-12-25; `classifier-loop` added 2026-12-26; `nifty-membership-india` added 2026-12-27); 18 data jobs on `local/marketdata-data:v24`, 5 heavy pure-DB jobs on `local/marketdata-rust:v3` (ADR 0034), 11 light jobs on `local/marketdata-light:v5`, **9 OpenBB jobs live on `minipc`** (`local/marketdata-openbb:v3`, 9/9 live canaries passed 2026-12-25), 2 telegram jobs on `local/telegram-digest:v59`, `sentiment-scorer` (`ml:v3`), `pg-backup`. All 47 CronJobs carry `NODE_NAME` Downward API telemetry (`job_runs.peak_rss_mb` + `node_name`, schema 34).
- **Running always-on pods:** `timescaledb-0` (tx2), `grafana` (`grafana/grafana:12.2.0`, minipc), `openbb-api` (`local/marketdata-openbb:v3`, minipc `:6900`), `loki` (minipc), `kube-state-metrics` (minipc, ns `llm`), `telegram-bot` (`local/telegram-digest:v59`, pi1), `marketview` (`local/marketview:v19`, pi1),
  `llm-gateway` (tx2, ns `llm`), `llm-prometheus` (tx2, ns `llm`), `llm-redis` (tx2, ns `llm`), `alertmanager` (pi3, ns `llm`), `llm-node-exporter` (5/5, ns `llm`), `fluent-bit` (5/5).
- **2026-12-24 incident closed (except owner F7 `velero/minio`):** `fetch-data` deleted live, Pi kubelet memory protection (F6) active on `pi1`/`pi2`/`pi3`, fresh DB dump (`marketdata-2026-12-25.dump`, 612 MB) and k3s backup landed, news/sentiment chain fresh (`2026-12-25`) — see `incident-2026-12-24-fetch-data-memory-cascade.md`.

## 6. Keeping this file true

Update when: a pin changes (manifest `nodeSelector`), a node is cordoned/un-cordoned, a host job is added to a Pi, an image
is imported on a new node, or hardware changes. `python3 ops-tools/workloads.py --check` covers CronJob/doc agreement but
not placement, so placement edits are manual.

See also: ops manual §2 (inventory + TX2 fixed config), §3 (workloads), §8 (failure runbook); ADR 0011; skill `node-power-health`; [`../../../04-cluster/hardware/CLUSTER-CAPACITY-AND-REUSE.md`](../../../04-cluster/hardware/CLUSTER-CAPACITY-AND-REUSE.md) (cross-project capacity and reuse rules for `minipc`, `pi1`–`pi3`, and `tx2`).
