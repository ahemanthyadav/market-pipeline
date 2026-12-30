# 0035. Telegram alerts on a separate bot/Secret (Grafana + nodewatch + etc.)

- Date: 2026-12-29
- Status: accepted (proposed; not yet applied to the cluster)
- Supersedes: none — amends the credential scope of ADR 0009

## Context

ADR 0009 put the daily digest, the change-alerts CronJob, and the Grafana
Telegram contact point behind one bot (`@Marketfredbot`) and one Secret
`telegram-bot` (`bot-token`, `chat-id`). That works, but a dead, revoked, or
rotated token now kills **both** the interactive listener and the alert
channels silently. There is also no trust boundary between the interactive
two-way bot (which owns the only write path, `/watch` add|rm) and the pure
push-only alert channels.

The cluster already ran precedent for a split: `nodewatch` on pi0 uses
"its own dedicated Telegram bot, separate from the in-cluster `telegram-bot`"
(pending-tasks §2, 2026-10-11), with its own Secret/chat id in
`/etc/nodewatch.secrets`. Separately, Alertmanager (namespace `llm`) reads a
Telegram bot token from Secret `llm/llm-gateway-alerts` — a secret shared
with LLM-gateway concerns (its comment notes `model-watch-alerts/bot-token`
holds a username, not a token, and once caused an HTTP 404).

So before this ADR there were already three distinct Telegram bot
credentials. The clean end state is **two**:

- **Bot 1 — `@Marketfredbot` (Secret `telegram-bot`):** digest CronJob
  (08:00 IST), change-alerts CronJob (02:45), and the interactive
  getUpdates listener (`/watch` write path included). **Unchanged.**
- **Bot 2 — new "alerts bot" (Secret `telegram-alerts`):** every pure
  push-only alert channel: Grafana's contact point, `nodewatch.sh` on pi0
  (out-of-cluster node/API/stamp alerts), and (when its deployment mount is
  available) Alertmanager cluster alerts. The optional Vostro remote
  watcher (AR-12) would also use this bot when deployed.

## Decision

**Option B extended — consolidate all pure-alert channels on one second bot.**

1. **New Secret `telegram-alerts`** (`bot-token`, `chat-id`), created
   out-of-band via `kubectl create secret generic telegram-alerts
   --from-literal=bot-token=<token> --from-literal=chat-id=<chat_id>` — never
   in a manifest, never in git, never printed (AGENTS.md §7).
2. **`manifests/grafana/provisioning.yaml`** (`alerting.yaml` key) keeps its
   placeholder form (`chatid: "__TELEGRAM_CHAT_ID__"`,
   `bottoken: "$TELEGRAM_BOT_TOKEN"`); `ops-tools/apply-grafana-provisioning.sh`
   now renders the chat id from Secret `telegram-alerts` instead of
   `telegram-bot`. The bottoken is env-expanded from `telegram-alerts` at
   Grafana runtime (`manifests/grafana/deployment.yaml`).
3. **`manifests/telegram/cronjob.yaml`** and **`manifests/telegram/deployment.yaml`**
   are **unchanged** — they keep reading `telegram-bot`.
4. **`nodewatch.sh`** (`ops-tools/nodewatch.sh`, pi0 root cron `*/5`) needs no
   code change — it reads `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` from its
   secrets file (`/etc/nodewatch.secrets`, mode 600). Operationally, pi0's
   `/etc/nodewatch.secrets` is updated to hold the **`telegram-alerts`**
   bot's token/chat-id instead of its previous dedicated bot. The remote
   Vostro watcher (`ops-tools/install-remote-nodewatch.sh`, AR-12 pending)
   would copy the same `telegram-alerts` credentials when deployed.
5. **Alertmanager** (`manifests/monitoring/alertmanager-config.yaml`,
   `ops-tools/apply-alertmanager.sh`) — migrated to `telegram-alerts`
   (Secret `llm/telegram-alerts`, mounted in the alertmanager Deployment on
   pi3 at `/etc/alertmanager/secrets/telegram-alerts/`). `llm-gateway-alerts`
   is no longer used for Telegram bot tokens by alertmanager.
6. Code (`digest.py`, `alerts.py`, `bot.py`, `users.py`, `nodewatch.sh`) is
   unchanged: the env/var names are identical; only the Secret they are
   sourced from differs for alert channels.

## Consequences

- **Good:** rotating or losing any alert-channel token no longer takes down
  `@Marketfredbot`, the digest, or the listener, and vice versa. Blast
  radius of a token incident is reduced to one channel class.
- **Two bots, potentially two chats:** users may receive from both
  `@Marketfredbot` (digest/alerts/commands) and the new alerts bot. Name the
  new bot so its role (pipeline + node + cluster alerts) is distinct from
  the interactive bot; consider using the same chat id if a single inbox is
  preferred.
- **Not private from the operator:** the DB superuser can still read every
  watchlist; unchanged and out of scope here.
- **Rollout order:** create `telegram-alerts` in `market-data` (for Grafana +
  nodewatch) and in `llm` (for alertmanager) → apply Grafana provisioning via
  `ops-tools/apply-grafana-provisioning.sh --dry-run` then apply → restart
  Grafana → validate a Grafana rule fires to the new bot → apply alertmanager
  configmap via `ops-tools/apply-alertmanager.sh --dry-run` then apply →
  validate alertmanager reload has no error → update pi0's
  `/etc/nodewatch.secrets` + test `nodewatch.sh --dry-run` → re-enable the
  `*/5` cron once a delivery test succeeds. Leave the listener running
  throughout (no restart needed).
- **House checks before any push:** `python3 ops-tools/workloads.py --check`,
  `bash tests/run-all.sh`, conventional commit, `core.hooksPath .githooks`.
