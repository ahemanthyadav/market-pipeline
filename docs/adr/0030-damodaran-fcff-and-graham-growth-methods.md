# 0030. Two more famous intrinsic methods: Damodaran FCFF and Graham's growth formula

- Date: 2026-10-27
- Status: accepted (deployed: `screener:v26`, surfaced in marketview v7 / telegram v30 / Grafana / reports)

## Context
The owner asked for "valuation of Aswath Damodaran etc" on the ADR 0026 panel.
The panel had 8 methods; the most famous omissions computable deterministically
from ingested data are Damodaran's FCFF story-to-numbers DCF and Benjamin
Graham's revised (1974) growth formula.

## Decision
Two columns added to `stock_valuations` (schema 20, additive), both NULL when
inputs are missing, both feeding the fair-value median like every other method:

1. **`damodaran_fcff`** — two-stage FCFF with Damodaran's *fundamental growth*
   identity (growth must be paid for): reinvestment rate = g / ROC, where
   ROC = NOPAT / (book debt + equity) and NOPAT = latest annual EBIT × (1−25%).
   Five years at the revenue-CAGR g (clamped [0,15%], same as the house DCF),
   terminal at per-market g_T with the stable reinvestment g_T/ROC. Discounted
   at WACC: ke = 10y + per-market ERP, kd = (10y + 2% synthetic spread) ×
   (1−tax), market-value weights (E = mcap, D = net_debt). Firm value minus
   **net debt** (total_debt − cash_and_equivalents), **no cash credit** beyond
   the net-debt bridge (same conservative stance as EPV — cash isn't ingested
   beyond the bridge). Guards: NULL unless EBIT>0, equity>0, ROC and WACC >
   terminal g; reinvestment capped at 0.9; negative equity value → NULL.
2. **`graham_growth`** — V = EPS × (8.5 + 2g%) × 4.4 / Y, Graham's revised
   formula. g = EPS CAGR clamped [0, 15%]; Y (AAA corporate yield) proxied as
   the 10y + 1% since corporate curves aren't ingested. Distinct from the
   existing `graham` (the √(22.5·EPS·BVPS) Graham *number*).

**Related corrections in this release (valuation.py + schema key 28):**
- **Greenwald EPV** now discounts at WACC (not r) for consistency with Damodaran FCFF.
- **Buffett Owner Earnings** no longer subtracts total debt again — OCF − Capex
  is already post-interest (levered). Net debt is netted once via the bridge.
- **Residual Income** no longer excludes ROE ≤ r firms — valued below book
  when ROE < r (BVPS × (ROE − g_T)/(r − g_T)), removing upward selection bias.
- **Lynch PEG** has no 5% growth floor — NULL when EPS CAGR ≤ 0.
- **Easton MPEG** is stored as a labelled *approximation* `(EPS × g_eps + r × DPS₀) / r²`
  because forward EPS₁/EPS₂/DPS₁ are not ingested. True Easton MPEG =
  `(EPS₂ − EPS₁ + r·DPS₁) / r²` requires forward estimates.
- **Net debt bridge** (`net_debt = max(total_debt − cash, 0)`) applied to EPV,
  Damodaran FCFF, Buffett, and EV/EBITDA peer methods. Cash-rich names are no
  longer systematically undervalued.

## Consequences
- The panel is 10 core + 5 extended methods; `methods` counts and the median
  absorb the new columns automatically, as do the valuation-watch agreement gate
  (two more CASE legs), reports, marketview (tuple indices shifted +2 in
  templates), the Grafana method barchart, and the DQ-5 median recompute.
- Assumption honesty: the 2% debt spread and the +1% AAA proxy are documented
  synthetic inputs, not market observations — both named here and in the
  script header so nobody mistakes them for data.
- Historical rows keep NULLs in the new columns; the panel is append-only
  from 2026-10-28's run (plus today's rerun).
- Dispersion stats (IQR, MAD, min, max) stored per valuation row; per-method
  audit rows in `stock_valuation_methods` (schema 28) enable reconstruction
  of every calculation.
