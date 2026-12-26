# ADR 0033: N100 Control Plane Stability & Alerting Improvements

**Date:** 2026-12-23
**Status:** Accepted
**Context:** Cluster-wide outage 2026-12-23 02:30–20:40 IST (18 hours) caused by k3s control plane failure on N100 (minipc), generating 72+ Telegram alerts via nodewatch.sh every 5 minutes.

## Root Cause (Evidence-Based)

| Evidence | Observation |
|----------|-------------|
| **Pipeline heartbeat** | Last check at 2026-12-22 21:00 UTC (02:30 IST) for all 16 feeds |
| **Job runs table** | Zero cronjob executions from 21:10 UTC to 15:10 UTC (18-hour gap) |
| **K8s events** | Cluster-wide "Starting kubelet" at ~06:22 UTC (11:52 IST) — all pods recreated |
| **Node conditions** | pi2/pi3 Ready transition at 00:26 UTC (05:56 IST); tx2 at 05:27 UTC (10:57 IST) — recovery times |
| **TimescaleDB/LLM gateway** | Both restarted at 06:22 UTC with restartCount=0 (fresh pods) |
| **nodewatch.sh logs** | Alerts every 5 min: k3s-api down → all workers k8s=NotReady; pi2 ping=DOWN at 08:30 IST |

**Primary cause:** N100 (minipc) runs **both k3s control plane AND Coolify Docker** on same bare metal. Documented risk: "a Coolify/Docker restart, upgrade or reboot of the N100 takes the API down with it" (node-roles.md). No HA, no resource isolation, iptables conflicts.

**Compounding factor:** pi2 power/thermal instability (documented undervoltage 0xd0005, shared PSU with pi1/pi3, PSU replacement declined 2026-12-22) caused pi2 to go ping=DOWN during extended outage.

## Immediate Action Plan

| Priority | Action | Effort | Risk Reduction | Owner | Target Date |
|----------|--------|--------|----------------|-------|-------------|
| **P0** | Move Coolify off N100 → pve2 | 2–4 hrs | Eliminates #1 instability cause (shared host contention) | ahy | 2026-12-26 |
| **P0** | Add k3s watchdog cron on minipc | 30 min | Auto-recovers API in <2 min if process dies | ahy | ✅ 2026-12-25 |
| **P1** | Deploy kube-state-metrics + Prometheus rules | 1–2 hrs | Replaces nodewatch with proper alerting; covers pod/container/node metrics | ahy | ✅ 2026-12-25 |
| **P1** | Configure Alertmanager grouping/inhibition | 1 hr | Reduces alert spam 10x (group control plane → workers, inhibit worker alerts when API down) | ahy | ✅ 2026-12-25 |
| **P2** | Set up Vostro as secondary watcher (AR-12) | 2–3 hrs | Covers site-wide power/uplink loss; pi0 is single point of failure for alerting | ahy | 2026-01-15 |
| **P3** | Evaluate k3s HA (3 control planes vs external DB vs status quo) | 1–2 days | Decision recorded 2026-12-25: keep single CP + watchdog + move Coolify to pve2 | ahy | ✅ 2026-12-25 |

## Alerting Improvements (P1 Detail)

### Current nodewatch.sh Problems
- Runs every 5 min → 288 checks/day
- No alert grouping: 4 workers + API = 5 lines per alert
- Only 6-hour reminder deduplication → 72 alerts for 18-hour outage
- Single alert path (pi0); no coverage if pi0 dies
- No recovery notification (only sends on state change)

### Target: Prometheus + Alertmanager on pi3 (existing)
1. **Deploy kube-state-metrics** (cluster-wide metrics)
2. **Add node-exporter** to all nodes (already have llm-node-exporter DaemonSet in llm ns)
3. **Critical alert rules:**
   - `KubeAPIServerDown` (no 6443 response for 2m)
   - `KubeNodeNotReady` (node NotReady for 5m)
   - `KubePodCrashLooping` (restart loop)
   - `KubePersistentVolumeFilling` (PVC > 80%)
4. **Alertmanager config:**
   ```yaml
   route:
     group_by: ['alertname', 'cluster']
     group_wait: 30s
     group_interval: 5m
     repeat_interval: 4h
     receiver: 'telegram'
     routes:
     - match:
         alertname: KubeAPIServerDown
       continue: true
       receiver: 'telegram-critical'
     - match:
         alertname: KubeNodeNotReady
       inhibitor: KubeAPIServerDown  # suppress worker alerts when API down
   inhibitors:
   - source_match:
       alertname: KubeAPIServerDown
     target_match:
       alertname: KubeNodeNotReady
     equal: ['cluster']
   ```
5. **Telegram templates** with runbook links:
   ```gotemplate
   {{ range .Alerts }}
   🚨 {{ .Labels.severity | upper }}: {{ .Labels.alertname }}
   Cluster: {{ .Labels.cluster }}
   {{ if .Annotations.runbook }}Runbook: {{ .Annotations.runbook }}{{ end }}
   {{ if .Annotations.dashboard }}Dashboard: {{ .Annotations.dashboard }}{{ end }}
   Started: {{ .StartsAt.Format "2006-01-02 15:04 MST" }}
   {{ end }}
   ```

### nodewatch.sh Quick Fix (Can Deploy Today)
Edit `/usr/local/bin/nodewatch.sh` on pi0:
- Aggregate worker failures under control plane failure
- Exponential backoff: 5m → 15m → 1h → 6h → 24h
- Send recovery notification
- Add `--quiet` mode for cron

## Prevention: Architectural Fixes & P3 HA Evaluation (2026-12-25)

### Decision: Keep Option A (Single `minipc` Control Plane + Watchdog + Move Coolify to `pve2`)

After evaluating all three control-plane architectures against the actual cluster inventory, failure history, and homelab constraints, **we keep a single k3s control plane on `minipc` (N100) hardened by `k3s-watchdog.sh` + Prometheus/Alertmanager + moving Coolify off N100 to `pve2`**. Neither Option B nor Option C justifies its failure modes or cost in this homelab.

### Side-by-Side Comparison

| Dimension | Option A: Single CP (`minipc`) + Watchdog + Coolify off N100 *(Chosen)* | Option B: External Datastore (Postgres on `tx2`) *(Rejected)* | Option C: 3-Node Embedded etcd HA *(Deferred)* |
|---|---|---|---|
| **Hardware cost** | **$0** (existing N100, 4C / 16 GB / 1 TB NVMe) | **$0** | **$250–$400+** (2 additional always-on x86_64 N100-class boxes + switch ports + ~15–25 W extra idle power) |
| **Operational complexity** | **Low** — single SQLite/kine `state.db`, nightly `pull-k3s-backup.sh` to workstation + `pi3`, rehearsed restore RTO ~2–3 s to API ready | **High / Broken** — introduces circular boot dependency or requires moving Postgres off k3s onto EOL `tx2` host | **High** — Raft quorum (2-of-3), VIP/LB (`kube-vip`/HAProxy) for `:6443`, etcd compaction/snapshots, 3× OS/k3s upgrade surface |
| **Survives k3s process crash** | **Yes (<2 min)** via `k3s-watchdog.sh` (`*/2`) | Only if API process restarts (no better than Option A without a 2nd server) | **Yes (0 s)** — automatic leader failover |
| **Survives N100 hardware / NVMe failure** | Manual restore from daily backup onto replacement host (RTO ~30–60 min, RPO ≤ 24 h) | Still loses API until replacement server boots (unless paired with 2+ servers + VIP) | **Yes** — survives loss of 1 control plane |
| **Survives mains power loss** | No (ADR 0019: no UPS) | No (ADR 0019: no UPS) | **No** (ADR 0019: no UPS; simultaneous power loss can still require `--cluster-reset`) |
| **Eliminates #1 outage root cause** | **Yes** (P0 moves Coolify Docker/iptables off N100) | No | Partial (still needs Coolify separated) |
| **Eliminates cluster's biggest SPOF?** | No — `timescaledb-0` on `tx2` remains single-node | **Makes it worse** — couples CP availability to the EOL `tx2` host | No — `timescaledb-0` on `tx2` and mains power remain SPOFs |

### Why Option B (External Datastore on `tx2`) Is Rejected
1. **Bootstrap deadlock:** `timescaledb-0` is a Kubernetes `StatefulSet` inside the cluster (`timescaledb.market-data.svc.cluster.local:5432`). After a cold boot or power outage (ADR 0019: no UPS), `k3s server` cannot start because CoreDNS and the `timescaledb-0` pod cannot be scheduled until the k3s API server is already up.
2. **Worse SPOF even if host-installed:** Moving Postgres outside k3s onto `tx2` bare metal ties the entire control plane to an **EOL JetPack 4.6 / Ubuntu 18.04 / kernel 4.9** host with a 28 GB eMMC (87% full) and USB SSD — the exact host AR-10 already tracks migrating the database *off* of. And without a second k3s server + VIP, it still provides zero API-server HA.

### Why Option C (3-Node Embedded etcd HA) Is Deferred
1. **No existing nodes are eligible control planes #2 and #3:**
   - `pi1`/`pi2`/`pi3`: **1 GB RAM** — embedded etcd + API server historically swap-thrashed `pi2` under agent storms (the exact reason CP moved off `pi2` on 2026-11-16). Also arm64, incompatible with pinned amd64 workloads on `minipc` (`grafana`, `openbb-api`, 9 OpenBB CronJobs).
   - `tx2`: EOL cgroup v1, pinned at **k3s v1.35.3** — cannot join a v1.37 embedded etcd quorum.
   - `orin1`/`orin2`: removed from k3s (2026-12-14) for standalone GPU voice/robotics; `orin2` may go mobile.
   - `vostro1`/`vostro2`: remote site in another country over Tailscale WAN — unacceptable RTT for etcd Raft consensus (runs its own separate cluster).
   - `workstation`: interactive desktop/GPU box, not an always-on cluster appliance.
2. **Poor homelab ROI:** Running workloads (`timescaledb`, `telegram-bot`, `marketview`) stay up during brief CP restarts, and daily batch CronJobs self-heal via 5-day fetch windows. Paying $250–$400+ and 3× upgrade/quorum maintenance for zero-second API failover while the cluster has **no UPS (ADR 0019)** and a **single-node DB on `tx2`** buys very little real end-to-end availability.

### Revisit Triggers for Option C
Re-open 3-node HA only if **all** of the following become true:
1. Two additional always-on, local-LAN `x86_64` hosts (≥ 4 GB RAM, SSD) are already on hand without dedicated purchase solely for k3s HA.
2. The cluster's bigger SPOFs — mains power (UPS) and single-node TimescaleDB on `tx2` — are addressed, **or** the home cluster takes on SLA-bound user-facing workloads (which currently belong on `pve2` per `PLACEMENT.md`).

### Option A Hardening Status
- ✅ `k3s-watchdog.sh` (`*/2` cron on `minipc`): live 2026-12-25.
- ✅ `kube-state-metrics` + Prometheus `KubeAPIServerDown`/`KubeNodeNotReady` + Alertmanager inhibition: live 2026-12-25.
- ✅ Nightly `pull-k3s-backup.sh` (workstation + `pi3`) with v1.37 restore rehearsal verified.
- 🔶 **Remaining P0:** move Coolify off `minipc` → `pve2` (eliminates host Docker/iptables contention).
- 🔶 **Remaining P2:** remote Vostro secondary watcher (AR-12, covers `pi0` + site-wide power/uplink loss).

## Monitoring Gaps to Close (from node-roles.md AR-12)

| Gap | Current | Target |
|-----|---------|--------|
| **Second watcher host** | pi0 only (LAN) | Vostro (remote, Tailscale) pings home nodes + API |
| **pi0 failure coverage** | None (alert path dies with pi0) | Vostro covers pi0 loss |
| **Site power/uplink loss** | Invisible to pi0 | Vostro detects via Tailscale unreachable |
| **Backup pull monitoring** | nodewatch.sh checks stamps | Prometheus rule on `pg-backup` job success + stamp age |

## Verification Checklist

After each action:
- [ ] P0 watchdog: Simulate `systemctl stop k3s` → auto-restart < 2 min
- [ ] P0 Coolify move: Verify pve2 Coolify runs apps; N100 only k3s + systemd
- [ ] P1 Prometheus: `KubeAPIServerDown` fires in < 2 min of API loss
- [ ] P1 Alertmanager: Worker NotReady alerts inhibited when API down
- [ ] P1 Alert count: 18-hour outage → ≤ 5 alerts (not 72)
- [ ] P2 Vostro: Receives alert when pi0 powered off
- [x] P3 HA eval: Decision documented with cost/benefit (2026-12-25 — keep Option A; Option B rejected for bootstrap deadlock / EOL tx2 SPOF; Option C deferred with revisit triggers)

## Related Docs
- `docs/node-roles.md` — node roles, power risks, AR-12
- `docs/market-data-pipeline-operations-manual.md` §8 (failure runbook), §9 (backup/restore)
- `docs/pending-tasks.md` — AR-12 (second watcher), tracker items
- `PLACEMENT.md` — workload placement rules (Coolify on pve2, not N100)

## Changelog
- 2026-12-23: Created from 2026-12-23 outage analysis
- 2026-12-25: Recorded P3 k3s HA evaluation & decision (keep Option A: single N100 CP + watchdog + move Coolify to pve2; Option B rejected; Option C deferred with revisit triggers); updated P0/P1 completion dates
- 2026-12-26: Codified cluster Prometheus + Alertmanager in `manifests/monitoring/{prometheus-cluster,alertmanager-config}.yaml` (persistent TX2 SSD TSDB 15d/2GB, `external_labels: {cluster: pi-cluster}`, `kube-state-metrics` + `kubernetes-apiservers` scrapes, 5 `k8s-cluster-alerts` incl. `KubeJobFailed`, `KubeNodeDiskFilling`, fixed `llm-prometheus-sd` SA binding and `voice-services` Telegram token); wired Prometheus datasource + `cluster-infra` dashboard into Grafana, hardened Grafana `execErrState`/`noDataState`, and deployed `nodewatch.sh` exponential backoff (15m→1h→6h→24h) on `pi0`