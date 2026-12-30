# Coolify on vostro1 (headless)

**Status**: ✅ Installed and running (2026-12-30).

## Decision

| Question | Decision |
|----------|----------|
| Orchestrator | **None — no k3s on the Vostros.** Vostros are remote-site machines in another country over Tailscale WAN; unsuitable for etcd Raft and already excluded from the cluster (node-roles.md). |
| Container surface | **Coolify's official install script**, not hand-rolled Docker Compose. The script pulls and manages its own Compose stack under `/data/coolify/source`. |
| Host | **vostro1** (`sailu-debian`), headless Debian 13 (trixie), 8 GB RAM, remote site, over Tailscale (`vostro1`; address in `.hosts.env`). Experiments/home apps only — production SaaS stays on the pve2 Coolify VM per `02-PLACEMENT.md`. |

## Install summary (completed 2026-12-30)

| Step | Result |
|------|--------|
| Host verified | Debian 13, Docker 29.10.1, Compose plugin v5.8.1, `sailaja` in `docker` group, Tailscale connected (`vostro1`), ports 80/443 free |
| Install script | `curl -fsSL https://cdn.coollabs.io/coolify/install.sh \| bash` as root — all 9/9 steps passed, 44.8s |
| Version | Coolify v4.7.13 |
| Log | `/data/coolify/source/installation-20261230-095234.log` |
| Access | `http://<VOSTRO1_TAILNET_IP>:8000` (Tailscale; see `.hosts.env`) — create admin user on first visit (HTTP on 8000; do not use https://) |
| Backup | `/data/coolify/source/.env` — copy to a safe place outside this server (password manager) |

Running containers (healthy):

| Container | Status | Ports |
|-----------|--------|-------|
| coolify | healthy | 8000/tcp (host 8000→8080) |
| coolify-db | healthy | 5432/tcp |
| coolify-redis | healthy | 6379/tcp |
| coolify-sentinel | healthy | — |
| coolify-proxy | healthy | 80/tcp, 443/tcp, 8080/tcp |
| water-atlas | up | host 8081→80 (pre-existing) |

## Post-install notes

- **Backups**: Coolify has built-in backups (applications, databases, volumes). vostro1 is also the AR-10/AR-11 off-site `restic` target — keep Coolify's data (`/data/coolify`) separate from the restic repository directory and watch disk space (8 GB).
- **No UPS** at the remote site (ADR 0019) — accept reboot risk; enable Coolify's system services so the stack comes back after a power loss.
- **Updates**: re-run the official install script (it is idempotent) or use Coolify's built-in self-update; do not edit `/data/coolify/source/docker-compose.yml` by hand.
- **Access**: headless, no GUI. Administer via the Coolify web UI over Tailscale, or `docker` on vostro1 over SSH. Note: `docker compose -f /data/coolify/source/docker-compose.yml ps` is not the right check — Coolify generates its own Compose project; use `docker ps` instead.

## Related

- `node-roles.md` — Vostros role: off-site encrypted backups, site-down watcher (AR-12), restore drills; now also Coolify on vostro1.
- `0033-control-plane-stability-and-alerting.md` — Vostros excluded from k3s HA options (WAN RTT unacceptable for etcd Raft).
- `02-PLACEMENT.md` (outside this repo) — production SaaS on pve2 Coolify VM; experiments/home apps may use vostro1 Coolify.
