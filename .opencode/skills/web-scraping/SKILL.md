---
name: web-scraping
description: Use when fetching, extracting, or prototyping scrapers for web pages, feeds, or filings — enforces the tool escalation ladder, marketdata idempotency/UTC invariants, stop conditions, and graduation to a tested CronJob.
---

# Web scraping

## Tool escalation ladder

Use the lightest tool that returns clean data:

1. **Public JSON / CSV / RSS endpoint first** (`curl` or Python `httpx` / `urllib`) — inspect network responses before parsing HTML.
2. **`fetch` MCP (`mcp-server-fetch`)** — static HTML, docs, filings, RSS feeds, single-page lookups.
3. **`playwright` MCP (`--headless`)** — JS-rendered SPAs, interactive filters, pagination, and dynamic tables.
4. **Deterministic script** — promote any recurring or multi-page scrape to Python or Rust so raw HTML never streams through LLM context.

## Anti-fragility and `marketdata` invariants

- **Expect upstream drift.** Follow `api-design` for tolerant payload parsing, bounded retries with backoff, and recording feed quirks in both the script header and ops manual §4.
- **Pace and batch requests.** Avoid yfinance and NSE per-IP throttling; never run duplicate backfills in parallel (see `data-backfill-strategy`).
- **Cache raw fixtures while iterating.** Save sample HTML/JSON under `tests/fixtures/` so selector tweaks do not hammer live sites.
- **Validate at the edge.** Type-check and range-check every parsed record before writing to Postgres.
- **Timestamps are UTC.** `stock_prices.ts` is `00:00 UTC` on the trade date (ADR 0013).
- **Idempotent writes.** `DELETE+INSERT` only the writer's own `(key, ts)` rows (see `sql-conventions`).

## Hard stop conditions

- Stop and report immediately if blocked by a **login wall**, **CAPTCHA / anti-bot challenge**, **403 / sustained rate-limit**, or **explicit ToS / access restriction**.
- Never attempt to bypass access controls, anti-bot gates, or credentials, and never hardcode secrets or IPs in scripts.

## Graduation to a production CronJob

1. Document upstream quirks and dead-symbol mappings in the fetcher header and ops manual §4.
2. Add fixture-backed contract tests in `tests/` using saved responses from `tests/fixtures/`.
3. Bump the image tag in `manifests/` and ship via `image-build-and-ship`.
4. Prove the live schedule with `canary-validate` (check logs, DB row counts, and `pipeline_heartbeat`).
