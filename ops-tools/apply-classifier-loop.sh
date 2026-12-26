#!/bin/bash
# apply-classifier-loop.sh — ship ops-tools/classifier_loop.py as ConfigMap
# classifier-loop-script and apply the weekly classifier-loop CronJob (EV-18 /
# ADR 0033). Run after any edit to ops-tools/classifier_loop.py.
set -euo pipefail
cd "$(dirname "$0")/.."
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/pi-cluster.yaml}"
python3 tests/test_classifier_loop.py >/dev/null 2>&1 || { echo "tests/test_classifier_loop.py fails" >&2; exit 1; }
kubectl -n market-data create configmap classifier-loop-script \
  --from-file=classifier_loop.py=ops-tools/classifier_loop.py \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f manifests/ml/classifier-loop-cronjob.yaml
