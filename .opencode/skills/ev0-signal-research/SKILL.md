---
name: ev0-signal-research
description: Use when evaluating a candidate scoring, valuation, factor, or ML signal through the EV-0 evidence harness (ops-tools/ev0.py) and checking acceptance gates before promoting anything to production.
---

# EV-0 signal research

All candidate scoring, factor, valuation, and ML signals must pass the EV-0 harness (`ops-tools/ev0.py`, evidence roadmap §5) before entering production scores.

## Export and run commands

Run from `marketdata/` with `PSQL_CMD` pointing at read-only `timescaledb-0`:

```bash
# Base price/return signal harness -> out/ev0/prices.parquet + report-<date>.md/.csv
PSQL_CMD='kubectl -n market-data exec -i timescaledb-0 -- env PGPASSWORD="$PW" psql -U postgres -d postgres' \
  uv run --with pandas --with pyarrow python ops-tools/ev0.py export
uv run --with pandas --with pyarrow python ops-tools/ev0.py run

# Point-in-time EV-19 (PEAD/SUE) & EV-20 (value/quality sleeves) -> out/ev0/financials_pit.parquet + splits.parquet
PSQL_CMD='kubectl -n market-data exec -i timescaledb-0 -- env PGPASSWORD="$PW" psql -U postgres -d postgres' \
  uv run --with pandas --with pyarrow python ops-tools/ev0.py export-pit
uv run --with pandas --with pyarrow python ops-tools/ev0.py run-pit

# PIT multibagger screen backtest
uv run --with pandas --with pyarrow python ops-tools/ev0.py run-multibagger
```

Fetch `PW` from the `timescaledb-auth` Secret in-shell without echoing it. Never commit generated outputs under `out/ev0/`.

## Interactive inspection

Use the `duckdb` MCP server to query `out/ev0/*.parquet` and `out/ev0/*.csv` directly (e.g. `SELECT * FROM read_parquet('out/ev0/prices.parquet') LIMIT 10`) instead of loading large extracts into pandas.

## Acceptance gate (evidence roadmap §5)

A signal passes only when **all four** hold:

1. Newey-West Spearman IC `t > 3`.
2. Same sign in both time halves **and** both US and India universes.
3. Net quintile spread (`Q5 − Q1`) `> 0` after transaction costs (`0.2%` US / `0.4%` India per trade).
4. Fama-MacBeth slope `t > 2` with controls (note when controls are partial, e.g. price-only).

## Hard modeling guardrails

- **Survivorship bias:** Explicitly report when `universe_membership_snapshots` (started 2026-10-18) does not cover the full backtest window.
- **Descriptive valuation:** Intrinsic valuation methods remain descriptive unless they pass EV-0 (ADR 0026).
- **No LLM scoring inputs:** LLM narratives and headline embeddings are never scoring or signal inputs (ADR 0022 / ADR 0024).
- Summarize final results with `experiment-report` / `report-writer`.
