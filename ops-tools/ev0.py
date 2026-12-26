#!/usr/bin/env python3
"""EV-0 — signal test harness (evidence-based-signals-roadmap.md §5, written before testing).

Monthly rebalance. For each month-end and universe: cross-sectional Spearman IC between a
signal and the NEXT month's total return (from adj_close), quintile spread (Q5−Q1), turnover,
spread net of costs, Fama-MacBeth slope with the screener's other price inputs as controls.
Verdict per §5: (1) Newey-West IC t > 3; (2) same sign in both halves and both universes;
(3) net quintile spread > 0 at 0.2 % (US) / 0.4 % (India) per trade; (4) FM t > 2 with controls
— PARTIAL: price controls only (value/quality/growth history is not point-in-time for India yet).

Known bias, printed in every report: the universe is TODAY's constituents (survivorship) until
EV-1 historical membership exists; `universe_membership_snapshots` started 2026-10-18.

Usage (workstation; DB via a psql command in $PSQL_CMD, like audit-price-adjustments.py):
  PSQL_CMD='kubectl -n market-data exec -i timescaledb-0 -- env PGPASSWORD=… psql -U postgres -d postgres' \\
    uv run --with pandas --with pyarrow python ops-tools/ev0.py export   # -> out/ev0/prices.parquet
  uv run --with pandas --with pyarrow python ops-tools/ev0.py run       # -> out/ev0/report-<date>.md + .csv

EV-19 (PEAD / SUE) and EV-20 (point-in-time value & quality sleeves), roadmap §8 — research only:
  PSQL_CMD=… uv run --with pandas --with pyarrow python ops-tools/ev0.py export-pit
      # -> out/ev0/financials_pit.parquet (all durations, first-filed resolved locally) + splits.parquet
  uv run --with pandas --with pyarrow python ops-tools/ev0.py run-pit   # -> out/ev0/report-ev19-20-<date>.md + .csv
"""
import argparse
import datetime as dt
import io
import os
import subprocess
import sys

import numpy as np
import pandas as pd

OUT = "out/ev0"
COST = {"SP500": 0.002, "NIFTY500": 0.004}          # per trade, §5 criterion 3
EXISTING = ["ret_6m", "ret_12m", "pos_52w", "sma200_ratio", "low_vol"]  # composite price inputs
NEW = ["ret_12_1", "near_high", "low_beta", "rev_1m"]                  # EV-3, EV-4, EV-5, reversal
EV6_8 = ["risk_scaled_mom", "residual_mom"]                            # EV-6 (Barroso), EV-8 (Blitz)
G21 = ["amihud", "max_daily_ret", "idio_vol"]                          # G-21 price/volume signals
G21_EXTRA = ["industry_momentum", "distress_score"]  # needs sector/financials data (computed in run())
MIN_NAMES = 50


# ---------------------------------------------------------------- export
def export(start):
    cmd = os.environ.get("PSQL_CMD")
    if not cmd:
        sys.exit("set PSQL_CMD (see module docstring)")
    # start is interpolated into SQL run as postgres — accept only a real ISO date
    start = str(dt.date.fromisoformat(str(start)))
    sql = ("COPY (SELECT p.symbol, p.ts::date AS d, p.close, p.adj_close, p.volume, u.universe, u.sector "
           "FROM stock_prices p JOIN universe_constituents u USING (symbol) "
           f"WHERE p.ts >= '{start}' ORDER BY 1, 2) TO STDOUT WITH CSV HEADER")
    raw = subprocess.run(cmd + " -v ON_ERROR_STOP=1 -c " + _q(sql), shell=True, check=True,
                         capture_output=True).stdout
    df = pd.read_csv(io.BytesIO(raw), parse_dates=["d"])
    os.makedirs(OUT, exist_ok=True)
    df.to_parquet(f"{OUT}/prices.parquet", index=False)
    print(f"exported {len(df)} rows, {df.symbol.nunique()} symbols, {df.d.min().date()}..{df.d.max().date()}")
    # EV-1 point-in-time membership (ADR 0025): fixes the survivorship bias
    # for the SP500 leg (2026-10-27 re-run; India still pending).
    msql = ("COPY (SELECT universe, symbol, added, removed FROM index_membership "
            "ORDER BY 1, 2, 3) TO STDOUT WITH CSV HEADER")
    raw = subprocess.run(cmd + " -v ON_ERROR_STOP=1 -c " + _q(msql), shell=True, check=True,
                         capture_output=True).stdout
    mem = pd.read_csv(io.BytesIO(raw), parse_dates=["added", "removed"])
    mem.to_parquet(f"{OUT}/membership.parquet", index=False)
    print(f"membership: {len(mem)} intervals, universes {sorted(mem.universe.unique())}")

    # Financial facts for distress score and fundamentals-based signals (G-21)
    fsql = ("COPY (SELECT symbol, source, metric, period_end::date AS period_end, "
            "filed::date AS filed, value FROM financial_facts "
            "WHERE source = 'edgar' ORDER BY symbol, filed, period_end) TO STDOUT WITH CSV HEADER")
    raw = subprocess.run(cmd + " -v ON_ERROR_STOP=1 -c " + _q(fsql), shell=True, check=True,
                         capture_output=True).stdout
    if raw.strip():
        fin = pd.read_csv(io.BytesIO(raw), parse_dates=["period_end", "filed"])
        fin.to_parquet(f"{OUT}/financials.parquet", index=False)
        print(f"financials: {len(fin)} rows, {fin.symbol.nunique()} symbols")
    else:
        print("financials: 0 rows (no EDGAR facts yet)")
    export_factors(cmd)


def export_factors(cmd):
    """G-20: export published factor_returns (US FF5+MOM, IN IIM-A 4F) -> out/ev0/factors.parquet."""
    fsql = ("COPY (SELECT market, factor, ts::date AS d, value FROM factor_returns "
            "ORDER BY 1, 2, 3) TO STDOUT WITH CSV HEADER")
    raw = subprocess.run(cmd + " -v ON_ERROR_STOP=1 -c " + _q(fsql), shell=True, check=True,
                         capture_output=True).stdout
    if raw.strip():
        fac = pd.read_csv(io.BytesIO(raw), parse_dates=["d"])
        os.makedirs(OUT, exist_ok=True)
        fac.to_parquet(f"{OUT}/factors.parquet", index=False)
        print(f"factors: {len(fac)} rows, markets {sorted(fac.market.unique())}")
    else:
        print("factors: 0 rows")


def _q(s):
    return "'" + s.replace("'", "'\"'\"'") + "'"


# ---------------------------------------------------------------- signals
def signals(px, vol, close):
    """Daily panels (date x symbol) -> {name: panel}. px = the series signals are built on."""
    r = px.pct_change(fill_method=None)
    mkt = r.mean(axis=1)
    hi, lo = px.rolling(252, min_periods=200).max(), px.rolling(252, min_periods=200).min()
    cov = r.rolling(252, min_periods=200).cov(mkt)
    beta = cov.div(mkt.rolling(252, min_periods=200).var(), axis=0)
    # --- G-21 extra signals (price/volume only, testable via EV-0) ---
    dollar_vol = close * vol
    amihud = (r.abs() / dollar_vol).rolling(252, min_periods=200).mean()
    max_daily_ret = r.rolling(252, min_periods=200).max()
    # idiosyncratic vol: residual std from market model r_i = a + b*r_m + e
    resid = r - beta.mul(mkt, axis=0)
    idio_vol = resid.rolling(252, min_periods=200).std()
    vol_252 = r.rolling(252, min_periods=200).std()
    ret_12_1 = px.shift(21) / px.shift(252) - 1
    # EV-6: risk-scaled 12-1 momentum (Barroso & Santa-Clara 2015)
    risk_scaled_mom = ret_12_1 / (vol_252.where(vol_252 > 1e-6) * np.sqrt(252))
    # EV-8: residual momentum (Blitz, Huij & Martens 2011) — 12-1m Sharpe of market-model residuals
    res_skip = resid.shift(21)
    res_std = res_skip.rolling(231, min_periods=180).std()
    residual_mom = res_skip.rolling(231, min_periods=180).mean() / res_std.where(res_std > 1e-6)
    out = {
        "ret_6m": px / px.shift(126) - 1,
        "ret_12m": px / px.shift(252) - 1,
        "ret_12_1": ret_12_1,
        "near_high": px / hi,
        "pos_52w": (px - lo) / (hi - lo),
        "sma200_ratio": px / px.rolling(200, min_periods=180).mean(),
        "low_vol": -vol_252,
        "low_beta": -beta,
        "rev_1m": -(px / px.shift(21) - 1),
        "risk_scaled_mom": risk_scaled_mom,
        "residual_mom": residual_mom,
        # G-21: higher score = better (illiquidity negated, idio vol negated)
        "amihud": -amihud,
        "max_daily_ret": max_daily_ret,
        "idio_vol": -idio_vol,
        "_liq": (close * vol).rolling(63, min_periods=40).median(),
    }
    # Equal-weighted cross-sectional percentile composite of the 5 existing price signals
    comp = sum(out[k].rank(axis=1, pct=True) for k in EXISTING) / len(EXISTING)
    out["composite_price"] = comp
    return out


def month_ends(index):
    s = pd.Series(index, index=index)
    return pd.DatetimeIndex(s.groupby(index.to_period("M")).max().values)


# ---------------------------------------------------------------- statistics
def nw_t(x, lag=6):
    """Newey-West t-statistic of the mean (Bartlett kernel)."""
    x = np.asarray(pd.Series(x).dropna(), float)
    n = len(x)
    if n < 12:
        return np.nan
    m, d = x.mean(), x - x.mean()
    s = d @ d / n
    for k in range(1, min(lag, n - 1) + 1):
        s += 2 * (1 - k / (lag + 1)) * (d[k:] @ d[:-k]) / n
    return m / np.sqrt(s / n) if s > 0 else np.nan


FACTOR_COLS = {
    "US": ["MKT_RF", "SMB", "HML", "RMW", "CMA", "MOM"],
    "IN": ["MKT_RF", "SMB", "HML", "MOM"],
}


def market_of(universe):
    return "IN" if universe.upper().startswith("NIFTY") else "US"


def factor_alpha(spread, factors, market, lag=6):
    """G-20 extension to §5 criterion 4: regress monthly Q5-Q1 spread on published
    factor returns (US FF5+MOM, IN IIM-A 4F) and return (alpha_ann, alpha_t_nw, r2).

    `spread`: Series indexed by signal month-end `t` (whose return is realized in month `t+1`).
    Aligns each forward return with the NEXT month's factor return (period t + 1 month).
    Pure, returns (nan, nan, nan) when fewer than 24 overlapping months exist.
    """
    if spread is None or spread.empty or factors is None or factors.empty:
        return np.nan, np.nan, np.nan
    fsub = factors[factors.market == market]
    if fsub.empty:
        return np.nan, np.nan, np.nan
    fw = fsub.pivot(index="d", columns="factor", values="value")
    cols = [c for c in FACTOR_COLS.get(market, []) if c in fw.columns]
    if not cols:
        return np.nan, np.nan, np.nan
    fw = fw[cols].copy()
    fw.index = pd.DatetimeIndex(fw.index).to_period("M")
    # Forward return from month-end t -> month-end t+1 lives in calendar month (t + 1M).
    y = pd.Series(spread.values, index=pd.DatetimeIndex(spread.index).to_period("M") + 1,
                  name="y").dropna()
    df = pd.concat([y, fw], axis=1, join="inner").dropna()
    n = len(df)
    if n < max(24, len(cols) + 6):
        return np.nan, np.nan, np.nan
    yv = df["y"].values.astype(float)
    X = np.column_stack([np.ones(n), df[cols].values.astype(float)])
    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
    e = yv - X @ beta
    # OLS Newey-West HAC covariance: (X'X)^-1 * (n * S_NW) * (X'X)^-1
    XtX_inv = np.linalg.pinv(X.T @ X)
    scores = X * e[:, None]
    S = scores.T @ scores
    for k in range(1, min(lag, n - 1) + 1):
        w = 1.0 - k / (lag + 1.0)
        g = scores[k:].T @ scores[:-k]
        S += w * (g + g.T)
    cov = XtX_inv @ S @ XtX_inv
    se_alpha = np.sqrt(cov[0, 0]) if cov[0, 0] > 0 else np.nan
    alpha_t = beta[0] / se_alpha if se_alpha and np.isfinite(se_alpha) else np.nan
    ss_tot = np.sum((yv - yv.mean()) ** 2)
    r2 = 1.0 - float(e @ e) / ss_tot if ss_tot > 0 else np.nan
    return float(beta[0] * 12.0), float(alpha_t), float(r2)


def rank(s):
    return s.rank(pct=True)


def evaluate(sig_me, fwd_me, liq_me, controls_me, cost, member_me=None):
    """Per-month IC / quintile spread / turnover / FM slope for one signal in one universe.
    member_me: optional (month-end x symbol) bool panel — point-in-time membership."""
    rows, prev_long, prev_short = [], None, None
    for t in sig_me.index:
        s, f, liq = sig_me.loc[t], fwd_me.loc[t], liq_me.loc[t]
        ok = s.notna() & f.notna() & liq.notna() & (liq >= liq.quantile(0.2))
        if member_me is not None:
            ok &= member_me.loc[t].reindex(ok.index, fill_value=False)
        if ok.sum() < MIN_NAMES:
            continue
        s, f = s[ok], f[ok]
        ic = rank(s).corr(rank(f))
        q = pd.qcut(s.rank(method="first"), 5, labels=False)
        long_, short = set(s.index[q == 4]), set(s.index[q == 0])
        spread = f[q == 4].mean() - f[q == 0].mean()
        to_l = 1.0 if prev_long is None else 1 - len(long_ & prev_long) / max(len(long_), 1)
        to_s = 1.0 if prev_short is None else 1 - len(short & prev_short) / max(len(short), 1)
        prev_long, prev_short = long_, short
        fm = np.nan
        X = pd.DataFrame({"sig": rank(s)})
        for c, panel in controls_me.items():
            X[c] = rank(panel.loc[t][ok])
        X = X.dropna()
        if len(X) >= MIN_NAMES:
            y = rank(f.loc[X.index]).values - 0.5
            A = np.column_stack([np.ones(len(X)), X.values - 0.5])
            coef, *_ = np.linalg.lstsq(A, y, rcond=None)
            fm = coef[1]
        rows.append({"t": t, "n": int(ok.sum()), "ic": ic, "spread": spread,
                     "net": spread - cost * 2 * (to_l + to_s), "turnover": (to_l + to_s) / 2,
                     "fm": fm})
    return pd.DataFrame(rows).set_index("t") if rows else pd.DataFrame()


def summarize(m, factors=None, market=None):
    if m.empty:
        return {}
    half = len(m) // 2
    out = {"months": len(m), "start": m.index.min().date(), "names": int(m.n.median()),
           "ic_mean": m.ic.mean(), "ic_t_nw": nw_t(m.ic), "ic_h1": m.ic.iloc[:half].mean(),
           "ic_h2": m.ic.iloc[half:].mean(), "spread_ann": m.spread.mean() * 12,
           "net_ann": m.net.mean() * 12, "turnover": m.turnover.mean(), "fm_t_nw": nw_t(m.fm)}
    if factors is not None and market is not None:
        a_ann, a_t, r2 = factor_alpha(m.spread, factors, market)
        out["alpha_ann"] = a_ann
        out["alpha_t_nw"] = a_t
        out["factor_r2"] = r2
    return out


def verdict(per_uni):
    """§5 criteria 1-4 across universes. per_uni: {universe: summary}."""
    s = [v for v in per_uni.values() if v]
    if not s:
        return "NO DATA", {}
    signs = {np.sign(v[k]) for v in s for k in ("ic_h1", "ic_h2")}
    c = {"1 t>3": all(abs(v["ic_t_nw"]) > 3 for v in s),
         "2 same sign": len(signs) == 1,
         "3 net>0": all(v["net_ann"] * np.sign(v["ic_mean"]) > 0 for v in s),
         "4 FM t>2 (price controls)": all(abs(v["fm_t_nw"]) > 2 for v in s)}
    return ("PASS" if all(c.values()) else "FAIL"), c


# ---------------------------------------------------------------- run
def membership_mask(me, symbols, universe):
    """(month-end x symbol) bool panel from index_membership intervals, or
    None when the universe has no point-in-time history yet."""
    path = f"{OUT}/membership.parquet"
    if not os.path.exists(path):
        return None
    mem = pd.read_parquet(path)
    mem = mem[mem.universe == universe]
    if mem.empty:
        return None
    mask = pd.DataFrame(False, index=me, columns=symbols)
    for row in mem.itertuples():
        if row.symbol not in mask.columns:
            continue
        end = row.removed if pd.notna(row.removed) else pd.Timestamp.max
        sel = (me >= row.added) & (me < end)
        mask.loc[sel, row.symbol] = True
    return mask


def industry_momentum(px, sector_map):
    """12-month equal-weighted sector return, mapped back to each symbol. Pure.

    The sector's daily return is the mean over the members that HAVE a return that
    day (one member's NaN must not blank the sector), and the 12-month figure
    compounds (1 + r) once — it used to add 1 twice and compound (2 + r)."""
    sym_rets = px.pct_change(fill_method=None)
    members = {}
    for sym in px.columns:
        sec = sector_map.get(sym)
        if sec:
            members.setdefault(sec, []).append(sym)
    sector_panel = pd.DataFrame({sec: sym_rets[syms].mean(axis=1, skipna=True)
                                 for sec, syms in members.items()}, index=sym_rets.index)
    sector_mom = sector_panel.rolling(252, min_periods=200).apply(
        lambda x: np.nanprod(1 + x) - 1, raw=True)
    out = pd.DataFrame({sym: sector_mom[sector_map[sym]] for sym in px.columns
                        if sector_map.get(sym) in sector_mom.columns}, index=px.index)
    return out.reindex(columns=px.columns)


Z_METRICS = ("current_assets", "current_liabilities", "total_assets", "shareholder_equity",
             "operating_income", "total_revenue", "shares_outstanding")


def pit_statements(fin_sym):
    """One symbol's facts -> one row per period_end, usable from `avail` on. Pure.

    Point-in-time: a statement is known only AFTER it is filed, so the key is the
    filing date (the latest first-filing among the period's metrics), never
    period_end — joining on period_end read a 10-K ~2 months before it existed.
    Rows are ordered by `avail`; a late filing for an OLDER period never replaces a
    newer period already known."""
    first = fin_sym.sort_values("filed", kind="stable").drop_duplicates(
        ["metric", "period_end"], keep="first")
    wide = first.pivot(index="period_end", columns="metric", values="value")
    wide["avail"] = first.groupby("period_end")["filed"].max()
    wide = wide.reset_index().sort_values(["avail", "period_end"], kind="stable")
    wide = wide[wide.period_end >= wide.period_end.cummax()]
    return wide.reset_index(drop=True)


def distress_score(px, fin):
    """Altman Z per (date, symbol) from statements already FILED before that date."""
    out = pd.DataFrame(index=px.index, columns=px.columns, dtype=float)
    fin = fin.dropna(subset=["filed"])
    left = pd.DataFrame({"d": pd.to_datetime(px.index).astype("datetime64[ns]")})
    for sym, fin_sym in fin[fin.symbol.isin(px.columns)].groupby("symbol"):
        st = pit_statements(fin_sym)
        if st.empty:
            continue
        for m in Z_METRICS:
            if m not in st.columns:
                st[m] = np.nan
        st["avail"] = pd.to_datetime(st["avail"]).astype("datetime64[ns]")
        merged = pd.merge_asof(left, st, left_on="d", right_on="avail",
                               direction="backward", allow_exact_matches=False)
        ta, se = merged["total_assets"], merged["shareholder_equity"]
        mve = px[sym].values * merged["shares_outstanding"]  # market value of equity
        bvl = ta - se                                        # book value of total liabilities
        wc = merged["current_assets"] - merged["current_liabilities"]
        z = (1.2 * wc / ta + 1.4 * se / ta + 3.3 * merged["operating_income"] / ta
             + 0.6 * mve / bvl + 1.0 * merged["total_revenue"] / ta)
        out[sym] = z.values
    return out


def run(price_cols, start):
    df = pd.read_parquet(f"{OUT}/prices.parquet")
    df = df[df.d >= pd.Timestamp(start) - pd.Timedelta(days=400)]
    fac_path = f"{OUT}/factors.parquet"
    factors = pd.read_parquet(fac_path) if os.path.exists(fac_path) else None
    results, table = {}, []
    for price_col in price_cols:
        for uni, g in df.groupby("universe"):
            wide = {c: g.pivot(index="d", columns="symbol", values=c).sort_index()
                    for c in ("close", "adj_close", "volume")}
            tr = wide["adj_close"].fillna(wide["close"]).ffill(limit=5)
            px = wide[price_col].fillna(wide["close"]).ffill(limit=5) if price_col == "adj_close" \
                else wide["close"].ffill(limit=5)
            sig = signals(px, wide["volume"], wide["close"])
            # --- G-21: industry momentum (12-month sector return, equal-weighted) ---
            sig["industry_momentum"] = industry_momentum(px, dict(zip(g.symbol, g.sector)))

            # --- G-21: distress score (Altman Z-score, point-in-time financials) ---
            fin_path = f"{OUT}/financials.parquet"
            if os.path.exists(fin_path):
                sig["distress_score"] = distress_score(px, pd.read_parquet(fin_path))
            else:
                print(f"{uni}: no financials.parquet — skipping distress_score", flush=True)
            me = month_ends(px.index)
            me = me[me >= pd.Timestamp(start)]
            fwd = (tr.loc[me].shift(-1) / tr.loc[me] - 1)
            liq = sig["_liq"].loc[me]
            member = membership_mask(me, px.columns, uni)
            if member is not None:
                print(f"{uni}: point-in-time membership applied "
                      f"({int(member.values.sum())} symbol-months)", flush=True)
            for name in EXISTING + NEW + EV6_8 + G21 + G21_EXTRA:
                ctrl = {c: sig[c].loc[me] for c in EXISTING if c != name}
                m = evaluate(sig[name].loc[me], fwd, liq, ctrl, COST.get(uni, 0.003),
                             member_me=member)
                sm = summarize(m, factors=factors, market=market_of(uni))
                results.setdefault((price_col, name), {})[uni] = sm
                if sm:
                    table.append({"price": price_col, "signal": name, "universe": uni, **sm})
    return results, pd.DataFrame(table)


def report(results, table, start):
    today = dt.date.today().isoformat()
    os.makedirs(OUT, exist_ok=True)
    table.to_csv(f"{OUT}/ev0-{today}.csv", index=False)
    L = [f"# EV-0 report — {today}", "",
         f"Monthly rebalance from {start}; forward return = next month's total return (adj_close). "
         "Liquidity: 63-day median dollar volume ≥ the month's 20th percentile. "
         f"Costs per trade: {COST}.", "",
         "> **Survivorship:** SP500 uses POINT-IN-TIME membership (EV-1, ADR 0025 — applied "
         "2026-10-27). Universes without interval history (NIFTY500 and the ADR 0029 expansion) "
         "still use today's constituents; their price-signal results stay biased toward winners.",
         "> Criterion 4 uses price controls only (the other composite price inputs); α / α t regress Q5−Q1 on published FF5+MOM (US) / IIM-A 4F (IN) factor returns (G-20).", "",
         "| price | signal | verdict | universe | months | IC | NW t | IC 1st/2nd half | Q5−Q1 /yr | net /yr | turnover | FM t | α /yr | α t |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (price_col, name), per in results.items():
        v, crit = verdict(per)
        for uni, s in per.items():
            if not s:
                continue
            aa = s.get("alpha_ann", np.nan)
            at = s.get("alpha_t_nw", np.nan)
            L.append(f"| {price_col} | {name} | **{v}** | {uni} | {s['months']} | {s['ic_mean']:.3f} | "
                     f"{s['ic_t_nw']:.1f} | {s['ic_h1']:.3f}/{s['ic_h2']:.3f} | {s['spread_ann']:.1%} | "
                     f"{s['net_ann']:.1%} | {s['turnover']:.0%} | {s['fm_t_nw']:.1f} | "
                     f"{'' if pd.isna(aa) else f'{aa:.1%}'} | {'' if pd.isna(at) else f'{at:.1f}'} |")
        if crit:
            L.append(f"| | | {' · '.join(k + (' ✓' if ok else ' ✗') for k, ok in crit.items())} | | | | | | | | | | | |")
    path = f"{OUT}/report-{today}.md"
    open(path, "w").write("\n".join(L) + "\n")
    print(path)
    return path


# ---------------------------------------------------------------- EV-19 / EV-20: point-in-time fundamentals
# Research only (evidence roadmap §8): nothing here feeds scoring. Every fact is used only
# from the day AFTER its first filing (`filed` < month-end, strictly), and only its
# first-filed value — later restatements (comparatives re-filed in the next 10-Q/10-K)
# are dropped, so the panel never sees a number the market did not have at the time.
PIT_SOURCES = ("edgar", "nse_cons", "nse_sa")
PIT_METRICS = ("eps", "net_income", "operating_income", "total_revenue", "gross_profit",
               "ocf", "capex", "dividends_paid", "shareholder_equity", "total_debt", "total_assets",
               "current_assets", "current_liabilities", "shares_outstanding",
               "profit_before_tax", "finance_costs")
FLOW = ("eps", "net_income", "operating_income", "total_revenue", "gross_profit",
        "ocf", "capex", "dividends_paid", "profit_before_tax", "finance_costs")
INSTANT = ("shareholder_equity", "total_debt", "total_assets", "current_assets", "current_liabilities")
EV10_14 = ("gpa", "op_prof", "asset_growth", "accruals", "share_issuance", "f_score", "net_payout_yield")
STALE_DAYS = 456          # ~15 months: an older fact counts as missing
SUE_N, SUE_MIN = 8, 4     # sigma over the prior 8 seasonal differences, at least 4
SUE_HOLD_DAYS = 91        # a surprise is "live" for ~60 trading days after its filing
PIT_FLAGSHIP = ("SP500", "NIFTY500")
US_VALUE = {"ep": True, "bp": True, "ebit_ev": True, "fcf_yield": True}
US_QUALITY = {"roe": True, "op_margin": True, "low_de": True}
IN_VALUE = {"ep": True}
IN_QUALITY = {"ebit_margin": True, "int_cover": True}
Q_DUR = (75, 105)         # financial_facts.duration_days of a discrete quarter


def export_pit():
    """financial_facts (all durations, with duration_days) + split history -> out/ev0/.
    financial_facts / corporate_actions are plain tables (not hypertables); one bounded
    COPY each, no server-side sort (sorted locally)."""
    cmd = os.environ.get("PSQL_CMD")
    if not cmd:
        sys.exit("set PSQL_CMD (see module docstring)")
    src = ",".join(f"'{s}'" for s in PIT_SOURCES)
    met = ",".join(f"'{m}'" for m in PIT_METRICS)
    fsql = ("COPY (SELECT symbol, source, metric, period_end, duration_days, filed, value "
            f"FROM financial_facts WHERE source IN ({src}) AND metric IN ({met})) "
            "TO STDOUT WITH CSV HEADER")
    raw = subprocess.run(cmd + " -v ON_ERROR_STOP=1 -c " + _q(fsql), shell=True, check=True,
                         capture_output=True).stdout
    fin = pd.read_csv(io.BytesIO(raw), parse_dates=["period_end", "filed"])
    os.makedirs(OUT, exist_ok=True)
    fin.to_parquet(f"{OUT}/financials_pit.parquet", index=False)
    print(f"financials_pit: {len(fin)} rows, {fin.symbol.nunique()} symbols, "
          f"sources {sorted(fin.source.unique())}")
    ssql = ("COPY (SELECT symbol, ts::date AS d, ratio FROM corporate_actions "
            "WHERE action_type = 'split' AND ratio > 0) TO STDOUT WITH CSV HEADER")
    raw = subprocess.run(cmd + " -v ON_ERROR_STOP=1 -c " + _q(ssql), shell=True, check=True,
                         capture_output=True).stdout
    spl = pd.read_csv(io.BytesIO(raw), parse_dates=["d"])
    spl.to_parquet(f"{OUT}/splits.parquet", index=False)
    print(f"splits: {len(spl)} events, {spl.symbol.nunique()} symbols")
    export_factors(cmd)


def first_filed(ff):
    """One row per (symbol, source, metric, period_end, duration_days): the FIRST filing."""
    keys = ["symbol", "source", "metric", "period_end", "duration_days"]
    return ff.sort_values("filed", kind="stable").drop_duplicates(keys, keep="first")


def pick_nse_source(ff):
    """India: per symbol keep consolidated (nse_cons) when it has any quarterly EPS, else
    standalone (nse_sa). Mixing the two would break year-on-year differences."""
    nse = ff[ff.source.isin(["nse_cons", "nse_sa"])]
    has_cons = set(nse[(nse.source == "nse_cons") & (nse.metric == "eps")
                       & nse.duration_days.between(*Q_DUR)].symbol)
    keep = ~ff.source.isin(["nse_cons", "nse_sa"]) | \
        ((ff.source == "nse_cons") & ff.symbol.isin(has_cons)) | \
        ((ff.source == "nse_sa") & ~ff.symbol.isin(has_cons))
    return ff[keep]



def split_factor(dates, split_dates, ratios):
    """F(t) = product of split ratios with ex-date AFTER t. stock_prices.close is back-adjusted
    to today's share basis, so a per-share number reported at t converts to today's basis as
    x / F(t) (EPS) or x * F(t) (share counts)."""
    sd = np.asarray(split_dates, dtype="datetime64[ns]")
    order = np.argsort(sd)
    sd, r = sd[order], np.asarray(ratios, float)[order]
    suffix = np.append(np.cumprod(r[::-1])[::-1], 1.0)        # suffix[i] = prod r[i:]
    idx = np.searchsorted(sd, np.asarray(dates, dtype="datetime64[ns]"), side="right")
    return suffix[idx]


def split_adjust(ff, splits):
    """EPS -> divide by F(filed); shares_outstanding -> multiply by F(filed)."""
    ff = ff.copy()
    if splits is None or splits.empty:
        return ff
    by = {s: g for s, g in splits.groupby("symbol")}
    for metric, op in (("eps", "div"), ("shares_outstanding", "mul")):
        m = ff.metric == metric
        for sym, idx in ff[m].groupby("symbol").groups.items():
            g = by.get(sym)
            if g is None:
                continue
            f = split_factor(ff.loc[idx, "filed"].values, g.d.values, g.ratio.values)
            ff.loc[idx, "value"] = ff.loc[idx, "value"] / f if op == "div" else ff.loc[idx, "value"] * f
    return ff


def discrete_quarters(ff):
    """Flow facts -> discrete ~3-month quarters. A 3M row is used as filed; a quarter that only
    exists inside a year-to-date figure (Q4 = FY - 9M; cash-flow quarters, which EDGAR reports
    YTD) is YTD(n quarters) - YTD(n-1 quarters, period_end ~91 days earlier), available from
    the later filing. Input: first-filed rows (symbol, metric, period_end, duration_days,
    filed, value). Output: symbol, metric, period_end, filed, value."""
    cols = ["symbol", "metric", "period_end", "filed", "value"]
    r = ff.dropna(subset=["duration_days"]).copy()
    r = r[r.duration_days >= 75]
    r["n"] = (r.duration_days / 91.3).round().astype(int)
    q = r[r.duration_days.between(*Q_DUR)]
    q = q.sort_values("filed").drop_duplicates(["symbol", "metric", "period_end"])[cols]
    y = r[(r.n >= 2) & (r.n <= 4)].copy()
    if y.empty:
        return q.reset_index(drop=True)
    y["target"] = y.period_end - pd.Timedelta(days=91)
    y["n_prev"] = y.n - 1
    prev = r[["symbol", "metric", "n", "period_end", "filed", "value"]].rename(
        columns={"n": "n_prev", "period_end": "pe_prev", "filed": "filed_prev", "value": "v_prev"})
    y = pd.merge_asof(y.sort_values("target"), prev.sort_values("pe_prev"),
                      left_on="target", right_on="pe_prev", by=["symbol", "metric", "n_prev"],
                      tolerance=pd.Timedelta(days=20), direction="nearest")
    y = y.dropna(subset=["v_prev"])
    y["value"] = y.value - y.v_prev
    y["filed"] = y[["filed", "filed_prev"]].max(axis=1)
    y = y.sort_values("filed").drop_duplicates(["symbol", "metric", "period_end"])[cols]
    # a period that already has a direct 3M row keeps it
    k = q.assign(k=1).sort_values("period_end")[["symbol", "metric", "period_end", "k"]] \
        .rename(columns={"period_end": "pe_q"})
    y = pd.merge_asof(y.sort_values("period_end"), k, left_on="period_end", right_on="pe_q",
                      by=["symbol", "metric"], tolerance=pd.Timedelta(days=10),
                      direction="nearest")
    y = y[y.k.isna()][cols]
    return pd.concat([q, y], ignore_index=True).sort_values(
        ["symbol", "metric", "period_end"]).reset_index(drop=True)


def ttm(q):
    """Trailing-twelve-month sums of 4 consecutive discrete quarters (span 250-300 days
    between the 1st and 4th period_end), available from the latest of their filings."""
    q = q.sort_values(["symbol", "metric", "period_end"]).reset_index(drop=True)
    g = q.groupby(["symbol", "metric"])
    v, f = q.value.copy(), q.filed.copy()
    for k in (1, 2, 3):
        v = v + g.value.shift(k)
        f = pd.concat([f, g.filed.shift(k)], axis=1).max(axis=1)
    span = (q.period_end - g.period_end.shift(3)).dt.days
    out = q.assign(value=v, filed=f)[span.between(250, 300) & v.notna()]
    return out.reset_index(drop=True)


def sue_events(q, n=SUE_N, min_n=SUE_MIN):
    """Standardized unexpected earnings per filed quarter (Bernard & Thomas 1989 seasonal
    random walk): SUE = (EPS_q - EPS_{q-4}) / sigma(prior n seasonal differences, >= min_n).
    q: discrete quarterly EPS (symbol, period_end, filed, value), split-adjusted."""
    q = q.sort_values(["symbol", "period_end"]).reset_index(drop=True)
    lag = q[["symbol", "period_end", "value"]].rename(
        columns={"period_end": "pe_lag", "value": "v_lag"}).sort_values("pe_lag")
    q["target"] = q.period_end - pd.Timedelta(days=364)
    m = pd.merge_asof(q.sort_values("target"), lag, left_on="target", right_on="pe_lag",
                      by="symbol", tolerance=pd.Timedelta(days=20), direction="nearest")
    m = m.sort_values(["symbol", "period_end"]).reset_index(drop=True)
    m["diff"] = m.value - m.v_lag
    m["sigma"] = m.groupby("symbol")["diff"].transform(
        lambda s: s.shift(1).rolling(n, min_periods=min_n).std())
    m["sue"] = m["diff"] / m.sigma.where(m.sigma > 0)
    return m.dropna(subset=["sue"])[["symbol", "period_end", "filed", "sue"]].reset_index(drop=True)


def asof_panel(facts, me, symbols, value="value", max_age=STALE_DAYS, age_from="period_end"):
    """(month-end x symbol) panel of the latest fact FILED STRICTLY BEFORE each month-end.
    A filing that arrives late for an older period never replaces a newer period already
    known. Facts older than max_age days (measured from period_end, or from filed for
    event signals) are treated as missing."""
    out = pd.DataFrame(np.nan, index=me, columns=pd.Index(symbols))
    f = facts[facts.symbol.isin(set(symbols))].sort_values(["symbol", "filed", "period_end"])
    if f.empty:
        return out
    prior = f.groupby("symbol").period_end.transform(lambda s: s.cummax().shift(1))
    f = f[prior.isna() | (f.period_end > prior)]
    grid = pd.DataFrame({"t": np.repeat(me.values, f.symbol.nunique()),
                         "symbol": np.tile(f.symbol.unique(), len(me))}).sort_values("t")
    right = f.sort_values("filed")[["symbol", "filed", "period_end", value]].copy()
    right["filed"] = pd.to_datetime(right["filed"]).astype(grid["t"].dtype)
    right["period_end"] = pd.to_datetime(right["period_end"]).astype(grid["t"].dtype)
    m = pd.merge_asof(grid, right,
                      left_on="t", right_on="filed", by="symbol", allow_exact_matches=False,
                      direction="backward")
    age = (m.t - m[age_from]).dt.days
    m.loc[age > max_age, value] = np.nan
    p = m.pivot(index="t", columns="symbol", values=value)
    out.update(p)
    return out


def winsor_rank(p, higher_is_better=True):
    """Screener pct_rank, per month: winsorize 1/99, cross-sectional percentile in [0,1]."""
    v = p if higher_is_better else -p
    lo, hi = v.quantile(0.01, axis=1), v.quantile(0.99, axis=1)
    return v.clip(lo, hi, axis=0).rank(axis=1, pct=True)


def sleeve(components, directions, min_present):
    """Screener-style sleeve: mean of component percentile ranks, a missing component = 0.5
    (NEUTRAL, as stock_screener.py does), NaN when fewer than min_present components exist."""
    ranks = [winsor_rank(components[k], d) for k, d in directions.items()]
    present = sum(r.notna().astype(int) for r in ranks)
    s = sum(r.fillna(0.5) for r in ranks) / len(ranks)
    return s.where(present >= min_present)


def ratio(a, b, positive_denominator=True):
    b = b.where(b > 0) if positive_denominator else b.where(b != 0)
    return a / b


def fundamental_panels(fin, splits, me, symbols, close_me):
    """All EV-19/EV-20 month-end panels for one universe. fin: raw financials_pit rows.
    close_me: month-end close (split-adjusted to today's basis, like stock_prices.close)."""
    ff = first_filed(fin[fin.symbol.isin(set(symbols))])
    ff = pick_nse_source(ff)
    ff = split_adjust(ff, splits)
    flows = discrete_quarters(ff[ff.metric.isin(FLOW)])
    t4 = ttm(flows)
    P = lambda df, metric, **kw: asof_panel(df[df.metric == metric], me, symbols, **kw)  # noqa: E731
    inst = ff[ff.metric.isin(INSTANT) & (ff.duration_days.fillna(0) < 75)]
    sh = ff[ff.metric == "shares_outstanding"].sort_values("duration_days") \
        .drop_duplicates(["symbol", "period_end"])
    out = {}
    out["sue"] = asof_panel(sue_events(flows[flows.metric == "eps"]), me, symbols, value="sue",
                            max_age=SUE_HOLD_DAYS, age_from="filed")
    ni, oi, rev = P(t4, "net_income"), P(t4, "operating_income"), P(t4, "total_revenue")
    gp, ocf = P(t4, "gross_profit"), P(t4, "ocf")
    eq, debt = P(inst, "shareholder_equity"), P(inst, "total_debt")
    ta = P(inst, "total_assets")
    ca, cl = P(inst, "current_assets"), P(inst, "current_liabilities")
    sh_p = P(sh, "shares_outstanding")
    mcap = sh_p * close_me
    is_us = ff.source.eq("edgar").groupby(ff.symbol).any().reindex(symbols, fill_value=False)
    us = is_us[is_us].index
    ind = is_us[~is_us].index
    # US (EDGAR): EV-20 sleeves + EV-10..14 (profitability, investment, accruals, issuance, F-score)
    ta_prev = ta.shift(12)
    sh_prev = sh_p.shift(12)
    roa = ratio(ni, ta)
    lev = ratio(debt, ta)
    cr = ratio(ca, cl)
    gm = ratio(gp, rev)
    at = ratio(rev, ta)
    f_bits = [
        (roa > 0).astype(float).where(roa.notna()),
        (ocf > 0).astype(float).where(ocf.notna()),
        (roa > roa.shift(12)).astype(float).where(roa.notna() & roa.shift(12).notna()),
        (ocf > ni).astype(float).where(ocf.notna() & ni.notna()),
        (lev < lev.shift(12)).astype(float).where(lev.notna() & lev.shift(12).notna()),
        (cr > cr.shift(12)).astype(float).where(cr.notna() & cr.shift(12).notna()),
        (sh_p <= sh_prev).astype(float).where(sh_p.notna() & sh_prev.notna()),
        (gm > gm.shift(12)).astype(float).where(gm.notna() & gm.shift(12).notna()),
        (at > at.shift(12)).astype(float).where(at.notna() & at.shift(12).notna()),
    ]
    f_tested = sum(b.notna().astype(int) for b in f_bits)
    f_score = sum(b.fillna(0.0) for b in f_bits).where(f_tested >= 6)
    us_c = {"ep": ratio(ni, mcap), "bp": ratio(eq, mcap),
            "ebit_ev": ratio(oi, mcap + debt.fillna(0)),
            "fcf_yield": ratio(ocf - P(t4, "capex").abs(), mcap),
            "roe": ratio(ni, eq), "op_margin": ratio(oi, rev),
            "low_de": -ratio(debt, eq),
            # EV-10..14 + G-21 net payout yield (higher = better):
            "gpa": ratio(gp, ta),
            "op_prof": ratio(oi, eq),
            "asset_growth": -ratio(ta - ta_prev, ta_prev),
            "accruals": -ratio(ni - ocf, ta),
            "share_issuance": -ratio(sh_p - sh_prev, sh_prev),
            "f_score": f_score,
            # G-21 net payout yield (Boudoukh et al. 2007): dividend yield + net buyback yield
            "net_payout_yield": ratio(P(t4, "dividends_paid").abs().fillna(0.0), mcap)
                                - ratio(sh_p - sh_prev, sh_prev)}
    # India (NSE results): income statement only — no balance sheet, no share count.
    #   value  = TTM EPS / price;  quality = EBIT margin, interest cover (EBIT / finance costs)
    eps = P(t4, "eps")
    ebit = P(t4, "profit_before_tax") + P(t4, "finance_costs")
    fc = P(t4, "finance_costs")
    cover = (ebit / fc.where(fc > 0)).clip(upper=100)
    cover = cover.mask((fc == 0) & ebit.notna(), 100.0)      # no finance costs = best cover
    in_c = {"ep": ratio(eps, close_me), "ebit_margin": ratio(ebit, rev), "int_cover": cover}

    def only(p, keep):
        p = p.reindex(columns=symbols).copy()
        p.loc[:, ~symbols.isin(keep)] = np.nan
        return p
    for k, p in us_c.items():
        out[k] = only(p, us)
    for k, p in in_c.items():
        ip = only(p, ind)
        out[k] = ip if k not in out else out[k].fillna(ip)
    return out, (len(us), len(ind))


def run_pit(start):
    """EV-19 (SUE) and EV-20 (value/quality sleeves) through the same evaluate()/verdict()."""
    df = pd.read_parquet(f"{OUT}/prices.parquet")
    df = df[df.d >= pd.Timestamp(start) - pd.Timedelta(days=400)]
    fin = pd.read_parquet(f"{OUT}/financials_pit.parquet")
    spl = pd.read_parquet(f"{OUT}/splits.parquet") if os.path.exists(f"{OUT}/splits.parquet") \
        else None
    fac_path = f"{OUT}/factors.parquet"
    factors = pd.read_parquet(fac_path) if os.path.exists(fac_path) else None
    fin_syms = set(fin.symbol)
    results, table, notes = {}, [], []
    for uni, g in df.groupby("universe"):
        cover = g.symbol[g.symbol.isin(fin_syms)].nunique() / g.symbol.nunique()
        if cover < 0.5:
            notes.append(f"{uni}: skipped — fundamentals for {cover:.0%} of symbols")
            continue
        wide = {c: g.pivot(index="d", columns="symbol", values=c).sort_index()
                for c in ("close", "adj_close", "volume")}
        tr = wide["adj_close"].fillna(wide["close"]).ffill(limit=5)
        sig = signals(tr, wide["volume"], wide["close"])
        me = month_ends(tr.index)
        me = me[me >= pd.Timestamp(start)]
        fwd = tr.loc[me].shift(-1) / tr.loc[me] - 1
        liq = sig["_liq"].loc[me]
        member = membership_mask(me, tr.columns, uni)
        close_me = wide["close"].ffill(limit=5).loc[me]
        fp, (n_us, n_in) = fundamental_panels(fin, spl, me, tr.columns, close_me)
        if member is not None:   # rank sleeves among that month's members only
            fp = {k: v.where(member) for k, v in fp.items()}
        if n_us >= n_in:
            fp["value"] = sleeve(fp, US_VALUE, 2)
            fp["quality"] = sleeve(fp, US_QUALITY, 2)
            # EV-17 candidate composite v2: value + profitability (gpa) + investment (asset_growth) + 12-1 mom
            fp["composite_v2"] = sleeve(
                {"value": fp["value"], "gpa": fp["gpa"], "asset_growth": fp["asset_growth"],
                 "ret_12_1": sig["ret_12_1"].loc[me]},
                {"value": True, "gpa": True, "asset_growth": True, "ret_12_1": True}, 3)
            comps = list(US_VALUE) + list(US_QUALITY) + list(EV10_14) + ["composite_v2"]
        else:
            fp["value"] = sleeve(fp, IN_VALUE, 1)
            fp["quality"] = sleeve(fp, IN_QUALITY, 1)
            fp["composite_v2"] = sleeve(
                {"value": fp["value"], "quality": fp["quality"], "ret_12_1": sig["ret_12_1"].loc[me]},
                {"value": True, "quality": True, "ret_12_1": True}, 2)
            comps = list(IN_VALUE) + list(IN_QUALITY) + ["composite_v2"]
        notes.append(f"{uni}: {n_us} EDGAR / {n_in} NSE symbols with facts; "
                     f"{'point-in-time' if member is not None else 'TODAY’S (biased)'} membership")
        price_ctrl = {c: sig[c].loc[me] for c in EXISTING}
        cost = COST.get(uni, 0.003)
        mkt = market_of(uni)
        for name in ["sue", "value", "quality"] + comps:
            m = evaluate(fp[name], fwd, liq, price_ctrl, cost, member_me=member)
            sm = summarize(m, factors=factors, market=mkt)
            if name in ("sue", "value", "quality", "composite_v2") and sm:
                full = dict(price_ctrl, **{k: fp[k] for k in ("sue", "value", "quality")
                                           if k != name})
                sm["fm_t_full"] = summarize(evaluate(fp[name], fwd, liq, full, cost,
                                                     member_me=member)).get("fm_t_nw", np.nan)
            results.setdefault(name, {})[uni] = sm
            if sm:
                table.append({"signal": name, "universe": uni, **sm})
        print(f"{uni}: done", flush=True)
    return results, pd.DataFrame(table), notes


def report_pit(results, table, notes, start):
    today = dt.date.today().isoformat()
    os.makedirs(OUT, exist_ok=True)
    table.to_csv(f"{OUT}/ev19-20-{today}.csv", index=False)
    L = [f"# EV-19 / EV-20 report — {today}", "",
         "Point-in-time fundamentals through the EV-0 harness (`ops-tools/ev0.py run-pit`). "
         f"Monthly from {start}; forward return = next month's total return; liquidity floor and "
         f"costs {COST} as EV-0. Facts used only when FIRST filed strictly before the month-end; "
         "restatements ignored; EPS/share counts split-adjusted to today's basis via "
         "corporate_actions.", "",
         "- **EV-19 SUE**: (EPS_q − EPS_q−4) / σ(prior 8 seasonal diffs, ≥4); Q4 and other "
         "YTD-only quarters derived as YTD − prior YTD; signal live for 91 days after the filing date. "
         "earnings_calendar (schema 19) holds only forward dates from 2026-10-27, so `filed` "
         "(10-Q/10-K or NSE results date — usually AFTER the press-release announcement) is the event date: "
         "the measured drift is post-filing, a conservative lower bound on PEAD.",
         "- **EV-20 sleeves** (screener pct-rank style, NA = 0.5): US value = E/P, B/P, EBIT/EV, FCF/P; "
         "US quality = ROE, op margin, −D/E. India (NSE results, no balance sheet): value = E/P only; "
         "quality = EBIT margin, interest cover — a PARTIAL sleeve.",
         "- Verdict: §5 criteria per universe; **flagship** = SP500 + NIFTY500 jointly (criterion 2 needs both). "
         "FM t = price controls (the five composite price inputs); FM t full = price + the other "
         "EV-19/20 sleeves.",
         "- Survivorship: prices/facts exist only for TODAY's constituents of some universe; SP500 "
         "membership is point-in-time (EV-1) but removed names without prices drop out. NIFTY500 and "
         "SP400/SP600 use today's constituents (biased).", ""]
    L += [f"- {n}" for n in notes] + [""]
    L += ["| signal | universe | verdict (this universe) | months | names | IC | NW t | IC 1st/2nd half | "
          "Q5−Q1 /yr | net /yr | turnover | FM t | FM t full | α /yr | α t |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, per in results.items():
        for uni, s in per.items():
            if not s:
                continue
            v, crit = verdict({uni: s})
            fails = ", ".join(k for k, ok in crit.items() if not ok) or "—"
            full = s.get("fm_t_full", np.nan)
            aa = s.get("alpha_ann", np.nan)
            at = s.get("alpha_t_nw", np.nan)
            L.append(f"| {name} | {uni} | **{v}** ({'fails ' + fails if v == 'FAIL' else 'all 4'}) | "
                     f"{s['months']} | {s['names']} | {s['ic_mean']:.3f} | {s['ic_t_nw']:.1f} | "
                     f"{s['ic_h1']:.3f}/{s['ic_h2']:.3f} | {s['spread_ann']:.1%} | {s['net_ann']:.1%} | "
                     f"{s['turnover']:.0%} | {s['fm_t_nw']:.1f} | "
                     f"{'' if pd.isna(full) else f'{full:.1f}'} | "
                     f"{'' if pd.isna(aa) else f'{aa:.1%}'} | "
                     f"{'' if pd.isna(at) else f'{at:.1f}'} |")
        flag = {u: s for u, s in per.items() if u in PIT_FLAGSHIP and s}
        if flag:
            v, crit = verdict(flag)
            L.append(f"| {name} | **flagship {'+'.join(flag)}** | **{v}** · "
                     f"{' · '.join(k + (' ✓' if ok else ' ✗') for k, ok in crit.items())} "
                     "| | | | | | | | | | | | |")
    path = f"{OUT}/report-ev19-20-{today}.md"
    open(path, "w").write("\n".join(L) + "\n")
    print(path)
    return path


# ---------------------------------------------------------------- Multibagger PIT backtest
FINANCIAL_SECTORS = {"Financial Services", "Financials"}


def pit_annual_cagr_panel(ff, metric, me, symbols, min_years=1.9, max_age_days=550):
    """Point-in-time annual CAGR (2-3 fiscal years) strictly using filings with filed < t.

    Matches manifests/telegram/stocks.py::cagr & valuation.py::cagr:
    - requires positive start and end values separated by >= min_years (up to 3 steps back);
    - rejects series where the newest fiscal year contracted >15% vs the prior fiscal year
      (ADR 0033 trough-base guard).
    """
    out = pd.DataFrame(np.nan, index=me, columns=pd.Index(symbols))
    ann = ff[(ff.metric == metric) & (ff.duration_days.between(350, 380))
             & (ff.symbol.isin(set(symbols)))].copy()
    if ann.empty:
        return out
    ann = ann.sort_values(["symbol", "filed", "period_end"])
    me_vals = pd.DatetimeIndex(me).values
    for sym, g in ann.groupby("symbol"):
        # Deduplicate per period_end keeping FIRST filed (point-in-time)
        g = g.sort_values("filed").drop_duplicates("period_end").sort_values("filed")
        filed = g.filed.values
        pe = g.period_end.values
        val = g.value.to_numpy(float)
        col = np.full(len(me_vals), np.nan)
        for i, t in enumerate(me_vals):
            k = int(np.searchsorted(filed, t, side="left"))  # strictly before t
            if k < 2:
                continue
            # Sort known periods descending by period_end
            order = np.argsort(pe[:k])[::-1]
            pes = pe[:k][order]
            vals = val[:k][order]
            age = (pd.Timestamp(t) - pd.Timestamp(pes[0])).days
            if age > max_age_days:
                continue
            new_v = vals[0]
            if not np.isfinite(new_v) or new_v <= 0:
                continue
            # ADR 0033 trough-base guard: newest FY must not contract >15% vs prior FY
            if len(vals) >= 3 and np.isfinite(vals[1]) and vals[1] > 0 and new_v < 0.85 * vals[1]:
                continue
            back = min(3, len(vals) - 1)
            old_v = vals[back]
            yrs = (pd.Timestamp(pes[0]) - pd.Timestamp(pes[back])).days / 365.25
            if yrs < min_years or not np.isfinite(old_v) or old_v <= 0:
                continue
            col[i] = (new_v / old_v) ** (1.0 / yrs) - 1.0
        out[sym] = col
    return out


def evaluate_screen(mask, fwd, cost, member_me=None, fwd_12m=None, fwd_36m=None):
    """Evaluate a binary monthly selection screen (equal-weighted passing names vs universe).

    Returns a DataFrame indexed by month-end with columns:
      n_pass, n_univ, port_ret, bench_ret, excess, turnover, net_excess,
      fwd12_excess (optional), multibagger_3y (optional share >= 2.0x over 36m).
    """
    rows = []
    prev_w = pd.Series(dtype=float)
    for t in mask.index:
        f = fwd.loc[t].dropna()
        if member_me is not None:
            m = member_me.loc[t]
            f = f[m.reindex(f.index, fill_value=False)]
        if len(f) < MIN_NAMES:
            continue
        passed = mask.loc[t].reindex(f.index, fill_value=False).fillna(False).astype(bool)
        picks = f.index[passed]
        bench = float(f.mean())
        if len(picks) == 0:
            rows.append({"d": t, "n_pass": 0, "n_univ": len(f), "port_ret": np.nan,
                         "bench_ret": bench, "excess": np.nan, "turnover": np.nan,
                         "net_excess": np.nan, "fwd12_excess": np.nan, "mb3y": np.nan})
            continue
        w = pd.Series(1.0 / len(picks), index=picks)
        to = float(w.sub(prev_w, fill_value=0.0).abs().sum() / 2.0)
        prev_w = w
        pret = float(f.loc[picks].mean())
        exc = pret - bench
        net_exc = exc - 2.0 * to * cost  # round-trip cost on changed sleeve
        f12_exc = np.nan
        if fwd_12m is not None and t in fwd_12m.index:
            f12 = fwd_12m.loc[t].reindex(f.index).dropna()
            p12 = f12.reindex(picks).dropna()
            if len(p12) > 0 and len(f12) >= MIN_NAMES:
                f12_exc = float(p12.mean() - f12.mean())
        mb3y = np.nan
        if fwd_36m is not None and t in fwd_36m.index:
            p36 = fwd_36m.loc[t].reindex(picks).dropna()
            if len(p36) > 0:
                mb3y = float((p36 >= 1.0).mean())  # +100% = 2x in 3y
        rows.append({"d": t, "n_pass": len(picks), "n_univ": len(f), "port_ret": pret,
                     "bench_ret": bench, "excess": exc, "turnover": to,
                     "net_excess": net_exc, "fwd12_excess": f12_exc, "mb3y": mb3y})
    return pd.DataFrame(rows).set_index("d") if rows else pd.DataFrame()


def summarize_screen(df, factors=None, market="US"):
    """Summarize monthly screen backtest metrics including NW-HAC t-stat & FF5+MOM alpha."""
    if df.empty:
        return {}
    act = df.dropna(subset=["excess"])
    if len(act) < 12:
        return {}
    mid = len(act) // 2
    exc_ann = float(act.excess.mean() * 12.0)
    net_ann = float(act.net_excess.mean() * 12.0)
    vol_ann = float(act.excess.std() * np.sqrt(12.0))
    ir = exc_ann / vol_ann if vol_ann > 0 else np.nan
    port_ann = float(act.port_ret.mean() * 12.0)
    bench_ann = float(act.bench_ret.mean() * 12.0)
    out = {
        "months_total": len(df),
        "months_active": len(act),
        "avg_pass": float(act.n_pass.mean()),
        "med_pass": float(act.n_pass.median()),
        "port_ann": port_ann,
        "bench_ann": bench_ann,
        "excess_ann": exc_ann,
        "net_ann": net_ann,
        "excess_t_nw": float(nw_t(act.excess)),
        "net_t_nw": float(nw_t(act.net_excess)),
        "ir": float(ir),
        "hit_1m": float((act.excess > 0).mean()),
        "h1_exc": float(act.excess.iloc[:mid].mean() * 12.0),
        "h2_exc": float(act.excess.iloc[mid:].mean() * 12.0),
        "turnover": float(act.turnover.mean()),
        "fwd12_exc": float(act.fwd12_excess.mean()) if act.fwd12_excess.notna().any() else np.nan,
        "mb3y_rate": float(act.mb3y.mean()) if act.mb3y.notna().any() else np.nan,
    }
    if factors is not None and not factors.empty:
        a_ann, a_t, a_n = factor_alpha(act.excess, factors, market)
        out["alpha_ann"] = a_ann
        out["alpha_t_nw"] = a_t
        out["alpha_months"] = a_n
    return out


def run_multibagger(start="2012-01-01", universe="SP500"):
    """Point-in-time backtest of Practitioner Lynch & Academic SQM Multibagger screens + gate ablations."""
    df = pd.read_parquet(f"{OUT}/prices.parquet")
    df = df[(df.universe == universe) & (df.d >= pd.Timestamp(start) - pd.Timedelta(days=400))]
    fin = pd.read_parquet(f"{OUT}/financials_pit.parquet")
    spl = pd.read_parquet(f"{OUT}/splits.parquet") if os.path.exists(f"{OUT}/splits.parquet") else None
    factors = pd.read_parquet(f"{OUT}/factors.parquet") if os.path.exists(f"{OUT}/factors.parquet") else None

    sectors = df.drop_duplicates("symbol").set_index("symbol")["sector"].to_dict()
    wide = {c: g_piv for c, g_piv in (
        (c, df.pivot(index="d", columns="symbol", values=c).sort_index())
        for c in ("close", "adj_close", "volume")
    )}
    tr = wide["adj_close"].fillna(wide["close"]).ffill(limit=5)
    sig = signals(tr, wide["volume"], wide["close"])
    me = month_ends(tr.index)
    me = me[me >= pd.Timestamp(start)]
    tr_me = tr.loc[me]
    fwd_1m = tr_me.shift(-1) / tr_me - 1.0
    fwd_12m = tr_me.shift(-12) / tr_me - 1.0
    fwd_36m = tr_me.shift(-36) / tr_me - 1.0
    member = membership_mask(me, tr.columns, universe)
    close_me = wide["close"].ffill(limit=5).loc[me]

    ff = split_adjust(first_filed(fin[fin.symbol.isin(set(tr.columns))]), spl)
    flows = discrete_quarters(ff[ff.metric.isin(FLOW)])
    t4 = ttm(flows)
    P = lambda frame, m: asof_panel(frame[frame.metric == m], me, tr.columns)  # noqa: E731
    inst = ff[ff.metric.isin(INSTANT) & (ff.duration_days.fillna(0) < 75)]
    sh = ff[ff.metric == "shares_outstanding"].sort_values("duration_days") \
        .drop_duplicates(["symbol", "period_end"])

    ni, oi, rev = P(t4, "net_income"), P(t4, "operating_income"), P(t4, "total_revenue")
    ocf, capex = P(t4, "ocf"), P(t4, "capex").abs()
    fcf = ocf - capex
    eq, debt = P(inst, "shareholder_equity"), P(inst, "total_debt")
    mcap = P(sh, "shares_outstanding") * close_me
    if member is not None:
        mcap_mem = mcap.where(member)
    else:
        mcap_mem = mcap
    size_pct = mcap_mem.rank(axis=1, pct=True)

    roe = ratio(ni, eq)
    op_margin = ratio(oi, rev)
    de = ratio(debt, eq)
    pe = ratio(mcap, ni)
    fcf_y = ratio(fcf, mcap)

    rev_cagr = pit_annual_cagr_panel(ff, "total_revenue", me, tr.columns)
    eps_cagr = pit_annual_cagr_panel(ff, "eps", me, tr.columns)
    ni_cagr = pit_annual_cagr_panel(ff, "net_income", me, tr.columns)
    earn_cagr = eps_cagr.combine_first(ni_cagr)
    max_growth = pd.concat([rev_cagr, earn_cagr]).groupby(level=0).max()
    peg = pe / (earn_cagr.where(earn_cagr > 0) * 100.0)

    sma200 = sig["sma200_ratio"].loc[me]
    ret12 = sig["ret_12m"].loc[me]
    ret12_1 = sig["ret_12_1"].loc[me]
    pos52 = sig["pos_52w"].loc[me]
    is_fin = pd.Series({s: sectors.get(s) in FINANCIAL_SECTORS for s in tr.columns})
    fin_df = pd.DataFrame(np.tile(is_fin.values, (len(me), 1)), index=me, columns=tr.columns)

    # Individual boolean gates
    g_size = size_pct <= 0.70
    g_growth_strict = (rev_cagr >= 0.15) & (earn_cagr >= 0.15)
    g_growth_val = max_growth >= 0.15
    g_roe = roe >= 0.15
    g_qual_prac = (roe >= 0.15) | (op_margin >= 0.15)
    g_qual_acad = (roe >= 0.15) | (op_margin >= 0.12)
    g_debt = fin_df | ((de >= 0.0) & (de <= 1.0))
    g_peg_strict = (peg > 0.0) & (peg <= 2.0)
    g_val_prac = g_peg_strict | ((pe > 0.0) & (pe <= 25.0))
    g_trend = sma200 >= 1.0
    g_r12 = ret12 > 0.0
    g_fcf = fcf > 0.0
    g_mom121 = ret12_1 > 0.0
    g_pos52 = pos52 >= 0.50
    g_val_acad = (fcf_y >= 0.015) | ((pe > 0.0) & (pe <= 40.0))

    screens = {
        "mb_prac_strict (stocks.py)": g_size & g_growth_strict & g_roe & g_debt & g_peg_strict & g_trend,
        "mb_prac_val (valuation.py)": g_size & g_growth_val & g_qual_prac & g_debt & g_val_prac & g_trend & g_r12,
        "mb_academic_sqm": g_size & g_qual_acad & g_fcf & g_debt & g_mom121 & g_pos52 & g_trend & g_val_acad,
        "mb_both (prac_val & acad)": (
            g_size & g_growth_val & g_qual_prac & g_debt & g_val_prac & g_trend & g_r12
            & g_qual_acad & g_fcf & g_mom121 & g_pos52 & g_val_acad
        ),
        # Practitioner leave-one-gate-out ablations
        "prac_val: drop size<=70%": g_growth_val & g_qual_prac & g_debt & g_val_prac & g_trend & g_r12,
        "prac_val: drop growth>=15%": g_size & g_qual_prac & g_debt & g_val_prac & g_trend & g_r12,
        "prac_val: drop quality": g_size & g_growth_val & g_debt & g_val_prac & g_trend & g_r12,
        "prac_val: drop debt<=1.0": g_size & g_growth_val & g_qual_prac & g_val_prac & g_trend & g_r12,
        "prac_val: drop PEG/PE": g_size & g_growth_val & g_qual_prac & g_debt & g_trend & g_r12,
        "prac_val: drop trend/mom": g_size & g_growth_val & g_qual_prac & g_debt & g_val_prac,
        # Academic SQM leave-one-gate-out ablations
        "acad_sqm: drop size<=70%": g_qual_acad & g_fcf & g_debt & g_mom121 & g_pos52 & g_trend & g_val_acad,
        "acad_sqm: drop quality": g_size & g_fcf & g_debt & g_mom121 & g_pos52 & g_trend & g_val_acad,
        "acad_sqm: drop FCF>0": g_size & g_qual_acad & g_debt & g_mom121 & g_pos52 & g_trend & g_val_acad,
        "acad_sqm: drop debt<=1.0": g_size & g_qual_acad & g_fcf & g_mom121 & g_pos52 & g_trend & g_val_acad,
        "acad_sqm: drop 12-1m/trend": g_size & g_qual_acad & g_fcf & g_debt & g_val_acad,
        "acad_sqm: drop val sanity": g_size & g_qual_acad & g_fcf & g_debt & g_mom121 & g_pos52 & g_trend,
    }

    cost = COST.get(universe, 0.002)
    mkt = market_of(universe)
    # Also compute universe baseline 3y 2x rate for comparison
    base_3y_rates = []
    for t in me:
        if t not in fwd_36m.index:
            continue
        f36 = fwd_36m.loc[t].dropna()
        if member is not None:
            f36 = f36[member.loc[t].reindex(f36.index, fill_value=False)]
        if len(f36) >= MIN_NAMES:
            base_3y_rates.append(float((f36 >= 1.0).mean()))
    base_mb3y = float(np.mean(base_3y_rates)) if base_3y_rates else np.nan

    rows = []
    for name, mask in screens.items():
        ev = evaluate_screen(mask, fwd_1m, cost, member_me=member, fwd_12m=fwd_12m, fwd_36m=fwd_36m)
        sm = summarize_screen(ev, factors=factors, market=mkt)
        if sm:
            rows.append({"screen": name, **sm})
    return pd.DataFrame(rows), base_mb3y, member is not None


def report_multibagger(tab, base_mb3y, is_pit, start, universe="SP500"):
    today = dt.date.today().isoformat()
    os.makedirs(OUT, exist_ok=True)
    csv_path = f"{OUT}/multibagger-{universe.lower()}-{today}.csv"
    tab.to_csv(csv_path, index=False)
    L = [
        f"# Multibagger Screen PIT Backtest ({universe}) — {today}",
        "",
        f"Monthly point-in-time backtest (`ops-tools/ev0.py run-multibagger --start {start}`) "
        f"using {'point-in-time' if is_pit else 'current'} `{universe}` membership, first-filed EDGAR "
        "`financial_facts` (strictly `filed < month_end`, split-adjusted), `stock_prices.adj_close` "
        f"total returns, {COST.get(universe, 0.002):.1%}/side transaction costs, and published US FF5+MOM "
        "`factor_returns` (Newey-West HAC, lag 6). Equal-weighted passing cohort vs equal-weighted "
        f"PIT `{universe}` universe baseline (universe 3y >=2x rate: {base_mb3y:.1%}).",
        "",
        "## Screen Results & Gate-by-Gate Ablations",
        "",
        "| screen | months | avg N | port /yr | bench /yr | excess /yr | NW t | net /yr | net t | IR | 1m hit | H1/H2 exc | to/m | 12m exc | 3y >=2x | FF5+MOM α /yr | α t |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in tab.itertuples(index=False):
        f12 = "—" if pd.isna(r.fwd12_exc) else f"{r.fwd12_exc:+.1%}"
        mb3 = "—" if pd.isna(r.mb3y_rate) else f"{r.mb3y_rate:.1%}"
        aa = "—" if pd.isna(getattr(r, "alpha_ann", np.nan)) else f"{r.alpha_ann:+.1%}"
        at = "—" if pd.isna(getattr(r, "alpha_t_nw", np.nan)) else f"{r.alpha_t_nw:.2f}"
        L.append(
            f"| {r.screen} | {int(r.months_active)}/{int(r.months_total)} | {r.avg_pass:.1f} | "
            f"{r.port_ann:+.1%} | {r.bench_ann:+.1%} | {r.excess_ann:+.1%} | {r.excess_t_nw:.2f} | "
            f"{r.net_ann:+.1%} | {r.net_t_nw:.2f} | {r.ir:.2f} | {r.hit_1m:.0%} | "
            f"{r.h1_exc:+.1%}/{r.h2_exc:+.1%} | {r.turnover:.0%} | {f12} | {mb3} | {aa} | {at} |"
        )
    path = f"{OUT}/report-multibagger-pit-{today}.md"
    open(path, "w").write("\n".join(L) + "\n")
    print(path)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--start", default="1999-01-01")
    r = sub.add_parser("run")
    r.add_argument("--start", default="2001-01-01")
    r.add_argument("--price", nargs="+", default=["adj_close", "close"])
    sub.add_parser("export-pit", help="EV-19/20: financial_facts with durations + splits")
    rp = sub.add_parser("run-pit", help="EV-19 SUE + EV-20 value/quality sleeves")
    rp.add_argument("--start", default="2005-01-01")
    rm = sub.add_parser("run-multibagger", help="PIT backtest of Practitioner & Academic SQM Multibagger screens")
    rm.add_argument("--start", default="2012-01-01")
    rm.add_argument("--universe", default="SP500")
    a = ap.parse_args()
    if a.cmd == "export":
        export(a.start)
    elif a.cmd == "export-pit":
        export_pit()
    elif a.cmd == "run-pit":
        res, tab, notes = run_pit(a.start)
        report_pit(res, tab, notes, a.start)
    elif a.cmd == "run-multibagger":
        tab, base_mb3y, is_pit = run_multibagger(a.start, a.universe)
        report_multibagger(tab, base_mb3y, is_pit, a.start, a.universe)
    else:
        res, tab = run(a.price, a.start)
        report(res, tab, a.start)


if __name__ == "__main__":
    main()
