#!/usr/bin/env bash
# Idempotently create or rotate the read-only GHCR imagePullSecret on k3s
# (ADR 0036 / Option 1). Never prints or writes the token to disk.
#
# Usage:
#   export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/pi-cluster.yaml}"
#   export GHCR_USER="ahemanthyadav"
#   read -rsp "GHCR read:packages PAT: " GHCR_TOKEN; echo
#   export GHCR_TOKEN
#   ./ops-tools/setup-ghcr-pull-secret.sh [namespace ...]   # default: market-data llm
#   unset GHCR_TOKEN
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/pi-cluster.yaml}"
SECRET_NAME="${GHCR_SECRET_NAME:-ghcr-pull-secret}"
REGISTRY_SERVER="${REGISTRY_SERVER:-ghcr.io}"
GHCR_USER="${GHCR_USER:-ahemanthyadav}"

if [[ -z "${GHCR_TOKEN:-}" ]]; then
  echo "ERROR: GHCR_TOKEN is unset. Export a GitHub PAT with read:packages scope first." >&2
  exit 1
fi

if [[ $# -gt 0 ]]; then
  NAMESPACES=("$@")
else
  NAMESPACES=("market-data" "llm")
fi

for ns in "${NAMESPACES[@]}"; do
  echo "==> Upserting ${SECRET_NAME} in namespace '${ns}' (server=${REGISTRY_SERVER}, user=${GHCR_USER})..."
  kubectl -n "${ns}" create secret docker-registry "${SECRET_NAME}" \
    --docker-server="${REGISTRY_SERVER}" \
    --docker-username="${GHCR_USER}" \
    --docker-password="${GHCR_TOKEN}" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  echo "  ✓ ${ns}/${SECRET_NAME} ready"
done
