"""Deterministic intrinsic-value estimates for EVERY active symbol (ADR 0026).

The famous methods, each stored per stock per day in stock_valuations and NULL
whenever its inputs don't apply — no method is forced:
- graham:          sqrt(22.5 * EPS * BVPS) (Graham's 15 P/E x 1.5 P/B bound)
- peer_multiple:   sector-median P/E x EPS; for styles where metric_relevance
                    (schema 16) marks P/E misleading and P/B primary
                    (financials, real estate, commodities) it is median P/B x BVPS
- fcf_yield:       FCF/share / r — zero-growth perpetuity
- dcf:             two-stage FCF DCF — 5 years at the revenue CAGR, clamped to
                    [0%, 15%], terminal growth per market (ADR 0026)
- ddm:             Gordon growth on dividends/share (payers with >=3 years)
- epv:             Greenwald earnings-power value — normalized EBIT (mean of
                    up to 5 annual operating_income) x (1 - 25% tax) / WACC,
                    minus net debt, per share. Net debt = total_debt − cash
                    (cash added back; conservative when cash absent).
- residual_income: justified P/B — BVPS × [1 + (ROE − r)/(r − g_T)]
                    when ROE > g_T; valued below book when ROE < r
                    (no upward selection bias)
- peg_lynch:       PEG = 1 fair value — EPS × 100 × EPS CAGR; NULL when
                    growth <= 0 (no 5% floor for shrinking companies)
- damodaran_fcff:  Damodaran two-stage FCFF (ADR 0030): NOPAT with fundamental
                    growth (reinvestment = g/ROC, ROC on book capital), 5y at
                    the revenue CAGR then terminal 2.5%, discounted at WACC;
                    net debt netted, no cash credit
- graham_growth:   Graham's revised 1974 formula EPS x (8.5 + 2g%) x 4.4/Y,
                    g = EPS CAGR clamped [0, 15%], Y = 10y + 1% (AAA proxy)
- ev_ebitda_peer:  sector-median EV/EBITDA × implied EBITDA − net debt, per share
- owner_earnings:  Buffett owner earnings — mean 5y(OCF−Capex) perpetuity
                    at r, net debt netted (OCF−Capex is already post-interest;
                    debt is NOT subtracted again — see ADR 0026 amendment)
- easton_mpeg:     APPROXIMATION of Easton Modified PEG (ADR 0030 note).
                    True Easton MPEG uses forward EPS1/EPS2/DPS1 which are
                    not ingested. (EPS × g_eps + r × DPS₀) / r² is kept as a
                    labelled approximation; column stores the approximation.
- intangible_ri:   Peters & Taylor intangible-adjusted residual income
- total_payout_ddm: Boudoukh total shareholder payout DDM

fair_value = median of whatever produced a number (core methods only).
methods = how many core methods spoke. Requires >= MIN_CORE_METHODS core
methods, else fair_value = NULL (no median of 1–2 methods masquerading as
precision).

Dispersion stats (IQR, MAD, min, max) quantify disagreement among methods.
A per-method child table (stock_valuations_methods) stores every method's
raw value, validity, and NULL reason for auditability.

Sector lens comes from sector_styles + metric_relevance (schema 16); annual
histories from financial_facts (EV-9 lines included); shares are implied
(market_cap / close) until shares_outstanding coverage completes. Also writes
the daily sector_metrics aggregates (schema 17) in the same transaction.

DESCRIPTIVE ONLY: nothing here feeds stock_scores/composite without an EV-0
pass (ADR 0026). cost_of_equity = latest 10y + per-market ERP; WACC for
enterprise-value methods; hard constraint r > g_T and WACC > g_T.

Env: PGHOST, PGUSER, PGPASSWORD, PGDATABASE. OK-marker: VALUATION-OK.
"""

import statistics
import sys
from datetime import datetime, timezone

# ---- Pinned assumptions (ADR 0026 / ADR 0030 amendments) ----
# Changing any of these means amending ADR 0026 / 0030.
ERP = {"US": 4.5, "IN": 5.5}                  # equity risk premium, percent per market
TERMINAL_G = {"US": 0.025, "IN": 0.040}       # terminal growth, decimal per market
TAX = 0.25                                      # EPV normalized tax rate
DCF_YEARS = 5
JPB_CAP = 8.0                                   # residual-income multiple cap
DEBT_SPREAD = 0.02                              # synthetic cost-of-debt spread over rf (ADR 0030)
AAA_SPREAD = 1.0                                # AAA-corporate proxy over the 10y, percent (Graham Y)
RR_CAP = 0.9                                    # reinvestment-rate ceiling (Damodaran FCFF)
MIN_CORE_METHODS = 3                            # minimum core methods for a fair_value

HIST_METRICS = ("total_revenue", "eps", "dividends_paid", "ocf", "capex",
                "operating_income", "fcf", "gross_profit", "shares_outstanding",
                "total_assets", "net_income", "total_debt", "current_assets",
                "current_liabilities")
MIN_CORE_METHODS = 3                            # minimum core methods for a fair_value

# Rates are per MARKET, not per universe (ADR 0029: five universes, two markets).
FALLBACK_10Y = {"US": 4.5, "IN": 7.0}
TENOR = {"US": "DGS10", "IN": "IN_GS_10Y"}

# Maximum acceptable age of a rate observation (days). Beyond this, treat as fallback.
RATE_MAX_AGE_DAYS = 45


def market(universe):
    return "IN" if universe.startswith("NIFTY") else "US"


def discount_rates(cur):
    """{market: {"cost_of_equity": r, "wacc": wacc, "terminal_growth": g}}.

    cost_of_equity = latest 10y + per-market ERP (decimal).
    WACC = (E × r + D × kd × (1−tax)) / (E + D), kd = (10y + 2%) × (1−tax).
    Hard constraint: r > g_T and WACC > g_T, else method returns NULL.
    Records whether the rate was observed or a fallback.
    """
    out = {}
    for universe, instrument in TENOR.items():
        cur.execute(
            "SELECT yield, ts FROM bond_yields WHERE instrument=%s "
            "AND ts >= now() - interval '45 days' ORDER BY ts DESC LIMIT 1",
            (instrument,),
        )
        row = cur.fetchone()
        now_utc = datetime.now(timezone.utc)
        if row:
            tenor = float(row[0])
            obs_ts = row[1]
            age_days = (now_utc - obs_ts.replace(tzinfo=timezone.utc)).days if obs_ts else 999
            observed = age_days <= RATE_MAX_AGE_DAYS
        else:
            tenor = FALLBACK_10Y[universe]
            observed = False
            age_days = None
        if not observed:
            print(
                f"WARN {universe}: no fresh {instrument} within "
                f"{RATE_MAX_AGE_DAYS}d — fallback {FALLBACK_10Y[universe]}%",
                flush=True,
            )
        rf = tenor / 100.0
        erp = ERP[universe] / 100.0
        r = rf + erp                                  # cost of equity
        g_t = TERMINAL_G[universe]
        # WACC: kd = (10y + 2% spread) × (1 − tax); market-value weights E=mcap, D=debt
        # Per-symbol WACC is computed in value_one (needs mcap/debt). Here we
        # store the unlevered benchmark WACC = r (no debt) and per-symbol adjusts.
        out[universe] = {
            "cost_of_equity": r,
            "wacc_unlevered": r,
            "terminal_growth": g_t,
            "risk_free": rf,
            "erp": erp,
            "rate_observed": observed,
            "rate_age_days": age_days,
        }
    return out


def style_weights(cur):
    """({sector: style}, {(style, metric): weight})."""
    cur.execute("SELECT sector, style FROM sector_styles")
    styles = dict(cur.fetchall())
    cur.execute("SELECT style, metric, weight FROM metric_relevance")
    weights = {(s, m): w for s, m, w in cur.fetchall()}
    return styles, weights


def load_inputs(cur):
    """{symbol: {...latest snapshot inputs...}} in three bulk queries.

    Adds cash_and_equivalents (EDGAR CashAndCashEquivalentsAtCarryingValue /
    yfinance balance-sheet row; DG-20) for the net-debt bridge.
    """
    cur.execute("SELECT symbol, universe, coalesce(sector,'_default') "
                "FROM universe_constituents WHERE active")
    data = {s: {"universe": u, "sector": sec} for s, u, sec in cur.fetchall()}
    cur.execute("SELECT DISTINCT ON (symbol) symbol, close FROM stock_prices "
                "WHERE ts >= now() - interval '14 days' AND close > 0 "
                "ORDER BY symbol, ts DESC")
    for symbol, close in cur.fetchall():
        if symbol in data:
            data[symbol]["close"] = close
    cur.execute("SELECT DISTINCT ON (symbol, metric) symbol, metric, value "
                "FROM stock_fundamentals WHERE ts >= now() - interval '500 days' "
                "AND metric IN ('eps','shareholder_equity','fcf','market_cap','pe','pb',"
                "'ev_ebitda','roe','operating_margin','total_debt','gross_profit',"
                "'shares_outstanding','total_assets','net_income','operating_income',"
                "'current_assets','current_liabilities','ocf','cash_and_equivalents') "
                "AND (source='yfinance' OR metric NOT IN ('eps','fcf','gross_profit','net_income','operating_income','ocf')) "
                "ORDER BY symbol, metric, ts DESC")
    for symbol, metric, value in cur.fetchall():
        if symbol in data:
            data[symbol][metric] = value
    cur.execute("SELECT DISTINCT ON (symbol, metric) symbol, metric, value "
                "FROM stock_metrics_daily WHERE ts >= now() - interval '14 days' "
                "AND metric IN ('ret_1m','ret_6m','ret_12m','ret_12_1','pos_52w','sma200_ratio','near_high') "
                "ORDER BY symbol, metric, ts DESC")
    for symbol, metric, value in cur.fetchall():
        if symbol in data:
            data[symbol][metric] = value
    cur.execute("SELECT DISTINCT ON (symbol) symbol, composite, value_score, quality_score, "
                "growth_score, momentum_score, risk_score FROM stock_scores "
                "WHERE ts >= now() - interval '14 days' ORDER BY symbol, ts DESC")
    for sym, comp, vs, qs, gs, ms, rs in cur.fetchall():
        if sym in data:
            data[sym]["scores"] = (comp, vs, qs, gs, ms, rs)
    return data


def load_history(cur):
    """{symbol: {metric: [(period_end, value) ascending]}} — ANNUAL rows only,
    first-filed value per period (financial_facts is point-in-time, DQ-2)."""
    cur.execute("SELECT DISTINCT ON (symbol, metric, period_end) "
                "symbol, metric, period_end, value FROM financial_facts "
                "WHERE metric = ANY(%s) AND duration_days BETWEEN 300 AND 400 "
                "ORDER BY symbol, metric, period_end, filed DESC",
                (list(HIST_METRICS),))
    hist = {}
    for symbol, metric, end, value in cur.fetchall():
        hist.setdefault(symbol, {}).setdefault(metric, []).append((end, value))
    for metrics in hist.values():
        for series in metrics.values():
            series.sort()
    return hist


def cagr(series, min_periods=3):
    """Compound annual growth between the first and last positive values."""
    pts = [(d, v) for d, v in series if isinstance(v, (int, float)) and v > 0]
    if len(pts) < min_periods:
        return None
    (d0, v0), (d1, v1) = pts[0], pts[-1]
    years = (d1 - d0).days / 365.25
    if years < 1:
        return None
    return (v1 / v0) ** (1 / years) - 1


def clamp(v, lo, hi):
    return None if v is None else max(lo, min(hi, v))


def latest_annual(hist_m):
    """Last annual value of a series, or None."""
    return hist_m[-1][1] if hist_m else None


def latest_fcf(hist, snap):
    """Annual FCF: EDGAR ocf-capex for the latest shared period; else the fcf
    series (Yahoo leg); else the stock_fundamentals snapshot value."""
    ocf = dict(hist.get("ocf", []))
    capex = dict(hist.get("capex", []))
    shared = sorted(set(ocf) & set(capex))
    if shared:
        end = shared[-1]
        return ocf[end] - capex[end]
    fcf = latest_annual(hist.get("fcf", []))
    return fcf if fcf is not None else snap.get("fcf")


MEDIAN_METRICS = ("pe", "pb", "ev_ebitda", "roe", "operating_margin")
MEDIAN_CAP = {"pe": 200, "pb": 200, "ev_ebitda": 200, "roe": 5, "operating_margin": 1}

MEDIAN_MIN_N = 5   # a "sector median" over fewer inputs is noise, not a view


def sector_medians(data):
    """{(universe, sector): {metric: median}} over sane positive values;
    a metric with fewer than MEDIAN_MIN_N inputs stays absent."""
    buckets = {}
    for d in data.values():
        key = (d["universe"], d["sector"])
        for m in MEDIAN_METRICS:
            v = d.get(m)
            if isinstance(v, (int, float)) and 0 < v < MEDIAN_CAP[m]:
                buckets.setdefault(key, {}).setdefault(m, []).append(v)
    return {key: {m: statistics.median(vs) for m, vs in ms.items()
                  if len(vs) >= MEDIAN_MIN_N}
            for key, ms in buckets.items()}


def value_one(d, hist, medians, styles, weights, rates):
    """Dict of method values + fair/upside/growth, per-method validity, and
    dispersion stats, or None without a close.

    Adds per-method validity entries (method_key → {"value": v, "valid": bool,
    "null_reason": str}) for the child audit table.
    """
    close = d.get("close")
    if not close:
        return None
    style = styles.get(d["sector"], "default")
    w = lambda metric: weights.get((style, metric), weights.get(("default", metric), 2))  # noqa: E731
    mkt = rates[market(d["universe"])]
    r = mkt["cost_of_equity"]
    g_terminal = mkt["terminal_growth"]
    med = medians.get((d["universe"], d["sector"]), {})

    # Hard constraints: r > g_T and WACC > g_T (perpetuity / terminal math).
    if r <= g_terminal:
        return None

    mcap, eps, equity = d.get("market_cap"), d.get("eps"), d.get("shareholder_equity")
    cash = d.get("cash_and_equivalents") or 0
    shares = mcap / close if mcap and mcap > 0 else None
    bvps = equity / shares if shares and equity and equity > 0 else None

    # Net debt bridge: net_debt = max(total_debt − cash, 0).
    # Cash-rich names get their cash added back; when cash is unknown this
    # errs conservative (debt not fully netted) — see ADR 0026 amendment.
    gross_debt = d.get("total_debt") or 0
    net_debt = max(gross_debt - cash, 0)

    out = {"discount_rate": r, "growth_used": None,
           "method_validity": {}}
    validity = out["method_validity"]

    def _set(key, value, valid, reason=""):
        out[key] = value
        validity[key] = {"value": value, "valid": valid, "null_reason": reason}

    # ── Graham Number ──
    _set("graham",
         ((22.5 * eps * bvps) ** 0.5
          if eps and eps > 0 and bvps and bvps > 0 else None),
         bool(eps and eps > 0 and bvps and bvps > 0),
         "EPS<=0 or BVPS<=0" if not (eps and eps > 0 and bvps and bvps > 0) else "")

    # ── Sector peer multiple ──
    if w("pe") <= 1 and w("pb") >= 3:
        _set("peer_multiple",
             med.get("pb") * bvps if med.get("pb") and bvps else None,
             bool(med.get("pb") and bvps),
             "no sector P/B median or BVPS" if not (med.get("pb") and bvps) else "")
    else:
        _set("peer_multiple",
             (med.get("pe") * eps
              if med.get("pe") and eps and eps > 0 else None),
             bool(med.get("pe") and eps and eps > 0),
             "no sector P/E median or EPS<=0" if not (med.get("pe") and eps and eps > 0) else "")

    # ── FCF perpetuity ──
    fcf0 = latest_fcf(hist, d)
    fcf_ok = fcf0 and fcf0 > 0 and shares and w("fcf") > 0
    _set("fcf_yield", fcf0 / shares / r if fcf_ok else None,
         bool(fcf_ok),
         "FCF<=0 or no shares or style weight=0" if not fcf_ok else "")

    # ── Two-stage DCF ──
    g = clamp(cagr(hist.get("total_revenue", [])), 0.0, 0.15)
    if fcf_ok and g is not None and r > g_terminal:
        out["growth_used"] = g
        pv, f = 0.0, fcf0
        for t in range(1, DCF_YEARS + 1):
            f *= 1 + g
            pv += f / (1 + r) ** t
        pv += (f * (1 + TERMINAL_G[market(d["universe"])]) / (r - TERMINAL_G[market(d["universe"])])) / (1 + r) ** DCF_YEARS
        _set("dcf", pv / shares, True, "")
    else:
        _set("dcf", None, bool(fcf_ok and g is not None),
             "FCF not OK or growth unavailable or r<=g_T" if not (fcf_ok and g is not None and r > g_terminal) else "")

    # ── Gordon DDM ──
    divs = hist.get("dividends_paid", [])
    d0 = latest_annual(divs)
    gd = clamp(cagr(divs), 0.0, min(0.08, r - 0.01))
    _set("ddm",
         (d0 / shares * (1 + gd) / (r - gd)
          if d0 and d0 > 0 and shares and gd is not None and r > gd else None),
         bool(d0 and d0 > 0 and shares and gd is not None and r > gd),
         "no dividends or r<=g_div" if not (d0 and d0 > 0 and shares and gd is not None and r > gd) else "")

    # ── Greenwald EPV (uses WACC for unlevered NOPAT) ──
    ebits = [v for _e, v in hist.get("operating_income", [])[-5:]
             if isinstance(v, (int, float))]
    # Per-symbol WACC: needs mcap and debt for weights
    if shares and mcap and mcap > 0:
        e_val = mcap
        d_val = net_debt
        total_v = e_val + d_val
        if total_v > 0:
            rf = mkt["risk_free"]
            kd = (rf + DEBT_SPREAD) * (1 - TAX)
            wacc_sym = (e_val * r + d_val * kd) / total_v
        else:
            wacc_sym = r
    else:
        wacc_sym = r

    if ebits and shares and wacc_sym > g_terminal:
        epv_equity = (statistics.mean(ebits) * (1 - TAX) / wacc_sym) - net_debt
        _set("epv", epv_equity / shares if epv_equity > 0 else None,
             bool(epv_equity > 0),
             "EPV equity<=0" if not (epv_equity > 0) else "")
    else:
        _set("epv", None, bool(ebits and shares and wacc_sym > g_terminal),
             "no EBIT or no shares or WACC<=g_T" if not (ebits and shares and wacc_sym > g_terminal) else "")

    # ── Residual Income (Ohlson/Penman justified P/B) ──
    # BVPS × [1 + (ROE − r)/(r − g_T)] = BVPS × (ROE − g_T)/(r − g_T).
    # No roe > r exclusion: when ROE < r the value falls below book (correct).
    roe = d.get("roe")
    if roe is not None and bvps and roe > g_terminal and r > g_terminal:
        jpb = min((roe - g_terminal) / (r - g_terminal), JPB_CAP)
        _set("residual_income", jpb * bvps, True, "")
    else:
        _set("residual_income", None,
             bool(roe is not None and bvps and roe > g_terminal and r > g_terminal),
             "ROE<=g_T or no BVPS or r<=g_T" if not (roe is not None and bvps and roe > g_terminal and r > g_terminal) else "")

    # ── Lynch PEG (no 5% floor — NULL when growth<=0) ──
    ge = clamp(cagr(hist.get("eps", [])), -0.50, 0.25)
    _set("peg_lynch",
         (eps * ge * 100 if eps and eps > 0 and ge is not None and ge > 0 else None),
         bool(eps and eps > 0 and ge is not None and ge > 0),
         "EPS<=0 or growth<=0" if not (eps and eps > 0 and ge is not None and ge > 0) else "")

    # ── Damodaran FCFF (ADR 0030) ──
    _set("damodaran_fcff", None, False, "placeholder")
    ebit0 = latest_annual(hist.get("operating_income", []))
    debt_for_wacc = net_debt
    if (ebit0 and ebit0 > 0 and shares and mcap and mcap > 0 and equity and equity > 0
            and g is not None):
        nopat = ebit0 * (1 - TAX)
        invested_capital = debt_for_wacc + equity
        roc = nopat / invested_capital if invested_capital > 0 else None
        rf = mkt["risk_free"]
        kd = (rf + DEBT_SPREAD) * (1 - TAX)
        total_v = mcap + debt_for_wacc
        wacc_dam = (mcap * r + debt_for_wacc * kd) / total_v if total_v > 0 else r
        if roc is not None and roc > TERMINAL_G[market(d["universe"])] and wacc_dam > TERMINAL_G[market(d["universe"])]:
            rr = clamp(g / roc, 0.0, RR_CAP)
            pv, n = 0.0, nopat
            for t in range(1, DCF_YEARS + 1):
                n *= 1 + g
                pv += n * (1 - rr) / (1 + wacc_dam) ** t
            rr_t = clamp(TERMINAL_G[market(d["universe"])] / roc, 0.0, RR_CAP)
            tv = n * (1 + TERMINAL_G[market(d["universe"])]) * (1 - rr_t) / (wacc_dam - TERMINAL_G[market(d["universe"])])
            pv += tv / (1 + wacc_dam) ** DCF_YEARS
            eq_value = pv - net_debt
            _set("damodaran_fcff", eq_value / shares if eq_value > 0 else None,
                 bool(eq_value > 0),
             "equity value<=0" if not (eq_value > 0) else "")
        else:
            validity["damodaran_fcff"]["null_reason"] = ("ROC<=g_T or WACC<=g_T or invalid inputs"
                                                         if roc is not None else "EBIT<=0 or no shares/debt/equity")
    else:
        validity["damodaran_fcff"]["null_reason"] = ("EBIT<=0 or missing inputs or g unavailable"
                                                     if not (ebit0 and ebit0 > 0 and shares and mcap and mcap > 0 and equity and equity > 0 and g is not None) else "")

    # ── Graham 1974 growth (Y = 10y + 1%, documented proxy) ──
    gg = clamp(cagr(hist.get("eps", [])), 0.0, 0.15)
    y_pct = (mkt["risk_free"] * 100) + AAA_SPREAD
    _set("graham_growth",
         (eps * (8.5 + 2 * gg * 100) * 4.4 / y_pct
          if eps and eps > 0 and gg is not None and y_pct > 0 else None),
         bool(eps and eps > 0 and gg is not None and y_pct > 0),
         "EPS<=0 or growth unavailable or Y<=0" if not (eps and eps > 0 and gg is not None and y_pct > 0) else "")

    # ── Extended Practitioner methods ──
    # 11. EV/EBITDA sector peer multiple
    _set("ev_ebitda_peer", None, False, "placeholder")
    ev_ebitda = d.get("ev_ebitda")
    med_ev = med.get("ev_ebitda")
    if w("ev_ebitda") > 0 and ev_ebitda and ev_ebitda > 0 and med_ev and mcap and shares:
        implied_ebitda = (mcap + net_debt) / ev_ebitda
        eq_ev_peer = med_ev * implied_ebitda - net_debt
        _set("ev_ebitda_peer", eq_ev_peer / shares if eq_ev_peer > 0 else None,
             bool(eq_ev_peer > 0),
             "equity value<=0" if not (eq_ev_peer > 0) else "")
    else:
        validity["ev_ebitda_peer"]["null_reason"] = ("style weight=0 or invalid inputs"
                                                     if not (w("ev_ebitda") > 0 and ev_ebitda and ev_ebitda > 0 and med_ev and mcap and shares) else "")

    # 12. Buffett Owner Earnings (OCF − Capex is already post-interest;
    #     do NOT subtract total debt again — that double-counts debt).
    _set("owner_earnings", None, False, "placeholder")
    ocf_map = dict(hist.get("ocf", []))
    capex_map = dict(hist.get("capex", []))
    shared_fcfs = [ocf_map[dt] - capex_map[dt] for dt in sorted(set(ocf_map) & set(capex_map))[-5:]]
    if not shared_fcfs:
        shared_fcfs = [v for _dt, v in hist.get("fcf", [])[-5:] if isinstance(v, (int, float))]
    if not shared_fcfs and fcf0:
        shared_fcfs = [fcf0]
    if shared_fcfs and shares and w("fcf") > 0 and r > TERMINAL_G[market(d["universe"])]:
        norm_fcf = statistics.mean(shared_fcfs)
        oe_eq = norm_fcf * (1 + TERMINAL_G[market(d["universe"])]) / (r - TERMINAL_G[market(d["universe"])]) - net_debt
        _set("owner_earnings", oe_eq / shares if oe_eq > 0 else None,
             bool(oe_eq > 0),
             "equity value<=0" if not (oe_eq > 0) else "")
    else:
        validity["owner_earnings"]["null_reason"] = ("no FCF history or style weight=0 or r<=g_T"
                                                     if not (shared_fcfs and shares and w("fcf") > 0 and r > TERMINAL_G[market(d["universe"])]) else "")

    # 13. Easton / Ohlson-Juettner Modified PEG (APPROXIMATION)
    #     True Easton MPEG = (EPS₂ − EPS₁ + r·DPS₁) / r² with forward data.
    #     Forward EPS/DPS are not ingested; this stored value is the labelled
    #     approximation (EPS·g_eps + r·DPS₀) / r² — see ADR 0030 note.
    dps0 = (d0 / shares) if (d0 and d0 > 0 and shares) else 0.0
    _set("easton_mpeg",
         ((eps * ge + r * dps0) / (r ** 2)
          if eps and eps > 0 and ge is not None and r > 0 else None),
         bool(eps and eps > 0 and ge is not None and r > 0),
         "EPS<=0 or growth unavailable" if not (eps and eps > 0 and ge is not None and r > 0) else "")

    # 14. Intangible-Adjusted Residual Income / Total q (Peters & Taylor 2017)
    _set("intangible_ri", None, False, "placeholder")
    gp0 = latest_annual(hist.get("gross_profit", [])) or d.get("gross_profit")
    ebit0_ri = latest_annual(hist.get("operating_income", []))
    if (gp0 is not None and ebit0_ri is not None and gp0 > ebit0_ri
            and equity and equity > 0 and shares and roe is not None):
        overhead = gp0 - ebit0_ri
        k_int = 1.5 * overhead
        adj_eq = equity + k_int
        adj_ni = roe * equity + 0.10 * overhead
        adj_roe = adj_ni / adj_eq
        adj_bvps = adj_eq / shares
        if adj_roe > r and r > TERMINAL_G[market(d["universe"])]:
            adj_jpb = min((adj_roe - TERMINAL_G[market(d["universe"])]) / (r - TERMINAL_G[market(d["universe"])]), JPB_CAP)
            _set("intangible_ri", adj_jpb * adj_bvps, True, "")
        else:
            validity["intangible_ri"]["null_reason"] = ("adj ROE<=r or r<=g_T"
                                                        if not (adj_roe > r and r > TERMINAL_G[market(d["universe"])]) else "")
    else:
        validity["intangible_ri"]["null_reason"] = ("GP<=EBIT or missing equity/ROE/shares"
                                                    if not (gp0 is not None and ebit0_ri is not None and gp0 > ebit0_ri and equity and equity > 0 and shares and roe is not None) else "")

    # 15. Total Payout DDM (Dividends + Net Buybacks)
    _set("total_payout_ddm", None, False, "placeholder")
    sh_hist = [(dt, v) for dt, v in hist.get("shares_outstanding", [])
               if isinstance(v, (int, float)) and v > 0]
    buyback_cash = 0.0
    if len(sh_hist) >= 2 and sh_hist[-1][1] < sh_hist[-2][1] and mcap:
        bb_yield = min(0.08, (sh_hist[-2][1] - sh_hist[-1][1]) / sh_hist[-2][1])
        buyback_cash = bb_yield * mcap
    tot_payout = (d0 if d0 and d0 > 0 else 0.0) + buyback_cash
    if fcf0 and fcf0 > 0:
        tot_payout = min(tot_payout, fcf0)
    gp_rate = gd if gd is not None else clamp(g, 0.0, min(0.08, r - 0.01))
    if tot_payout > 0 and buyback_cash > 0 and shares and gp_rate is not None and r > gp_rate:
        _set("total_payout_ddm",
             (tot_payout / shares) * (1 + gp_rate) / (r - gp_rate),
             True, "")
    else:
        validity["total_payout_ddm"]["null_reason"] = ("payout<=0 or no buybacks or r<=g_p"
                                                       if not (tot_payout > 0 and buyback_cash > 0 and shares and gp_rate is not None and r > gp_rate) else "")

    # ── Leveraged Buyout valuation ──
    # EBITDA is not directly ingested; operating_income is used as a proxy.
    lbo_inputs = {
        "ebitda": d.get("operating_income"),
        "fcf": d.get("fcf"),
        "net_debt": net_debt,
        "shares_out": d.get("shares_outstanding") or shares,
    }
    lbo_val = lbo_valuation(lbo_inputs)
    lbo_ok = (lbo_inputs["ebitda"] is not None and lbo_inputs["fcf"] is not None
              and lbo_inputs["net_debt"] is not None and lbo_inputs["shares_out"] is not None)
    _set("lbo", lbo_val, bool(lbo_ok and lbo_val is not None),
         "missing EBITDA/operating_income, fcf, net_debt or shares_out"
         if not lbo_ok else "")

    # ── Aggregate core methods ──
    core_vals = [out[k] for k in METHOD_COLS if out.get(k) is not None]
    out["core_methods"] = core_vals
    out["core_method_count"] = len(core_vals)
    out["methods"] = len(core_vals)  # alias for backward-compatible test/column name

    # Minimum method count: no fair_value from < MIN_CORE_METHODS methods.
    if len(core_vals) >= MIN_CORE_METHODS:
        out["fair_value"] = statistics.median(core_vals)
        out["upside_pct"] = ((out["fair_value"] / close - 1) * 100)
    else:
        out["fair_value"] = None
        out["upside_pct"] = None

    # ── Dispersion statistics ──
    if out["fair_value"] is not None:
        sorted_vals = sorted(core_vals)
        n = len(sorted_vals)
        q1 = sorted_vals[n // 4]
        q3 = sorted_vals[3 * n // 4]
        med = out["fair_value"]
        abs_devs = [abs(v - med) for v in core_vals]
        out["valuation_iqr"] = q3 - q1
        out["valuation_mad"] = statistics.median(abs_devs)
        out["valuation_min"] = min(core_vals)
        out["valuation_max"] = max(core_vals)
        out["valuation_dispersion_pct"] = ((q3 - q1) / med) if med else None
    else:
        out["valuation_iqr"] = None
        out["valuation_mad"] = None
        out["valuation_min"] = None
        out["valuation_max"] = None
        out["valuation_dispersion_pct"] = None

    # ── Practitioner / Academic lens medians ──
    prac_vals = [out[k] for k in PRACTITIONER_COLS if out.get(k) is not None]
    acad_vals = [out[k] for k in ACADEMIC_COLS if out.get(k) is not None]
    all_vals = prac_vals + acad_vals
    out["practitioner_methods"] = len(prac_vals)
    out["practitioner_fair_value"] = statistics.median(prac_vals) if prac_vals else None
    out["academic_methods"] = len(acad_vals)
    out["academic_fair_value"] = statistics.median(acad_vals) if acad_vals else None
    out["all_methods"] = len(all_vals)
    out["all_fair_value"] = statistics.median(all_vals) if all_vals else None

    return out


def lbo_valuation(financials: dict, assumptions: dict = None) -> float | None:
    """
    Leveraged Buyout fair value per share.

    LBO fair value = (Exit EV - Net Debt at Exit) / (1 + hurdle)^years
    Exit EV = Exit EBITDA × Exit Multiple
    Net Debt at Exit = Entry Debt - Cumulative FCF during hold

    Required from financials: ebitda, fcf, net_debt, shares_out
    Returns None if any required field is missing or invalid.

    Default assumptions:
        entry_multiple = 8.0x EBITDA
        exit_multiple  = entry_multiple
        debt_pct       = 0.60 (60% debt / 40% equity)
        interest_rate  = 0.08
        hold_years     = 5
        hurdle_rate    = 0.20 (20% IRR target)
        tax_rate       = 0.25
    """
    defaults = {
        "entry_multiple": 8.0,
        "exit_multiple": None,   # None -> same as entry_multiple
        "debt_pct": 0.60,
        "interest_rate": 0.08,
        "hold_years": 5,
        "hurdle_rate": 0.20,
        "tax_rate": 0.25,
    }
    if assumptions:
        defaults.update(assumptions)

    ebitda = financials.get("ebitda")
    fcf = financials.get("fcf")
    net_debt = financials.get("net_debt")
    shares_out = financials.get("shares_out")

    if ebitda is None or fcf is None or net_debt is None or shares_out is None:
        return None
    if ebitda <= 0 or fcf <= 0 or shares_out <= 0:
        return None

    entry_multiple = float(defaults["entry_multiple"])
    exit_multiple = float(defaults["exit_multiple"] or entry_multiple)
    debt_pct = float(defaults["debt_pct"])
    hold_years = int(defaults["hold_years"])
    hurdle_rate = float(defaults["hurdle_rate"])

    # 1. Entry EV = EBITDA x entry multiple
    entry_ev = ebitda * entry_multiple

    # 2. Entry Debt = Entry EV x debt %
    entry_debt = entry_ev * debt_pct

    # 3-4. Cumulative FCF over hold period, applied to debt paydown
    cumulative_fcf = fcf * hold_years

    # 5. Exit EBITDA (no growth by default)
    exit_ebitda = ebitda

    # 6. Exit EV = Exit EBITDA x exit multiple
    exit_ev = exit_ebitda * exit_multiple

    # 7. Exit Net Debt = Entry Debt - Cumulative FCF (floored at zero)
    exit_net_debt = max(entry_debt - cumulative_fcf, 0.0)

    # 8. Equity Value at exit = Exit EV - Exit Net Debt
    equity_value = exit_ev - exit_net_debt
    if equity_value <= 0:
        return None

    # 9. PV of equity = Equity Value / (1 + hurdle)^years
    pv_equity = equity_value / ((1.0 + hurdle_rate) ** hold_years)

    # 10. Per share
    return pv_equity / shares_out


def residual_income_valuation(financials: dict, assumptions: dict = None) -> float | None:
    """
    Damodaran-style Residual Income (RI) valuation per share.

    Value = Book Value + PV of (ROE_t - ke) x BV_{t-1} over forecast years
            + Terminal (persisting residual income)

    Required from financials: book_value_per_share, roe, cost_of_equity (ke)
    Returns None if any required field is missing or invalid.

    Default assumptions:
        forecast_years     = 5
        roe_fade           = linear to industry median (or to ke) over forecast
        terminal_growth    = 0.03
        persistence_factor = 0.4 (RI persists at 40% beyond forecast)
    """
    defaults = {
        "forecast_years": 5,
        "terminal_growth": 0.03,
        "persistence_factor": 0.4,
        "industry_median_roe": None,   # fade target; None -> fade to cost of equity
    }
    if assumptions:
        defaults.update(assumptions)

    book_value = financials.get("book_value_per_share")
    roe = financials.get("roe")
    ke = financials.get("cost_of_equity")

    if book_value is None or roe is None or ke is None:
        return None
    if book_value <= 0 or ke <= 0:
        return None

    forecast_years = int(defaults["forecast_years"])
    terminal_growth = float(defaults["terminal_growth"])
    persistence = float(defaults["persistence_factor"])
    fade_target = defaults["industry_median_roe"]
    if fade_target is None:
        fade_target = ke

    # PV of residual income over the forecast window, ROE fading linearly
    # from today's roe to fade_target over forecast_years.
    pv_ri = 0.0
    for t in range(1, forecast_years + 1):
        roe_t = roe + (fade_target - roe) * t / forecast_years
        ri_t = (roe_t - ke) * book_value
        pv_ri += ri_t / ((1.0 + ke) ** t)

    # Terminal value: residual income persists at persistence_factor beyond
    # the forecast window, growing at terminal_growth.
    ri_terminal_year = (fade_target - ke) * book_value
    terminal = 0.0
    if ke > terminal_growth and ri_terminal_year > 0:
        continuing_ri = persistence * ri_terminal_year
        terminal = continuing_ri / (ke - terminal_growth) / ((1.0 + ke) ** forecast_years)

    return book_value + pv_ri + terminal


def reconcile_methods(valuations: dict[str, float | None],
                      threshold: float = 0.30) -> dict:
    """
    Cross-method reconciliation: compute the median of the non-None method
    values and flag any method deviating more than `threshold` (default 30%)
    from it.

    valuations: {method_key: fair_value_or_None} — the 15 methods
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


def monte_carlo_valuation(base_valuation_fn, param_distributions,
                          n_sims: int = 5000, seed: int = 42):
    """
    Monte Carlo wrapper for any valuation method (FinRobot Monte Carlo operator).

    Runs `n_sims` simulations, drawing each parameter from its declared
    distribution, and returns the percentile distribution of the resulting
    fair values. Not a standalone valuation method — a modifier for DCF/DDM
    or any callable taking **params -> fair_value (float or None).

    base_valuation_fn: callable taking **params -> fair_value
    param_distributions: {param_name: (dist_type, args)}
        dist_type: "normal" | "lognormal" | "uniform" | "triangular"
        args: normal/lognormal -> (mean, sigma); uniform -> (low, high);
              triangular -> (low, high, mode)
    n_sims: number of simulations (default 5000)
    seed: RNG seed for reproducibility (default 42)
    Returns: {"p10": v, "p50": v, "p90": v, "mean": v, "std": v,
              "samples": [...]}, or None if no simulation produced a value.
    """
    import math
    import random

    rng = random.Random(seed)
    samples = []
    for _ in range(int(n_sims)):
        params = {}
        for name, (dist, args) in param_distributions.items():
            if dist == "normal":
                params[name] = rng.gauss(*args)
            elif dist == "lognormal":
                mu, sigma = args
                params[name] = math.exp(rng.gauss(mu, sigma))
            elif dist == "uniform":
                params[name] = rng.uniform(*args)
            elif dist == "triangular":
                params[name] = rng.triangular(*args)
            else:
                raise ValueError(f"unknown dist_type {dist!r}")
        val = base_valuation_fn(**params)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            samples.append(float(val))
    if not samples:
        return None
    samples.sort()
    n = len(samples)

    def _pct(p):
        k = (n - 1) * p / 100.0
        f = int(math.floor(k))
        c = int(math.ceil(k))
        if f == c:
            return samples[f]
        return samples[f] + (k - f) * (samples[c] - samples[f])

    mean = sum(samples) / n
    variance = sum((x - mean) ** 2 for x in samples) / n
    return {
        "p10": _pct(10), "p50": _pct(50), "p90": _pct(90),
        "mean": mean, "std": math.sqrt(variance),
        "samples": samples[:100],
    }


def peer_screen(target_symbol, query_fn, universe="NIFTY500", metrics=None,
                max_peers: int = 20):
    """
    Automated comparable-company analysis (FinRobot peer-screen operator).

    Gets the target's sector + market cap, selects peers in the same sector
    with market cap within 0.5x–2.0x of the target, fetches the latest
    normalized multiples for each, and returns target vs peer-median.

    query_fn: callable(sql, args) -> list[tuple] (the existing DB connection)
    universe: target universe (default NIFTY500)
    metrics: normalized metric keys to compute; default
        ["ev_ebitda", "pe", "pb", "ev_revenue", "p_fcf"]
    max_peers: cap on peers returned, closest by market-cap proximity first

    Returns: {"target": {...}, "peers": [ {...} ], "peer_median": {...},
              "target_vs_peer_pct": {...}, "peer_count": int}
    or None if the target has no usable sector/market cap or no peers.
    """
    if metrics is None:
        metrics = ["ev_ebitda", "pe", "pb", "ev_revenue", "p_fcf"]

    # 1. Target: sector from universe_constituents; market cap from fundamentals.
    rows = query_fn(
        "SELECT sector FROM universe_constituents WHERE symbol=%s AND active",
        (target_symbol,))
    if not rows or not rows[0][0]:
        return None
    sector = rows[0][0]

    mcap_rows = query_fn(
        "SELECT value FROM stock_fundamentals WHERE symbol=%s AND metric='market_cap' "
        "AND ts >= now() - interval '400 days' ORDER BY ts DESC LIMIT 1",
        (target_symbol,))
    target_mcap = mcap_rows[0][0] if mcap_rows and mcap_rows[0][0] else None
    if target_mcap is None or target_mcap <= 0:
        return None

    # 2. Peer candidates: same sector, active, exclude the target.
    cand_rows = query_fn(
        "SELECT symbol FROM universe_constituents WHERE sector=%s AND active "
        "AND symbol<>%s",
        (sector, target_symbol))
    candidates = [r[0] for r in cand_rows]

    # 3. Peer market caps (latest) → keep those within 0.5x–2.0x of target.
    peer_caps = {}
    if candidates:
        placeholders = ",".join("%s" for _ in candidates)
        cap_rows = query_fn(
            f"SELECT DISTINCT ON (symbol) symbol, value FROM stock_fundamentals "
            f"WHERE symbol IN ({placeholders}) AND metric='market_cap' "
            f"AND ts >= now() - interval '400 days' "
            f"ORDER BY symbol, ts DESC",
            tuple(candidates))
        peer_caps = {s: v for s, v in cap_rows if v and v > 0}
    lo, hi = 0.5 * target_mcap, 2.0 * target_mcap
    peers = [s for s, c in peer_caps.items() if lo <= c <= hi]
    peers.sort(key=lambda s: abs(peer_caps[s] - target_mcap))
    peers = peers[:max_peers]
    if not peers:
        return None

    # 4. Latest normalized metrics for target + peers.
    symbols = [target_symbol] + peers
    placeholders = ",".join("%s" for _ in symbols)
    metric_rows = query_fn(
        f"SELECT DISTINCT ON (symbol, metric) symbol, metric, value "
        f"FROM stock_fundamentals WHERE symbol IN ({placeholders}) "
        f"AND metric IN ('pe','pb','ev_ebitda','total_revenue','fcf',"
        f"'market_cap','total_debt','cash_and_equivalents') "
        f"AND ts >= now() - interval '400 days' "
        f"ORDER BY symbol, metric, ts DESC",
        tuple(symbols))
    snap = {}
    for symbol, metric, value in metric_rows:
        snap.setdefault(symbol, {})[metric] = value

    def _norm(sym):
        s = snap.get(sym, {})
        mcap = s.get("market_cap") or 0
        debt = s.get("total_debt") or 0
        cash = s.get("cash_and_equivalents") or 0
        ev = mcap + max(debt - cash, 0)
        rev = s.get("total_revenue") or 0
        fcf = s.get("fcf") or 0
        out = {}
        if s.get("pe"):
            out["pe"] = s["pe"]
        if s.get("pb"):
            out["pb"] = s["pb"]
        if s.get("ev_ebitda"):
            out["ev_ebitda"] = s["ev_ebitda"]
        if ev and rev > 0:
            out["ev_revenue"] = ev / rev
        if mcap > 0 and fcf > 0:
            out["p_fcf"] = mcap / fcf
        out["market_cap"] = mcap
        return out

    target_metrics = _norm(target_symbol)
    peer_metrics_list = [_norm(s) for s in peers]

    # 5. Peer medians per metric (need >= 2 peers for a meaningful median).
    peer_median = {}
    for m in metrics:
        vals = [pm.get(m) for pm in peer_metrics_list if pm.get(m) is not None]
        if len(vals) >= 2:
            peer_median[m] = statistics.median(vals)

    # 6. Target vs peer-median percent.
    target_vs_peer_pct = {}
    for m, med in peer_median.items():
        tv = target_metrics.get(m)
        if tv is not None and med:
            target_vs_peer_pct[m] = (tv / med - 1.0) * 100.0

    peers_out = []
    for s, pm in zip(peers, peer_metrics_list):
        peers_out.append({
            "symbol": s,
            "market_cap": pm.get("market_cap"),
            **{m: pm.get(m) for m in metrics},
        })

    return {
        "target": {
            "symbol": target_symbol,
            "sector": sector,
            "market_cap": target_mcap,
            **{m: target_metrics.get(m) for m in metrics},
        },
        "peers": peers_out,
        "peer_median": peer_median,
        "target_vs_peer_pct": target_vs_peer_pct,
        "peer_count": len(peers),
    }


def _mean(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return sum(vals) / len(vals) if vals else None


def sector_rows(data, medians, upsides, today):
    """sector_metrics rows: medians + equal-weighted returns + median upside."""
    groups = {}
    for symbol, d in data.items():
        groups.setdefault((d["universe"], d["sector"]), []).append(symbol)
    rows = []
    for (universe, sector), symbols in sorted(groups.items()):
        med = medians.get((universe, sector), {})
        ups = [upsides[s] for s in symbols if upsides.get(s) is not None]
        rows.append((universe, sector, today, len(symbols),
                     med.get("pe"), med.get("pb"), med.get("ev_ebitda"),
                     med.get("roe"), med.get("operating_margin"),
                     _mean(data[s].get("ret_6m") for s in symbols),
                     _mean(data[s].get("ret_12m") for s in symbols),
                     statistics.median(ups) if len(ups) >= MEDIAN_MIN_N else None))
    return rows


def method_rows(symbol, today, out):
    """One row per method for the stock_valuation_methods child audit table."""
    rows = []
    validity = out.get("method_validity", {})
    for col in METHOD_COLS + EXTENDED_COLS:
        vinfo = validity.get(col, {"value": out.get(col), "valid": out.get(col) is not None, "null_reason": ""})
        rows.append((
            symbol, today, col,
            vinfo["value"],
            vinfo["valid"],
            vinfo.get("null_reason", ""),
            out.get("growth_used"),
            out.get("discount_rate"),
        ))
    return rows


METHOD_COLS = ("graham", "peer_multiple", "fcf_yield", "dcf", "ddm", "epv",
               "residual_income", "peg_lynch", "damodaran_fcff", "graham_growth")
PRACTITIONER_COLS = ("graham", "graham_growth", "peg_lynch", "peer_multiple",
                     "ev_ebitda_peer", "fcf_yield", "dcf", "owner_earnings")
ACADEMIC_COLS = ("residual_income", "intangible_ri", "easton_mpeg",
                 "damodaran_fcff", "epv", "ddm", "total_payout_ddm")
EXTENDED_COLS = ("ev_ebitda_peer", "owner_earnings", "easton_mpeg",
                 "intangible_ri", "total_payout_ddm", "lbo")

VALUATION_CATALOG = (
    ("graham", "Graham Number", "valuation", "Practitioner", "Graham Conservative",
     "Graham (1949, The Intelligent Investor)", "sqrt(22.5 * EPS * BVPS)", "stock_valuations", 1),
    ("graham_growth", "Graham 1974 Growth", "valuation", "Practitioner", "Graham Conservative",
     "Graham (1974, The Decade 1965-1974)", "EPS * (8.5 + 2 * g_eps%) * 4.4 / Y_AAA%", "stock_valuations", 2),
    ("peg_lynch", "Lynch PEG = 1.0", "valuation", "Practitioner", "GARP & Peer Multiples",
     "Lynch (1989, One Up On Wall Street)", "EPS * 100 * clamp(g_eps, 0%, 25%) [NULL if g<=0]", "stock_valuations", 3),
    ("peer_multiple", "Sector P/E or P/B Peer", "valuation", "Practitioner", "GARP & Peer Multiples",
     "Street Comps (ADR 0026)", "median(PE_sector) * EPS (or median(PB_sector) * BVPS for financials)", "stock_valuations", 4),
    ("ev_ebitda_peer", "EV/EBITDA Sector Peer", "valuation", "Practitioner", "GARP & Peer Multiples",
     "Koller, Goedhart & Wessels (2020, McKinsey Valuation)", "(median(EV_EBITDA_sector) * implied_EBITDA - net_debt) / shares", "stock_valuations", 5),
    ("fcf_yield", "FCF Perpetuity", "valuation", "Practitioner", "Cash-Flow & Buffett",
     "Practitioner Cash-Yield Floor (ADR 0026)", "(FCF_0 / shares) / r", "stock_valuations", 6),
    ("dcf", "Two-Stage FCF DCF", "valuation", "Practitioner", "Cash-Flow & Buffett",
     "5y Revenue-CAGR FCF DCF (ADR 0026)", "PV(5y FCF at clamp(g_rev, 0%, 15%) + g_T terminal, discounted at r) / shares", "stock_valuations", 7),
    ("owner_earnings", "Buffett Owner Earnings", "valuation", "Practitioner", "Cash-Flow & Buffett",
     "Buffett (1986 Berkshire Shareholder Letter)", "(mean_5y(OCF - Capex) * (1 + g_T) / (r - g_T) - net_debt) / shares [no double debt count]", "stock_valuations", 8),
    ("residual_income", "Residual Income (Justified P/B)", "valuation", "Research-Backed", "Clean-Surplus & Intangibles",
     "Ohlson (1995, CAR); Frankel & Lee (1998, JAE); Penman (2012)", "BVPS * (ROE - g_T) / (r - g_T) [no ROE>r exclusion]", "stock_valuations", 9),
    ("intangible_ri", "Intangible-Adjusted RI (Total q)", "valuation", "Research-Backed", "Clean-Surplus & Intangibles",
     "Peters & Taylor (2017, JFE); Eisfeldt & Papanikolaou (2013, JF); Arnott et al. (2021, FAJ)", "min((ROE_adj - g_T) / (r - g_T), 8.0) * ((Equity + 1.5 * (GP - EBIT)) / shares)", "stock_valuations", 10),
    ("easton_mpeg", "Easton Modified PEG (approx)", "valuation", "Research-Backed", "Abnormal Earnings Growth",
     "Easton (2004, The Accounting Review); Ohlson & Juettner-Nauroth (2005, RAST)", "(EPS_0 * g_eps + r * DPS_0) / r^2 [approximation — forward EPS/DPS not ingested]", "stock_valuations", 11),
    ("damodaran_fcff", "Damodaran FCFF (g/ROC)", "valuation", "Research-Backed", "Corporate Finance",
     "Modigliani & Miller (1958, AER); Damodaran (2012, Investment Valuation)", "(PV(5y NOPAT * (1 - g/ROC) + terminal at WACC) - net_debt) / shares", "stock_valuations", 12),
    ("epv", "Greenwald 5y EPV", "valuation", "Research-Backed", "Corporate Finance",
     "Greenwald, Kahn, Sonkin & van Biema (2001, Value Investing)", "(mean_5y(EBIT) * (1 - 0.25) / WACC - net_debt) / shares [WACC, not r]", "stock_valuations", 13),
    ("ddm", "Gordon Dividend Discount", "valuation", "Research-Backed", "Shareholder Payout",
     "Williams (1938); Gordon & Shapiro (1956, Mgmt Sci); Gordon (1959, REStat)", "DPS_0 * (1 + g_div) / (r - g_div) [r > g_div enforced]", "stock_valuations", 14),
    ("total_payout_ddm", "Total Payout (Div + Buyback) DDM", "valuation", "Research-Backed", "Shareholder Payout",
     "Boudoukh, Michaely, Richardson & Roberts (2007, JF); Fama & French (2001, JFE)", "(min(FCF_0, Dividends_0 + Net_Buybacks_0) / shares) * (1 + g_p) / (r - g_p)", "stock_valuations", 15),
    ("gpa", "Gross Profitability (GP/A)", "scientific_diagnostic", "Research-Backed", "Profitability (EV-10)",
     "Novy-Marx (2013, JFE)", "gross_profit / total_assets", "stock_scientific_metrics", 16),
    ("operating_accruals", "Operating Accruals", "scientific_diagnostic", "Research-Backed", "Earnings Quality (EV-12)",
     "Sloan (1996, The Accounting Review)", "(net_income - ocf) / total_assets", "stock_scientific_metrics", 17),
    ("asset_growth_cma", "Asset Growth / Investment (CMA)", "scientific_diagnostic", "Research-Backed", "Conservative Investment (EV-11)",
     "Cooper, Gulen & Schill (2008, JF); Fama & French (2015, JFE)", "total_assets_t / total_assets_t1 - 1", "stock_scientific_metrics", 18),
    ("net_share_issuance", "Net Share Issuance", "scientific_diagnostic", "Research-Backed", "Financing Factor (EV-13)",
     "Pontiff & Woodgate (2008, JF)", "shares_outstanding_t / shares_outstanding_t1 - 1", "stock_scientific_metrics", 19),
    ("piotroski_f_score", "Piotroski 9-Signal F-Score", "scientific_diagnostic", "Research-Backed", "Accounting Composite (EV-14)",
     "Piotroski (2000, Journal of Accounting Research)", "9 binary signals across Profitability (4), Leverage/Liquidity (3), Efficiency (2)", "stock_scientific_metrics", 20),
    ("altman_z2", "Altman Z''-Score", "scientific_diagnostic", "Research-Backed", "Solvency & Distress",
     "Altman (1968, JF; 2000 Z'' non-manufacturing)", "6.56*(WC/TA) + 3.26*(RE/TA) + 6.72*(EBIT/TA) + 1.05*(Eq/Debt)", "stock_scientific_metrics", 21),
    ("ret_12_1", "12-1 Month Momentum (ex-1m reversal)", "scientific_diagnostic", "Research-Backed", "Momentum (EV-3)",
     "Jegadeesh & Titman (1993, JF); Jegadeesh (1990, JF)", "adj_close[t-21] / adj_close[t-252] - 1", "stock_metrics_daily", 22),
    ("near_high", "52-Week High Proximity", "scientific_diagnostic", "Research-Backed", "Anchoring Momentum (EV-4)",
     "George & Hwang (2004, JF)", "close[t] / max(close[t-252:t])", "stock_metrics_daily", 23),
    ("value_score", "Value Factor Pillar", "factor_pillar", "Research-Backed", "Cross-Sectional Value",
     "Fama & French (1992, JF); Basu (1977, JF); Loughran & Wellman (2011, JFQA)", "mean(pct_rank(-PE), pct_rank(-PB), pct_rank(-EV/EBITDA), pct_rank(FCF_Yield))", "stock_scores", 24),
    ("quality_score", "Quality Factor Pillar", "factor_pillar", "Research-Backed", "Profitability & Safety (RMW / QMJ)",
     "Fama & French (2015, JFE); Asness, Frazzini & Pedersen (2019, RAST)", "mean(pct_rank(ROE), pct_rank(Operating_Margin), pct_rank(-Debt/Equity))", "stock_scores", 25),
    ("growth_score", "Growth Factor Pillar", "factor_pillar", "Practitioner", "Historical Revenue & EPS Growth",
     "Ball & Brown (1968, JAR); Chan, Karceski & Lakonishok (2003, JF)", "0.45*pct_rank(Rev_CAGR_3y) + 0.35*pct_rank(EPS_YoY) + 0.20*pct_rank(EPS_Accel)", "stock_scores", 26),
    ("momentum_score", "Momentum Factor Pillar", "factor_pillar", "Research-Backed", "Cross-Sectional & Trend Momentum (UMD)",
     "Jegadeesh & Titman (1993, JF); George & Hwang (2004, JF)", "mean(pct_rank(ret_6m), pct_rank(ret_12m), pct_rank(pos_52w), pct_rank(sma200_ratio))", "stock_scores", 27),
    ("risk_score", "Low-Risk / Stability Factor Pillar", "factor_pillar", "Research-Backed", "Low-Volatility & Drawdown (BAB)",
     "Ang, Hodrick, Xing & Zhang (2006, JF); Frazzini & Pedersen (2014, JFE)", "mean(pct_rank(-vol_180d), pct_rank(-max_dd_252d))", "stock_scores", 28),
    ("practitioner_composite", "Practitioner Composite Score (25/25/20/20/10)", "composite", "Practitioner", "Multi-Factor Composite",
     "House v1 Balanced Multi-Factor Composite", "(0.25*Value + 0.25*Quality + 0.20*Growth + 0.20*Momentum + 0.10*Risk) * 100", "stock_scientific_metrics", 29),
    ("academic_composite", "Academic 1/N Equal-Weighted Composite (20/20/20/20/20)", "composite", "Research-Backed", "Multi-Factor Composite (1/N)",
     "DeMiguel, Garlappi & Uppal (2009, Review of Financial Studies)", "(0.20*Value + 0.20*Quality + 0.20*Growth + 0.20*Momentum + 0.20*Risk) * 100", "stock_scientific_metrics", 30),
    ("practitioner_archetype", "Practitioner Stock Archetype Profile", "classification", "Practitioner", "Factor Archetype Taxonomy",
     "Lynch / GARP / Compounder / Value Trap Practitioner Taxonomy (ADR 0033)", "11-bucket decision tree over (Value, Quality, Growth, Momentum, Risk)", "stock_scientific_metrics", 31),
    ("academic_archetype", "Academic Factor-Interaction Profile", "classification", "Research-Backed", "Factor-Interaction Taxonomy",
     "Asness QMJ (2019) / Piotroski (2000) / Mohanram G-Score (2005) / Campbell Distress (2008)", "10-bucket peer-reviewed factor-interaction taxonomy", "stock_scientific_metrics", 32),
    ("multibagger_practitioner", "Practitioner Multibagger Screen (Lynch / PEG-Growth)", "multibagger_screen", "Practitioner", "Multibagger Discovery",
     "Lynch (1989) GARP + Terminal-Collapse-Guarded 3y CAGR (ADR 0033)", "size<=p70, CAGR>=15% (no >15% terminal drop), ROE/OM>=15%, D/E<=1, PEG<=2 or PE<=25, >200d SMA", "stock_scientific_metrics", 33),
    ("multibagger_academic", "Academic SQM Multibagger Screen (Size x Quality x 12-1 Mom)", "multibagger_screen", "Research-Backed", "Multibagger Discovery (SQM)",
     "Asness et al. (2018, JFE); Novy-Marx (2013); Sloan (1996); Jegadeesh & Titman (1993)", "size<=p70, ROE>=15%/OM>=12%, FCF>0 (Sloan accruals), D/E<=1, ret_12_1>0 & pos_52w>=0.50, 1/N 25/25/25/25 rank", "stock_scientific_metrics", 34),
)


def _stock_archetype(factors):
    v, qu, g, mo, r = [(x if x is not None else 0.5) for x in factors]
    if qu >= 0.70 and g >= 0.65 and r >= 0.55:
        return "Quality Compounder"
    if g >= 0.70 and v >= 0.55 and qu >= 0.55:
        return "GARP"
    if v >= 0.75 and qu >= 0.50:
        return "Deep Value"
    if mo >= 0.75 and g >= 0.55:
        return "Momentum Leader"
    if g >= 0.75 and v < 0.35:
        return "High-Growth Speculative"
    if r >= 0.70 and qu >= 0.65:
        return "Defensive Quality"
    if v >= 0.70 and mo >= 0.60 and qu < 0.45:
        return "Turnaround / Cyclical"
    if v >= 0.65 and qu < 0.35 and mo < 0.40:
        return "Value Trap"
    if qu < 0.35 and r < 0.35:
        return "High-Risk / Stressed"
    if (v + qu + g + mo + r) / 5.0 < 0.38 and max(v, qu, g, mo, r) < 0.65:
        return "Lagging / Weak"
    return "Balanced"


def _academic_archetype(factors):
    v, qu, g, mo, r = [(x if x is not None else 0.5) for x in factors]
    if qu >= 0.70 and r >= 0.60 and mo >= 0.50:
        return "QMJ + BAB Compounder (Asness 2019 / Frazzini 2014)"
    if v >= 0.70 and qu >= 0.60:
        return "Piotroski-Filtered Value (Piotroski 2000 / Novy-Marx 2013)"
    if v >= 0.65 and mo >= 0.65:
        return "Value × Momentum Crossover (Asness et al. 2013)"
    if g >= 0.70 and qu >= 0.60:
        return "Mohanram G-Score Growth (Mohanram 2005)"
    if mo >= 0.75 and r >= 0.45:
        return "Jegadeesh-Titman Momentum (Jegadeesh & Titman 1993)"
    if r >= 0.75 and qu >= 0.55 and v >= 0.45:
        return "Conservative Low-Vol (van Vliet 2018 / Ang 2006)"
    if g >= 0.65 and v < 0.35 and qu < 0.50:
        return "Unprofitable Glamour Risk (Lakonishok 1994)"
    if (v >= 0.65 and qu < 0.35 and mo < 0.40) or (qu < 0.35 and r < 0.35):
        return "Distress / Value-Trap Puzzle (Campbell et al. 2008)"
    if (v + qu + g + mo + r) / 5.0 < 0.38 and max(v, qu, g, mo, r) < 0.65:
        return "Bottom-Quintile Factor Lag"
    return "1/N Factor-Neutral (DeMiguel 2009)"


def _cur_prev(hist, d, key):
    series = hist.get(key, [])
    if len(series) >= 2:
        return series[-1][1], series[-2][1]
    if len(series) == 1:
        return series[-1][1], None
    return d.get(key), None


def scientific_row(symbol, today, d, hist, size_pct=0.5):
    """Compute daily per-symbol scientific accounting diagnostics & dual archetypes for `stock_scientific_metrics`."""
    ta, ta_p = _cur_prev(hist, d, "total_assets")
    gp, gp_p = _cur_prev(hist, d, "gross_profit")
    ni, ni_p = _cur_prev(hist, d, "net_income")
    ocf, _ = _cur_prev(hist, d, "ocf")
    fcf, _ = _cur_prev(hist, d, "fcf")
    rev, rev_p = _cur_prev(hist, d, "total_revenue")
    debt, debt_p = _cur_prev(hist, d, "total_debt")
    eq = d.get("shareholder_equity")
    ca, ca_p = _cur_prev(hist, d, "current_assets")
    cl, cl_p = _cur_prev(hist, d, "current_liabilities")
    sh, sh_p = _cur_prev(hist, d, "shares_outstanding")
    ebit, _ = _cur_prev(hist, d, "operating_income")
    cash_flow = ocf if ocf is not None else fcf

    gpa = (gp / ta) if (gp is not None and ta and ta > 0) else None
    accruals = ((ni - cash_flow) / ta) if (ni is not None and cash_flow is not None and ta and ta > 0) else None
    asset_g = (ta / ta_p - 1.0) if (ta is not None and ta_p and ta_p > 0) else None
    sh_iss = (sh / sh_p - 1.0) if (sh is not None and sh_p and sh_p > 0) else None

    f_pts, f_tested = 0, 0
    if ni is not None and ta and ta > 0:
        f_tested += 1
        f_pts += int((ni / ta) > 0)
    if cash_flow is not None:
        f_tested += 1
        f_pts += int(cash_flow > 0)
    if ni is not None and ni_p is not None and ta and ta > 0 and ta_p and ta_p > 0:
        f_tested += 1
        f_pts += int((ni / ta) > (ni_p / ta_p))
    if cash_flow is not None and ni is not None:
        f_tested += 1
        f_pts += int(cash_flow > ni)
    if debt is not None and debt_p is not None and ta and ta > 0 and ta_p and ta_p > 0:
        f_tested += 1
        f_pts += int((debt / ta) <= (debt_p / ta_p))
    if ca is not None and cl and cl > 0 and ca_p is not None and cl_p and cl_p > 0:
        f_tested += 1
        f_pts += int((ca / cl) > (ca_p / cl_p))
    if sh is not None and sh_p and sh_p > 0:
        f_tested += 1
        f_pts += int(sh <= sh_p * 1.005)
    if gp is not None and rev and rev > 0 and gp_p is not None and rev_p and rev_p > 0:
        f_tested += 1
        f_pts += int((gp / rev) > (gp_p / rev_p))
    if rev is not None and ta and ta > 0 and rev_p is not None and ta_p and ta_p > 0:
        f_tested += 1
        f_pts += int((rev / ta) > (rev_p / ta_p))
    f_score = f_pts if f_tested >= 4 else None
    f_test_out = f_tested if f_tested >= 4 else None

    z2, z_zone = None, None
    if ta and ta > 0 and ca is not None and cl is not None and eq is not None and ebit is not None:
        x1 = (ca - cl) / ta
        x2 = eq / ta
        x3 = ebit / ta
        x4 = (eq / debt) if (debt and debt > 0) else 3.0
        z2 = 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * min(x4, 10.0)
        z_zone = "safe" if z2 > 2.60 else ("distress" if z2 < 1.10 else "grey")

    prac_arch = acad_arch = None
    prac_comp = acad_comp = None
    sc = d.get("scores")
    if sc and len(sc) >= 6:
        prac_comp = sc[0]
        factors = sc[1:6]
        prac_arch = _stock_archetype(factors)
        acad_arch = _academic_archetype(factors)
        vals = [(x if x is not None else 0.5) for x in factors]
        acad_comp = (sum(vals) / len(vals)) * 100.0

    # Multibagger Practitioner & Academic (SQM) gate checks
    mb_prac, mb_acad = None, None
    sec = d.get("sector") or ""
    fin = sec in ("Financial Services", "Financials")
    de = (debt / eq) if (debt is not None and eq and eq > 0) else None
    roe = d.get("roe")
    om = d.get("operating_margin")
    pe = d.get("pe")
    mcap = d.get("market_cap")
    sma200 = d.get("sma200_ratio")
    r12 = d.get("ret_12m")
    r1 = d.get("ret_1m")
    r12_1 = d.get("ret_12_1")
    if r12_1 is None and r12 is not None and r1 is not None and r1 > -0.95:
        r12_1 = (1.0 + r12) / (1.0 + r1) - 1.0
    elif r12_1 is None:
        r12_1 = r12
    pos52 = d.get("pos_52w")
    rev_g = cagr(hist.get("total_revenue", []), min_periods=2)
    eps_g = cagr(hist.get("eps", []), min_periods=2)
    ni_g = cagr(hist.get("net_income", []), min_periods=2)
    earn_g = eps_g if eps_g is not None else ni_g
    growth = max(v for v in (rev_g, earn_g) if v is not None) if (rev_g is not None or earn_g is not None) else None
    peg = (pe / (earn_g * 100.0)) if (pe and pe > 0 and earn_g and earn_g > 0) else None

    if (size_pct <= 0.70 and growth is not None and growth >= 0.15
            and ((roe is not None and roe >= 0.15) or (om is not None and om >= 0.15))
            and (fin or (de is not None and 0 <= de <= 1.0))
            and ((peg is not None and 0 < peg <= 2.0) or (pe is not None and 0 < pe <= 25.0))
            and (sma200 is None or sma200 >= 1.0) and (r12 is None or r12 > 0)):
        mb_prac = round(min(100.0, growth * 200.0 + (roe or 0.15) * 100.0), 1)

    fcf_y = (cash_flow / mcap) if (cash_flow is not None and mcap and mcap > 0) else None
    if (size_pct <= 0.70
            and ((roe is not None and roe >= 0.15) or (om is not None and om >= 0.12))
            and (cash_flow is not None and cash_flow > 0)
            and (fin or (de is not None and 0 <= de <= 1.0))
            and (r12_1 is not None and r12_1 > 0)
            and (pos52 is None or pos52 >= 0.50)
            and (sma200 is None or sma200 >= 1.0)
            and ((fcf_y is not None and fcf_y >= 0.015) or (pe is not None and 0 < pe <= 40.0))):
        mb_acad = round(min(100.0, ((roe or 0.15) * 100.0 + (r12_1 or 0.10) * 100.0 + (1.0 - size_pct) * 50.0)), 1)

    mb_lens = ("both" if (mb_prac is not None and mb_acad is not None)
               else "practitioner" if mb_prac is not None
               else "academic" if mb_acad is not None else None)

    return (symbol, today, d["universe"], d.get("sector"),
            gpa, accruals, asset_g, sh_iss, f_score, f_test_out, z2, z_zone,
            prac_arch, acad_arch, prac_comp, acad_comp, mb_prac, mb_acad, mb_lens)


def upsert_catalog(cur):
    """Upsert `VALUATION_CATALOG` into `valuation_methods` (DML only)."""
    cur.executemany("""
        INSERT INTO valuation_methods (
          method_key, method_name, category, lens, sub_school,
          source_ref, formula, target_table, display_order
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (method_key) DO UPDATE SET
          method_name   = EXCLUDED.method_name,
          category      = EXCLUDED.category,
          lens          = EXCLUDED.lens,
          sub_school    = EXCLUDED.sub_school,
          source_ref    = EXCLUDED.source_ref,
          formula       = EXCLUDED.formula,
          target_table  = EXCLUDED.target_table,
          display_order = EXCLUDED.display_order
    """, VALUATION_CATALOG)


def main() -> int:
    from mdjob import connect, job_run  # deferred: valuation.py must import
                                        # cleanly in the telegram image, which
                                        # does not ship mdjob.py
    with job_run("stock-valuation") as run:
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0,
                                                   microsecond=0)
        conn = connect()
        try:
            with conn.cursor() as cur:
                rates = discount_rates(cur)
                styles, weights = style_weights(cur)
                data = load_inputs(cur)
                hist = load_history(cur)
            medians = sector_medians(data)
            # Compute within-universe market_cap percentile for multibagger size gate
            uni_caps = {}
            for s, d_ in data.items():
                if d_.get("market_cap") and d_["market_cap"] > 0:
                    uni_caps.setdefault(d_["universe"], []).append((d_["market_cap"], s))
            size_pcts = {}
            for _u, pairs_ in uni_caps.items():
                pairs_.sort()
                n_ = max(len(pairs_) - 1, 1)
                for idx_, (_c, sym_) in enumerate(pairs_):
                    size_pcts[sym_] = idx_ / n_

            rows, sci_rows, method_rows_all, skipped, upsides = [], [], [], 0, {}
            prac_ups, acad_ups, gpa_map, f_map = {}, {}, {}, {}
            for symbol, d in sorted(data.items()):
                sym_hist = hist.get(symbol, {})
                out = value_one(d, sym_hist, medians, styles,
                                weights, rates)
                if out is None:
                    skipped += 1
                    continue
                close_px = d["close"]
                upsides[symbol] = out["upside_pct"]
                if out["practitioner_fair_value"] and close_px:
                    prac_ups[symbol] = (out["practitioner_fair_value"] / close_px - 1.0) * 100.0
                if out["academic_fair_value"] and close_px:
                    acad_ups[symbol] = (out["academic_fair_value"] / close_px - 1.0) * 100.0

                # Per-method audit rows
                method_rows_all.extend(method_rows(symbol, today, out))

                rows.append((symbol, today, d["universe"], d["close"],
                             *[out[c] for c in METHOD_COLS],
                             out["fair_value"], out["upside_pct"], out["core_method_count"],
                             out["discount_rate"], out["growth_used"],
                             out["valuation_iqr"], out["valuation_mad"],
                             out["valuation_min"], out["valuation_max"],
                             out["valuation_dispersion_pct"],
                             *[out[c] for c in EXTENDED_COLS],
                             out["practitioner_fair_value"], out["practitioner_methods"],
                             out["academic_fair_value"], out["academic_methods"],
                             out["all_fair_value"], out["all_methods"]))
                srow = scientific_row(symbol, today, d, sym_hist, size_pcts.get(symbol, 0.5))
                sci_rows.append(srow)
                if srow[4] is not None:
                    gpa_map[symbol] = srow[4]
                if srow[8] is not None:
                    f_map[symbol] = float(srow[8])
            sectors = sector_rows(data, medians, upsides, today)
            sec_groups = {}
            for s, d_ in data.items():
                sec_groups.setdefault((d_["universe"], d_["sector"]), []).append(s)
            sec_updates = []
            for (uni, sec), syms in sorted(sec_groups.items()):
                pu = [prac_ups[s] for s in syms if s in prac_ups]
                au = [acad_ups[s] for s in syms if s in acad_ups]
                gp_l = [gpa_map[s] for s in syms if s in gpa_map]
                fs_l = [f_map[s] for s in syms if s in f_map]
                sec_updates.append((
                    statistics.median(pu) if len(pu) >= MEDIAN_MIN_N else None,
                    statistics.median(au) if len(au) >= MEDIAN_MIN_N else None,
                    statistics.median(gp_l) if len(gp_l) >= MEDIAN_MIN_N else None,
                    statistics.median(fs_l) if len(fs_l) >= MEDIAN_MIN_N else None,
                    uni, sec, today,
                ))
            with conn.transaction():
                with conn.cursor() as cur:
                    upsert_catalog(cur)
                    cur.execute("DELETE FROM stock_valuations WHERE ts = %s", (today,))
                    cur.executemany(
                        "INSERT INTO stock_valuations (symbol, ts, universe, close, "
                        "graham, peer_multiple, fcf_yield, dcf, ddm, epv, "
                        "residual_income, peg_lynch, damodaran_fcff, graham_growth, "
                        "fair_value, upside_pct, methods, "
                        "discount_rate, growth_used, "
                        "valuation_iqr, valuation_mad, valuation_min, valuation_max, "
                        "valuation_dispersion_pct, "
                        "ev_ebitda_peer, owner_earnings, easton_mpeg, intangible_ri, "
                        "total_payout_ddm, lbo, practitioner_fair_value, practitioner_methods, "
                        "academic_fair_value, academic_methods, all_fair_value, all_methods) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        rows)
                    cur.execute("DELETE FROM stock_valuation_methods WHERE ts = %s", (today,))
                    cur.executemany(
                        "INSERT INTO stock_valuation_methods (symbol, ts, method_key, "
                        "method_value, valid, null_reason, growth_assumption, discount_rate_used) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                        method_rows_all)
                    cur.execute("DELETE FROM stock_scientific_metrics WHERE ts = %s", (today,))
                    cur.executemany(
                        "INSERT INTO stock_scientific_metrics (symbol, ts, universe, sector, "
                        "gpa, operating_accruals, asset_growth_cma, net_share_issuance, "
                        "piotroski_f_score, piotroski_f_tested, altman_z2, altman_zone, "
                        "practitioner_archetype, academic_archetype, "
                        "practitioner_composite, academic_composite, "
                        "mb_practitioner_score, mb_academic_score, mb_lens) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        sci_rows)
                    cur.execute("DELETE FROM sector_metrics WHERE ts = %s", (today,))
                    cur.executemany(
                        "INSERT INTO sector_metrics (universe, sector, ts, members, "
                        "median_pe, median_pb, median_ev_ebitda, median_roe, "
                        "median_op_margin, avg_ret_6m, avg_ret_12m, median_upside_pct) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", sectors)
                    cur.executemany(
                        "UPDATE sector_metrics SET median_practitioner_upside_pct = %s, "
                        "median_academic_upside_pct = %s, median_gpa = %s, "
                        "median_f_score = %s WHERE universe = %s AND sector = %s AND ts = %s",
                        sec_updates)
            run.rows = len(rows)
            fair_idx = 4 + len(METHOD_COLS)
            valued = sum(1 for r in rows if r[fair_idx] is not None)
            method_rows_written = len(method_rows_all)
        finally:
            conn.close()
        print(f"VALUATION-OK {len(rows)} symbols ({valued} with a fair value, "
              f"{skipped} without a recent close) + {method_rows_written} method audit rows "
              f"+ {len(sci_rows)} scientific rows + {len(sectors)} sector rows",
              flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
