# Archived Kubernetes Voice Deployments

These manifests (`stt-service-deployment*.yaml.archived`, `tts-service-deployment.yaml.archived`) were retired on **2026-12-14** when `orin1` and `orin2` were removed from k3s to reclaim 300–500 MB RAM per node.

Voice inference now runs standalone outside k3s:
- `orin1:8000` — native `whisper-server` (systemd)
- `orin2:8001` — Piper GPU container (`docker --runtime=nvidia` via systemd)

Kept with `.yaml.archived` suffix for historical reference so active Kubernetes manifest scanners (`ops-tools/workloads.py`, `tests/test_manifest_safeguards.py`) only count live cluster workloads.
