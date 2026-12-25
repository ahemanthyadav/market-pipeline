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
| **P0** | Add k3s watchdog cron on minipc | 30 min | Auto-recovers API in <2 min if process dies | ahy | 2026-12-24 |
| **P1** | Deploy kube-state-metrics + Prometheus rules | 1–2 hrs | Replaces nodewatch with proper alerting; covers pod/container/node metrics | ahy | 2026-12-28 |
| **P1** | Configure Alertmanager grouping/inhibition | 1 hr | Reduces alert spam 10x (group control plane → workers, inhibit worker alerts when API down) | ahy | 2026-12-28 |
| **P2** | Set up Vostro as secondary watcher (AR-12) | 2–3 hrs | Covers site-wide power/uplink loss; pi0 is single point of failure for alerting | ahy | 2026-01-15 |
| **P3** | Evaluate k3s HA (3 control planes) | 1–2 days | True HA; requires 2 additional amd64 nodes or external datastore | ahy | 2026-03-01 |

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

## Prevention: Architectural Fixes

### Option A: Separate Control Plane from Coolify (P0, Chosen)
Move Coolify to pve2 (16 threads, 246 GB free, already production SaaS host).
- N100 becomes dedicated k3s control plane
- Coolify on pve2 manages production SaaS apps
- No iptables/Docker contention on control plane

### Option B: External Datastore for k3s (Alternative)
Use TimescaleDB on tx2 as k3s datastore:
```bash
k3s server --datastore-endpoint="postgres://timescaledb.market-data.svc.cluster.local:5432/k3s"
```
(k3s DB user/password injected via k8s Secret / env at runtime — never in the URL.)
- Survives k3s process restarts
- Only DB needs HA (already Retain PV on tx2 SSD)
- Simpler than multi-node HA

### Option C: k3s Embedded HA (P3)
3 control plane nodes (requires 2 more amd64 machines).
- True HA, but overkill for homelab
- Consider only if Option A + B insufficient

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
- [ ] P3 HA eval: Decision documented with cost/benefit

## Related Docs
- `docs/node-roles.md` — node roles, power risks, AR-12
- `docs/market-data-pipeline-operations-manual.md` §8 (failure runbook), §9 (backup/restore)
- `docs/pending-tasks.md` — AR-12 (second watcher), tracker items
- `PLACEMENT.md` — workload placement rules (Coolify on pve2, not N100)

## Changelog
- 2026-12-23: Created from 2026-12-23 outage analysis