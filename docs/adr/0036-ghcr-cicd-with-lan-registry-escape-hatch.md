# 0036. Optional GHCR CI/CD (Option 1) with LAN Registry Escape Hatch (Option 2)

- Date: 2026-12-31
- Status: accepted (opt-in per workload; `local/*` remains supported)
- Amends: [0004-no-registry.md](0004-no-registry.md)

## Context

ADR 0004 (2026-09-30) intentionally avoided a container registry when the cluster
consisted only of 3 RAM-starved Raspberry Pis and a TX2, noting:
*"Revisit if the cluster grows beyond 3 schedulable workers or builds outpace
distribution patience."*

Since then, the homelab has grown to 5 k3s nodes (`minipc`, `pi1`–`pi3`, `tx2`),
two CPU architectures (`amd64` on `minipc`/workstation, `arm64` on `pi1`–`pi3`/`tx2`),
and multiple active projects (`marketdata`, `marketview`, `market-analyst`,
`llm-gateway`, `indexlab`, `kids`, `water`, `voice-services`). Shipping every code
change via manual `docker save | gzip` → `scp` → detached `k3s ctr images import`
creates friction and spikes 1 GB Pi load during imports.

At the same time, cluster hard rules (`../../02-PLACEMENT.md`) remain binding:
- Home cluster is behind CGNAT (no inbound ports).
- Never expose `minipc` (k3s control plane) to internet-reachable SSH or remote
  management tools.
- Never store secrets, tokens, or real IP addresses in tracked files.

## Decision

Adopt **two-layer CI/CD using GitHub Container Registry (`ghcr.io`, Option 1)** as
the opt-in automated build/publish path, while keeping **Option 2 (self-hosted LAN
`zot` registry on `minipc`)** documented as a clean drop-in escape hatch:

1. **Cloud CI on every active repo (`ubuntu-latest`):**
   Automated lint, unit tests, YAML validation, and pinned `gitleaks` secret scans
   run on every push and pull request with zero cluster access and zero secrets.
2. **Container publishing via `ghcr.io/ahemanthyadav/<image>:<tag>`:**
   - Triggered on explicit `v*` / component tags or `workflow_dispatch` using the
     ephemeral `GITHUB_TOKEN` (`packages: write`).
   - Public repos (`market-pipeline`) use GitHub's native `ubuntu-24.04-arm`
     runners for `arm64` images (`marketdata-rust`, `marketdata-light`,
     `marketdata-data`, `marketdata-ml`, `telegram-digest`) and `ubuntu-latest`
     for `amd64` (`marketdata-openbb`) with unlimited free GHCR storage.
   - Private repos (`market-analyst`, `marketview`) publish to private GHCR
     packages pulled outbound over HTTPS via a read-only `ghcr-pull-secret`
     Kubernetes Secret (`read:packages` scope only), bootstrapped out-of-band by
     `ops-tools/setup-ghcr-pull-secret.sh`.
3. **Immutable tags stay mandatory:**
   Never deploy `:latest`. Every release uses an immutable version tag (`vN`) and
   also tags `sha-<short>` for traceability.
4. **Backward compatibility with ADR 0004:**
   Existing `local/*` (`imagePullPolicy: Never`) manifests and tarball procedures
   remain valid and untouched until each workload opts in. No big-bang migration.

## Consequences

- **Simpler CD & lower Pi import load:** Migrated workloads pull only changed
  layers over outbound HTTPS (`imagePullPolicy: IfNotPresent`), eliminating
  tarball transfers and `ErrImageNeverPull` drift across nodes.
- **Zero new cluster services today:** No registry daemon, disk GC, or
  `registries.yaml` rollout is required to start using automated CI/CD.
- **Trade-offs to monitor:**
  - Private GHCR free tier is 500 MB storage / 1 GB transfer per month — prune old
    private package versions (`market-analyst`, `marketview`) periodically.
  - `ghcr-pull-secret` uses a GitHub PAT (`read:packages`) that must be rotated
    before expiration via `ops-tools/setup-ghcr-pull-secret.sh`.
  - Pulling brand-new tags requires WAN connectivity (cached tags keep running
    offline).
- **Clean switchover to Option 2 (LAN Registry):**
  If private GHCR storage caps, private `arm64` QEMU build time, or WAN
  independence become bottlenecks, deploy `zot` on `minipc` behind `pi0` Pi-hole
  DNS (`registry.lan:5000`), add `/etc/rancher/k3s/registries.yaml` on the 5 k3s
  nodes, and point `REGISTRY=registry.lan:5000` in deploy scripts/workflows. Full
  migration steps live in [`../../../CICD_ARCHITECTURE.md`](../../../CICD_ARCHITECTURE.md).
