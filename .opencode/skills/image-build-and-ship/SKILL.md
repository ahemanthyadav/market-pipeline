---
name: image-build-and-ship
description: Use when rebuilding, tagging, archiving, or distributing local/* container images across the no-registry k3s cluster (arm64 on TX2 and amd64 OpenBB on minipc) following ops manual §6 and §6.1.
---

# Image build and ship

The cluster runs **without a container registry** (`imagePullPolicy: Never`, ADR 0004). Every fetcher code change requires a tag bump in `manifests/` plus the full build → archive → distribute → verify cycle (ops manual §6 / §6.1).

## Track A: ARM64 images (TX2 → `pi1`, `pi2`, `pi3`, `tx2`)

Applies to: `local/marketdata-data`, `local/marketdata-light`, `local/marketdata-ml`, `local/telegram-digest`, `local/marketview`, and `local/marketdata-rust` (`rust/marketdata-rust/`, ADR 0034).

1. **Build natively on TX2** and save a gzipped tarball to `/mnt/tx2-ssd/image-tarballs/`.
2. **Regenerate checksums** on TX2:
   ```bash
   python3 ops-tools/runcmd.py tx2 ahytx2 "echo @@PW@@ | sudo -S sh -c 'cd /mnt/tx2-ssd/image-tarballs && sha256sum *.tar.gz > SHA256SUMS.all'"
   ```
3. **Transfer with `ops-tools/`** (`getfile.py`, `putfile.py`, `runcmd.py`). Use the `@@PW@@` token — never print or pass plaintext passwords on the command line (and never run `ps`/`pgrep -af` while `runcmd.py` is executing).
4. **Import by file path** (never pipe via stdin, which conflicts with `echo @@PW@@ | sudo -S`):
   - `pi1`, `pi3`, `tx2`: `echo @@PW@@ | sudo -S /usr/local/bin/k3s ctr -n k8s.io images import /path/to/<image>.tar.gz`
   - `pi2` (1 GB worker): run **detached** (`nohup ... &`) and poll until finished — foreground imports wedge SSH.
   - `orin1`: **skip** — tainted `gpu=orin:NoSchedule` (voice only).
   - `orin2`: import only if uncordoned to receive floating jobs.
5. Delete temporary `/home/<user>/*.tar.gz` copies after confirming import with `k3s ctr -n k8s.io images ls`.

## Track B: AMD64 OpenBB image (`local/marketdata-openbb`)

- Built on an `amd64` host (Admin WS or `minipc`) with `openbb-build` pre-baked.
- Import **only** into `minipc` containerd.
- Archive the tarball at `minipc:~/image-tarballs/`.

## Manifest bump and verification

1. Bump the image tag in the owning `manifests/` CronJob / Deployment.
2. Run repo gates before applying:
   ```bash
   python3 ops-tools/workloads.py --check
   bash tests/run-all.sh
   ```
3. Apply the updated manifest (respect `cluster-mutation` quiet-window rules).
4. Run a `--from=cronjob/<name>` canary following `canary-validate` — verify logs, DB rows, and `pipeline_heartbeat` / `job_runs`.
5. Update `requirements.lock` and ops manual §3 / §6 if packages, tags, or sizes changed.

## Removing old tags (critical safety rule)

- **NEVER** run `crictl rmi --prune` or `ctr images prune` — it deletes every CronJob image and `imagePullPolicy: Never` cannot recover (incident 2026-10-18).
- Remove superseded tags **one by one, by exact name** only after the new tag passes canary verification.
