#!/bin/bash
# apply-alertmanager.sh — apply manifests/monitoring/alertmanager-config.yaml with
# the Telegram chat id rendered from the live Secret `llm/llm-gateway-alerts`.
# Never writes the chat id to disk.
#
# Usage:
#   bash ops-tools/apply-alertmanager.sh            # apply + reload Alertmanager
#   bash ops-tools/apply-alertmanager.sh --dry-run  # render + server dry-run only
set -euo pipefail
cd "$(dirname "$0")/.."
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/pi-cluster.yaml}"
MANIFEST=manifests/monitoring/alertmanager-config.yaml

CHAT_ID="$(kubectl -n llm get secret llm-gateway-alerts -o jsonpath='{.data.chat-id}' | base64 -d)"
if ! [[ "$CHAT_ID" =~ ^-?[0-9]+$ ]]; then
  echo "chat-id in Secret llm/llm-gateway-alerts missing or not numeric — refusing to apply" >&2
  exit 1
fi

RENDERED="$(sed "s/__TELEGRAM_CHAT_ID__/$CHAT_ID/g" "$MANIFEST")"
if grep -q "__TELEGRAM_CHAT_ID__" <<<"$RENDERED"; then
  echo "placeholder still present after render — refusing to apply" >&2
  exit 1
fi

if [ "${1:-}" = "--dry-run" ]; then
  kubectl apply --dry-run=server -f - <<<"$RENDERED"
else
  kubectl apply -f - <<<"$RENDERED"
  kubectl -n llm rollout restart deploy/alertmanager
  kubectl -n llm rollout status deploy/alertmanager --timeout=120s
fi
