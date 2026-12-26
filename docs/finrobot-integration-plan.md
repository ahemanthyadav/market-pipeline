# FinRobot → marketdata Integration Plan

**Generated**: 2026-12-19  
**Status**: Planning — not yet committed  
**Owner**: marketdata pipeline team  

---

## Executive Summary

This plan covers **selective integration** of FinRobot V2's high-value components into the marketdata pipeline. The goal is to enhance the existing valuation, fact-checking, and data layers — **not** to adopt FinRobot's agent harness or UI.

| Priority | Feature | Effort | Value | Status |
|----------|---------|--------|-------|--------|
| P0 | Cross-method reconciliation in `/valuation` | 1 session | High — flags outlier methods automatically | ✅ **DONE** 2026-12-19 |
| P0 | Audit operators for `factcheck.py` (narrative↔numbers) | 1 session | High — closes prose-vs-numbers gap | ✅ **DONE** 2026-12-19 |
| P1 | LBO operator | 30 min | Medium — missing from 15-method panel | ✅ **DONE** 2026-12-19 |
| P1 | Monte Carlo operator | 30 min | Medium — simulation wrapper for scenario analysis | ✅ **DONE** 2026-12-19 |
| P1 | Peer screening operator | 45 min | Medium — automated comps (replaces manual OpenBB call) | ✅ **DONE** 2026-12-19 |
| P1 | Residual income operator | 30 min | Medium — Damodaran-style RI | ✅ **DONE** 2026-12-19 |
| P2 | Provider health tracking table + Grafana panel | 1 session | Low — observability for fetchers | ✅ **DONE** 2026-12-19 |
| P2 | Debate narrative (bull/bear) as opt-in `/stock` skill | 1 session | Low — requires LLM call, AI is opt-in only | ✅ **DONE** 2026-12-19 |

---

## Architecture Alignment

```
FinRobot V2 Layer              →  marketdata Equivalent  →  Integration Action
──────────────────────────────────────────────────────────────────────────────
Data Providers (7, failover)   →  46 CronJobs fetchers     →  Pattern only (health table)
Compute Operators (26+6 audit) →  valuation.py (15 meth)  →  PORT + RECONCILE
Audit Operators (6)            →  factcheck.py            →  EXTEND factcheck
Agent Orchestration            →  market-analyst (LangGraph)  →  DO NOT INTEGRATE
Pipelines (7 workflows)        →  stock_report + /ask     →  PATTERN ONLY
Desktop/Web UI                 →  Telegram + marketview   →  DO NOT INTEGRATE
```

---

## P0: Cross-Method Reconciliation (`/valuation`)

### Objective
After computing all 15 intrinsic valuation methods, compute a cross-method median and flag any method deviating >30% as an outlier. Surface this in the `/valuation` Telegram output and `stock_valuations` table.

### Files to Modify
- `manifests/stock-screener/scripts/valuation.py` — add reconciliation step
- `manifests/telegram/stocks.py` — render outlier flags in `valuation_text()`
- `manifests/timescaledb/schema-configmap.yaml` — add `outlier_flag` column to `stock_valuations` (if persisting)

### Implementation Steps

1. **Add reconciliation function in `valuation.py`**
   ```python
   def reconcile_methods(valuations: dict[str, float], threshold: float = 0.30) -> dict:
       """
       valuations: {method_key: fair_value} — 15 methods
       Returns: {method_key: {"value": v, "outlier": bool, "deviation_pct": float}}
       """
       values = [v for v in valuations.values() if v is not None]
       if len(values) < 3:
           return {k: {"value": v, "outlier": False, "deviation_pct": 0.0}
                   for k, v in valuations.items()}
       median = statistics.median(values)
       out = {}
       for k, v in valuations.items():
           if v is None:
               out[k] = {"value": None, "outlier": False, "deviation_pct": 0.0}
           else:
               dev = abs(v - median) / median if median != 0 else 0.0
               out[k] = {"value": v, "outlier": dev > threshold, "deviation_pct": dev}
       return out
   ```

2. **Call reconciliation in `compute_valuations()` after all 15 methods**
   - Store result in `stock_valuations.outlier_flag` (JSONB) or compute on-the-fly in `/valuation`

3. **Update `stocks.valuation_text()` to render flags**
   - Current output shows: `Graham: 1,234 | DCF: 1,567 | ...`
   - New output: `Graham: 1,234 | DCF: 1,567 ⚠️ +42% | ...`
   - Add legend: `⚠️ = deviates >30% from cross-method median`

4. **Add unit test** in `tests/test_valuation.py`
   - Feed known values where one method is 50% above median → assert flagged

### Acceptance Criteria
- `/valuation RELIANCE.NS` shows outlier flags inline
- No new DB writes required if computed on-the-fly (preferred)
- If persisted: schema key added, `schema-job.yaml` run, column backfilled
- Test passes: `python3 tests/test_valuation.py ReconciliationTest`

---

## P0: Audit Operators for `factcheck.py`

### Objective
Extend `factcheck.py` to validate **LLM prose against numbers** — not just numbers against DB. FinRobot's `narrative_numeric_grounding` and `narrative_divergence` operators check:
- Does the written explanation reference the correct numbers?
- Are directional claims ("revenue grew") consistent with the data?

### Files to Modify
- `manifests/telegram/factcheck.py` — new validation pass
- `manifests/telegram/ask.py` — integrate second pass after existing number check

### Implementation Steps

1. **Add narrative grounding check in `factcheck.py`**
   ```python
   def check_narrative_grounding(narrative: str, facts: dict) -> tuple[bool, list[str]]:
       """
       narrative: LLM-generated text (e.g., ask.py answer)
       facts: dict of {metric_key: value} passed to LLM
       Returns: (passed, list_of_violations)
       """
       violations = []
       # 1. Extract all numbers from narrative (regex for \d+\.?\d*)
       # 2. For each extracted number, check if it matches a fact (rounded/truncated)
       # 3. Check directional words: "grew", "fell", "rose", "declined", "increased", "decreased"
       #    against fact direction (YoY, QoQ, etc.)
       # 4. Flag any number in narrative not traceable to a fact
       return (len(violations) == 0, violations)
   ```

2. **Add directional consistency check**
   ```python
   def check_directional_consistency(narrative: str, facts: dict) -> list[str]:
       """
       e.g., fact: revenue_yoy = +12%; narrative says "revenue declined" → violation
       """
       # Map directional phrases to expected sign
       # Compare against fact deltas
   ```

3. **Integrate in `ask.answer()`**
   - After existing `factcheck.validate()` passes, run `check_narrative_grounding()`
   - If violations: append to answer or fallback to facts table (same as number failures)

4. **Add tests** in `tests/test_narrative.py`
   - Narrative with correct numbers → pass
   - Narrative with hallucinated number → fail
   - Narrative saying "grew" when fact is negative → fail

### Acceptance Criteria
- `factcheck.py` exports `check_narrative_grounding()` and `check_directional_consistency()`
- `ask.answer()` runs both checks; violations → fallback to facts table
- Tests cover number extraction, direction check, and fallback behavior
- No performance regression (current <2s per `/ask`)

---

## P1: LBO Operator (`valuation.py`)

### Objective
Add Leveraged Buyout valuation to the 15-method panel. LBO models the return to equity sponsor given leverage, purchase multiple, exit multiple, and hold period.

### Files to Modify
- `manifests/stock-screener/scripts/valuation.py` — new `lbo_valuation()` function
- `manifests/telegram/stocks.py` — add LBO to method catalog (`v_valuation_methods`)

### Implementation

```python
def lbo_valuation(financials: dict, assumptions: dict = None) -> float | None:
    """
    LBO fair value = (Exit EV - Net Debt at Exit) / (1 + hurdle)^years
    Exit EV = Exit EBITDA × Exit Multiple
    Net Debt at Exit = Entry Debt - Cumulative FCF during hold
    """
    # Required from financials: ebitda, fcf, net_debt, shares_out
    # Assumptions (defaults):
    #   entry_multiple = 8.0x EBITDA
    #   exit_multiple = entry_multiple (or 7.5x)
    #   debt_pct = 0.60 (60% debt / 40% equity)
    #   interest_rate = 0.08
    #   hold_years = 5
    #   hurdle_rate = 0.20 (20% IRR target)
    #   tax_rate = 0.25
    #
    # Steps:
    # 1. Entry EV = EBITDA × entry_multiple
    # 2. Entry Debt = Entry EV × debt_pct
    # 3. Annual FCF = FCF (grow at g% if projected)
    # 4. Cumulative FCF over hold_years (pay down debt)
    # 5. Exit EBITDA = EBITDA × (1 + g)^hold_years
    # 6. Exit EV = Exit EBITDA × exit_multiple
    # 7. Exit Net Debt = Entry Debt - Cumulative FCF
    # 8. Equity Value = Exit EV - Exit Net Debt
    # 9. PV of Equity = Equity Value / (1 + hurdle)^hold_years
    # 10. Per-share = PV / shares_out
    #
    # Return None if any required field missing
```

### Integration
- Add to `VALUATION_METHODS` catalog with key `"lbo"` (category: "intrinsic")
- Register in `v_valuation_methods` view via schema key
- `/valuation` automatically includes it

### Test
- `tests/test_valuation.py LBOTest` — known inputs → expected output

---

## P1: Monte Carlo Operator (`valuation.py`)

### Objective
Add Monte Carlo simulation wrapper for any valuation method. Runs N simulations with randomized inputs (WACC, growth, margins) and returns percentile distribution.

### Files to Modify
- `manifests/stock-screener/scripts/valuation.py` — `monte_carlo_valuation()`
- `manifests/telegram/stocks.py` — render percentiles (P10/P50/P90)

### Implementation

```python
def monte_carlo_valuation(base_valuation_fn, param_distributions: dict,
                          n_sims: int = 5000, seed: int = 42) -> dict:
    """
    base_valuation_fn: callable taking **params → fair_value
    param_distributions: {param_name: (dist_type, args)}
        dist_type: "normal" | "lognormal" | "uniform" | "triangular"
        args: (mean, std) or (low, high) or (low, mode, high)
    Returns: {"p10": v, "p50": v, "p90": v, "mean": v, "std": v, "samples": [...]}
    """
    np.random.seed(seed)
    samples = []
    for _ in range(n_sims):
        params = {}
        for name, (dist, args) in param_distributions.items():
            if dist == "normal":
                params[name] = np.random.normal(*args)
            elif dist == "lognormal":
                params[name] = np.random.lognormal(*args)
            elif dist == "uniform":
                params[name] = np.random.uniform(*args)
            elif dist == "triangular":
                params[name] = np.random.triangular(*args)
        val = base_valuation_fn(**params)
        if val is not None:
            samples.append(val)
    if not samples:
        return None
    return {
        "p10": np.percentile(samples, 10),
        "p50": np.percentile(samples, 50),
        "p90": np.percentile(samples, 90),
        "mean": np.mean(samples),
        "std": np.std(samples),
        "samples": samples[:100],  # store subset for debugging
    }
```

### Usage
- Not a standalone method in `/valuation` — a **modifier** for DCF/DDM
- Could add `/valuation PLTR mc` flag or separate `/montecarlo` command
- Default: 5000 sims, seeded for reproducibility

### Test
- `tests/test_valuation.py MonteCarloTest` — known distribution → expected percentiles

---

## P1: Peer Screening Operator (`valuation.py`)

### Objective
Automate comparable-company analysis: given a target symbol, screen peers by sector/industry/market cap, normalize metrics (EV/EBITDA, P/E, P/B, EV/Revenue), compute peer median, and flag target vs peer.

### Files to Modify
- `manifests/stock-screener/scripts/valuation.py` — `peer_screen()`
- `manifests/stock-screener/scripts/universe.py` — peer universe builder
- `manifests/telegram/stocks.py` — `/comps` command (new) or extend `/valuation`

### Implementation

```python
def peer_screen(target_symbol: str, query_fn, universe: str = "NIFTY500",
                metrics: list[str] = None) -> dict:
    """
    query_fn: function(sql, args) → rows (uses existing DB connection)
    Returns: {
        "target": {metric: value},
        "peers": [{symbol, metric: value, ...}, ...],
        "peer_median": {metric: median},
        "target_vs_peer_pct": {metric: pct_diff},
        "peer_count": int,
    }
    """
    # 1. Get target's sector/industry/market_cap from universe_constituents
    # 2. Query peers: same sector, market_cap within 0.5x–2.0x target
    # 3. Fetch latest metrics from stock_metrics_daily / stock_fundamentals
    # 4. Normalize: EV/EBITDA, P/E, P/B, EV/Revenue, P/FCF
    # 5. Compute median per metric
    # 6. Return structured result
```

### New Command: `/comps <symbol>` (Telegram)
```
/comps RELIANCE.NS
→ Peer Comps (12 peers, Energy sector)
   EV/EBITDA:  REL 11.2x | Peer Median 9.8x | +14%
   P/E:        REL 18.5x | Peer Median 15.2x | +22%
   P/B:        REL 2.1x  | Peer Median 1.8x  | +17%
   EV/Rev:     REL 2.8x  | Peer Median 2.1x  | +33%
```

### Test
- `tests/test_valuation.py PeerScreenTest` — mock universe → assert peer selection + median

---

## P1: Residual Income Operator (`valuation.py`)

### Objective
Add Damodaran-style Residual Income (RI) valuation: `Value = Book Value + PV of (ROE - Cost of Equity) × Book Value`.

### Files to Modify
- `manifests/stock-screener/scripts/valuation.py` — `residual_income_valuation()`

### Implementation

```python
def residual_income_valuation(financials: dict, assumptions: dict = None) -> float | None:
    """
    RI = Book Value + Σ (ROE_t - ke) × BV_{t-1} / (1+ke)^t  + Terminal
    Required: book_value_per_share, roe, cost_of_equity (ke)
    Assumptions:
        - forecast_years = 5
        - roe_fade = linear to industry median over forecast
        - terminal_growth = 0.03
        - persistence_factor = 0.4 (RI persists at 40% beyond forecast)
    """
```

### Integration
- Add to `VALUATION_METHODS` with key `"residual_income"` (category: "intrinsic")
- Uses existing `book_value`, `roe`, `cost_of_equity` from fundamentals

---

## P2: Provider Health Tracking + Grafana Panel

### Objective
Track fetcher reliability (success/failure/latency) per provider (yfinance, NSE, FRED, EDGAR, RSS, RBI) and surface in Grafana.

### Files to Add/Modify
- `manifests/timescaledb/schema-configmap.yaml` — new table `provider_health`
- `manifests/_common/mdjob.py` — `record_provider_health(feed, status, latency, error)`
- `manifests/telegram/digest.py` — include provider health in daily digest
- Grafana provisioning — new panel in `pipeline-health` dashboard

### Schema
```sql
CREATE TABLE provider_health (
    feed        text NOT NULL,
    ts          timestamptz NOT NULL DEFAULT now(),
    status      text NOT NULL CHECK (status IN ('ok','fail','timeout','partial')),
    latency_ms  integer,
    error_text  text,
    rows_written integer DEFAULT 0,
    PRIMARY KEY (feed, ts)
);
SELECT create_hypertable('provider_health', 'ts', chunk_time_interval => interval '1 day');
```

### Integration
- Each fetcher calls `mdjob.record_provider_health()` at end of run
- Daily digest shows: "yfinance: 98% ok (2.1s avg), NSE: 95% ok (4.3s avg), EDGAR: 100% ok"
- Grafana: success rate % + latency trend per provider

---

## P2: Debate Narrative (Opt-in Skill)

### Objective
Add bull/bear narrative to `/stock` as an **opt-in AI skill** (only runs when user appends `ai`/`debate`). Uses the LLM gateway to generate structured bull/bear cases from facts.

### Files to Modify
- `manifests/telegram/stocks.py` — new `bull_bear_text()` function
- `manifests/telegram/ask.py` or new `debate.py` — LLM prompt template
- `manifests/telegram/bot.py` — register `debate` flag in `split_ai_flag()`

### Implementation
- Trigger: `/stock RELIANCE.NS debate` or `/stock RELIANCE.NS ai` + "bull bear" in query
- Prompt: "Given these facts {facts_json}, write a 150-word bull case and 150-word bear case. Each must cite specific numbers from facts."
- Run through `factcheck.py` (both number + narrative checks)
- If passes: append to `/stock` output
- If fails: show facts table only (current behavior)

### Guardrails
- Only runs if `BOT_AI_COMMENTARY=1` (env)
- Counted against NVIDIA free tier RPM
- User must opt in per command

---

## Dependencies & Sequencing

```
P0 Reconciliation
    │
    ├─► P0 Audit Operators (independent, can parallel)
    │
    ├─► P1 LBO (independent)
    ├─► P1 Monte Carlo (depends on P0 — uses reconciliation median as base)
    ├─► P1 Peer Screen (independent)
    └─► P1 Residual Income (independent)
          │
          ▼
    P2 Provider Health (independent, observability)
    P2 Debate Narrative (depends on P0 Audit Operators for factcheck)
```

### Recommended Order
1. **Week 1**: P0 Reconciliation + P0 Audit Operators (parallel, 2 sessions)
2. **Week 2**: P1 LBO + P1 Residual Income (parallel, 1 session)
3. **Week 3**: P1 Monte Carlo + P1 Peer Screen (parallel, 1.5 sessions)
4. **Week 4**: P2 Provider Health (1 session)
5. **Week 5**: P2 Debate Narrative (1 session) — optional, only if AI opt-in demand exists

---

## Testing & Validation Checklist

| Feature | Unit Tests | Integration Test | Docs Update |
|---------|------------|------------------|-------------|
| Reconciliation | `test_valuation.py::ReconciliationTest` | `/valuation` shows flags | `market-data-telegram-bot.md` |
| Audit Operators | `test_narrative.py::NarrativeGroundingTest` | `/ask` fallback works | `factcheck.py` docstring |
| LBO | `test_valuation.py::LBOTest` | `/valuation` includes LBO | `v_valuation_methods` view |
| Monte Carlo | `test_valuation.py::MonteCarloTest` | `/montecarlo` or flag | New command doc |
| Peer Screen | `test_valuation.py::PeerScreenTest` | `/comps RELIANCE.NS` | New command doc |
| Residual Income | `test_valuation.py::ResidualIncomeTest` | `/valuation` includes RI | `v_valuation_methods` view |
| Provider Health | `test_mdjob.py::ProviderHealthTest` | Digest shows health | Grafana dashboard JSON |
| Debate Narrative | `test_narrative.py::DebateTest` | `/stock X debate` works | `market-data-telegram-bot.md` |

All tests must pass: `bash tests/run-all.sh`

---

## Schema Changes Required

| Table | Change | Migration |
|-------|--------|-----------|
| `stock_valuations` | Add `outlier_flag` JSONB (optional, compute-on-the-fly preferred) | Schema key if persisted |
| `provider_health` | New hypertable | New schema key |

**Policy**: Prefer compute-on-the-fly for reconciliation flags (no schema change). Only persist if historical tracking needed.

---

## Rollout Procedure (Per §6 Image Cycle)

For each feature batch:

1. **Edit code** in `manifests/stock-screener/scripts/`, `manifests/telegram/`, `manifests/_common/`
2. **Update `requirements.lock`** if new deps (numpy already in stack)
3. **Bump image tag** in `manifests/images/data/Dockerfile` → `local/marketdata-data:vN+1`
4. **Build on TX2**: `docker build -t local/marketdata-data:vN+1 manifests/images/data/`
5. **Save tarball**: `docker save ... | gzip > /mnt/tx2-ssd/image-tarballs/marketdata-data-vN+1.tar.gz`
6. **Regenerate SHA256SUMS.all**
7. **Import to pi1/pi2/pi3**: `k3s ctr -n k8s.io images import - < tarball`
8. **Update CronJob/Deployment manifests** to new tag
9. **Apply**: `kubectl apply -f manifests/stock-screener/...` + `kubectl rollout restart deploy/telegram-bot`
10. **Validate**: `/valuation RELIANCE.NS`, `/ask test`, `/comps RELIANCE.NS`, digest health line

---

## Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Monte Carlo adds latency to `/valuation` | Medium | High | Run async / cache; not in default `/valuation` |
| Peer screen queries large peer set | Low | Medium | Limit peers to top 20 by market cap proximity |
| Audit operators increase `/ask` latency | Medium | Medium | Run in parallel with number check; timeout 5s |
| FinRobot operator math differs from current | Medium | High | Cross-validate against known cases before merge |
| Provider health table grows unbounded | Low | Low | TTL 90 days via TimescaleDB retention policy |

---

## Out of Scope (Explicitly Not Doing)

- ❌ FinRobot agent orchestration (PydanticAI, 9 agents, debate loop)
- ❌ Tauri desktop / React UI
- ❌ V1 web report generator
- ❌ V0 AutoGen library
- ❌ Real-time feed integration (your writers are CronJobs → DB)
- ❌ FinRobot skill packs (56 SKILL.md) — different abstraction layer
- ❌ SourceForge mirror — clone from GitHub only

---

## Sign-Off

| Role | Name | Date | Approved |
|------|------|------|----------|
| Pipeline Owner | | | ☐ |
| Telegram Bot Maintainer | | | ☐ |
| DB Schema Guardian | | | ☐ |

---

*This plan lives in `docs/finrobot-integration-plan.md`. Update status checkboxes as features land. Per AGENTS.md docs discipline: mark ✅ with date and update owning doc in same session.*