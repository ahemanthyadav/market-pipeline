//! Rust incremental rewrite of manifests/stock-screener/scripts/stock_screener.py.
//!
//! Per active universe, per day: winsorize (1/99) -> cross-sectional percentile
//! ranks -> 5 factor scores (value, quality, growth, momentum, risk) -> weighted
//! composite -> eligibility (coverage >= 0.60 & dol_vol_20d >= p10) -> min-rank.
//! Supports FUND_SOURCE=facts|yfinance, REPRICE_VALUE=1|0, SECTOR_NEUTRAL,
//! REGIME_TILT, DRY_RUN, UNIVERSE_LIMIT.
//!
//! Pre-fetches fundamentals, metrics, annual series, financial_facts, and live-price
//! repricing scales ONCE across all active symbols (instead of 5x per universe),
//! writes `stock_scores` + `screening_runs` via atomic per-universe bulk UNNEST
//! DELETE+INSERT transactions, and logs one `job_runs` row.

use chrono::{DateTime, Datelike, Duration, NaiveDate, TimeZone, Utc};
use marketdata_rust::{peak_rss_string, pg_connect, record_job_run};
use postgres::Client;
use std::collections::{BTreeMap, HashMap};
use std::env;
use std::process;
use std::time::Instant;

const NEUTRAL: f64 = 0.5;
const FACTS_MAX_AGE_DAYS: i64 = 460;
const FLOW_METRICS: [&str; 5] = [
    "total_revenue",
    "net_income",
    "operating_income",
    "eps",
    "fcf",
];
const RATIO_METRICS: [&str; 4] = ["pe", "pb", "ev_ebitda", "market_cap"];
const FACT_SOURCES: [&str; 2] = ["edgar", "nse_cons"];

#[derive(Clone, Debug)]
struct Config {
    fund_source: String,
    reprice_value: bool,
    sector_neutral: String,
    dry_run: bool,
    limit: Option<usize>,
}

impl Config {
    fn from_env() -> Self {
        let fund_source = env::var("FUND_SOURCE")
            .unwrap_or_else(|_| "yfinance".to_string())
            .trim()
            .to_lowercase();
        let reprice_raw = env::var("REPRICE_VALUE")
            .unwrap_or_else(|_| "1".to_string())
            .trim()
            .to_lowercase();
        let reprice_value = !matches!(reprice_raw.as_str(), "0" | "false" | "no");
        let sector_neutral = env::var("SECTOR_NEUTRAL")
            .unwrap_or_else(|_| "0".to_string())
            .trim()
            .to_lowercase();
        let dry_run = env::var("DRY_RUN").unwrap_or_default().trim() == "1";
        let limit = env::var("UNIVERSE_LIMIT")
            .ok()
            .and_then(|v| v.trim().parse::<usize>().ok())
            .filter(|&v| v > 0);
        Self {
            fund_source,
            reprice_value,
            sector_neutral,
            dry_run,
            limit,
        }
    }
}

/// Linear-interpolated quantile matching `pandas.Series.quantile(q)`.
fn quantile_linear(sorted: &[f64], q: f64) -> f64 {
    let n = sorted.len();
    if n == 0 {
        return f64::NAN;
    }
    if n == 1 {
        return sorted[0];
    }
    let pos = q * ((n - 1) as f64);
    let lo = pos.floor() as usize;
    let hi = pos.ceil() as usize;
    let frac = pos - (lo as f64);
    sorted[lo] + frac * (sorted[hi] - sorted[lo])
}

/// Exact match for `stock_screener.pct_rank(s, negate)`:
/// winsorize at 1%/99%, then percentile rank in [0,1] (average ties); NaN -> 0.5.
fn pct_rank(vals: &[Option<f64>], negate: bool) -> Vec<f64> {
    let n = vals.len();
    let mut valid: Vec<(usize, f64)> = Vec::with_capacity(n);
    for (i, &opt) in vals.iter().enumerate() {
        if let Some(v) = opt {
            if v.is_finite() {
                valid.push((i, if negate { -v } else { v }));
            }
        }
    }
    if valid.len() < 3 {
        return vec![NEUTRAL; n];
    }
    let mut sorted_v: Vec<f64> = valid.iter().map(|&(_, v)| v).collect();
    sorted_v.sort_by(|a, b| a.total_cmp(b));
    let lo = quantile_linear(&sorted_v, 0.01);
    let hi = quantile_linear(&sorted_v, 0.99);

    let mut clipped: Vec<(usize, f64)> = valid
        .into_iter()
        .map(|(i, v)| (i, v.clamp(lo, hi)))
        .collect();
    clipped.sort_by(|a, b| a.1.total_cmp(&b.1));

    let m = clipped.len();
    let mut out = vec![NEUTRAL; n];
    let mut i = 0;
    while i < m {
        let mut j = i + 1;
        while j < m && clipped[j].1 == clipped[i].1 {
            j += 1;
        }
        let avg_rank = ((i + 1 + j) as f64) / 2.0;
        let pct = avg_rank / (m as f64);
        for &(orig_idx, _) in &clipped[i..j] {
            out[orig_idx] = pct;
        }
        i = j;
    }
    out
}

/// Exact match for `stock_screener.sector_pct_rank`.
fn sector_pct_rank(
    vals: &[Option<f64>],
    sectors: &[Option<String>],
    negate: bool,
    mode: &str,
) -> Vec<f64> {
    let uni = pct_rank(vals, negate);
    if matches!(mode, "0" | "false" | "none" | "") {
        return uni;
    }
    let mut sec_rank = uni.clone();
    let mut groups: HashMap<&str, Vec<usize>> = HashMap::new();
    for (i, s) in sectors.iter().enumerate() {
        if let Some(sec) = s.as_deref() {
            groups.entry(sec).or_default().push(i);
        }
    }
    for idxs in groups.values() {
        let valid_cnt = idxs
            .iter()
            .filter(|&&i| vals[i].is_some_and(f64::is_finite))
            .count();
        if valid_cnt >= 5 {
            let sub: Vec<Option<f64>> = idxs.iter().map(|&i| vals[i]).collect();
            let ranked = pct_rank(&sub, negate);
            for (&orig_i, r) in idxs.iter().zip(ranked) {
                sec_rank[orig_i] = r;
            }
        }
    }
    let mut out = Vec::with_capacity(vals.len());
    for i in 0..vals.len() {
        if vals[i].is_some_and(f64::is_finite) {
            if mode == "blend" {
                out.push(0.5 * sec_rank[i] + 0.5 * uni[i]);
            } else {
                out.push(sec_rank[i]);
            }
        } else {
            out.push(NEUTRAL);
        }
    }
    out
}

/// Exact port of `stock_screener.reprice_ratios`.
fn reprice_ratios(f: &mut HashMap<String, f64>, px_now: Option<f64>, px_snap: Option<f64>) {
    let (Some(pn), Some(ps)) = (px_now, px_snap) else {
        return;
    };
    if !pn.is_finite() || !ps.is_finite() || pn <= 0.0 || ps <= 0.0 {
        return;
    }
    let k = pn / ps;
    if !(0.2..=5.0).contains(&k) || (k - 1.0).abs() < 1e-9 {
        return;
    }
    let mcap_snap = f.get("market_cap").copied();
    if let Some(pe) = f.get_mut("pe") {
        if *pe > 0.0 {
            *pe *= k;
        }
    }
    if let Some(pb) = f.get_mut("pb") {
        if *pb > 0.0 {
            *pb *= k;
        }
    }
    if let Some(mc) = f.get_mut("market_cap") {
        if *mc > 0.0 {
            *mc *= k;
        }
    }
    if let Some(ev_ebitda) = f.get("ev_ebitda").copied() {
        if ev_ebitda > 0.0 {
            let ev_scale = if let Some(mc) = mcap_snap.filter(|&m| m > 0.0) {
                let debt = f.get("total_debt").copied().unwrap_or(0.0);
                let cash = f.get("cash_and_equivalents").copied().unwrap_or(0.0);
                let net_debt = (debt - cash).max(0.0);
                let ev_snap = mc + net_debt;
                let ev_live = mc * k + net_debt;
                if ev_snap > 0.0 && ev_live > 0.0 {
                    ev_live / ev_snap
                } else {
                    k
                }
            } else {
                k
            };
            f.insert("ev_ebitda".to_string(), ev_ebitda * ev_scale);
        }
    }
}

/// Exact port of `stock_screener.ttm_value(rows, as_of)`.
fn ttm_value(rows: &[(NaiveDate, i32, f64)], as_of: NaiveDate) -> Option<f64> {
    let a = rows
        .iter()
        .filter(|r| (350..=380).contains(&r.1))
        .max_by_key(|r| r.0)?;
    if (as_of - a.0).num_days() > FACTS_MAX_AGE_DAYS {
        return None;
    }
    let ytd: Vec<&(NaiveDate, i32, f64)> = rows
        .iter()
        .filter(|r| (80..=290).contains(&r.1) && r.0 > a.0)
        .collect();
    if ytd.is_empty() {
        return Some(a.2);
    }
    let q = *ytd.iter().max_by_key(|r| (r.0, r.1))?;

    let year_before = |r: &(NaiveDate, i32, f64)| -> Option<&(NaiveDate, i32, f64)> {
        rows.iter()
            .filter(|x| {
                (x.1 - r.1).abs() <= 10 && ((r.0 - x.0).num_days() - 365).abs() <= 20
            })
            .min_by_key(|x| ((r.0 - x.0).num_days() - 365).abs())
    };

    if ((q.0 - a.0).num_days() - i64::from(q.1)).abs() <= 20 {
        return match year_before(q) {
            Some(p) => Some(a.2 + q.2 - p.2),
            None => Some(a.2),
        };
    }

    let mut qmap: BTreeMap<NaiveDate, (NaiveDate, i32, f64)> = BTreeMap::new();
    for &r in rows {
        if (80..=100).contains(&r.1) && r.0 > a.0 {
            qmap.insert(r.0, r);
        }
    }
    let quarters: Vec<(NaiveDate, i32, f64)> = qmap.into_values().collect();
    if quarters.is_empty() {
        return Some(a.2);
    }
    let span: i64 = quarters.iter().map(|r| i64::from(r.1)).sum();
    if ((quarters.last().unwrap().0 - a.0).num_days() - span).abs() > 20 {
        return Some(a.2);
    }
    let mut prior_sum = 0.0;
    for r in &quarters {
        let Some(p) = year_before(r) else {
            return Some(a.2);
        };
        prior_sum += p.2;
    }
    let q_sum: f64 = quarters.iter().map(|r| r.2).sum();
    Some(a.2 + q_sum - prior_sum)
}

struct SharedData {
    fund: HashMap<String, HashMap<String, f64>>,
    mets: HashMap<String, HashMap<String, f64>>,
    stamps: HashMap<String, DateTime<Utc>>,
    rev: HashMap<String, Vec<(NaiveDate, f64)>>,
    eps: HashMap<String, Vec<(NaiveDate, f64)>>,
    fcf_ttm: HashMap<String, f64>,
}

fn load_shared_data(
    client: &mut Client,
    symbols: &[String],
    today: DateTime<Utc>,
    cfg: &Config,
) -> Result<SharedData, postgres::Error> {
    // 1. Latest fundamentals (one scan across all active symbols)
    let flow_slice: &[&str] = &FLOW_METRICS;
    let frows = client.query(
        "SELECT DISTINCT ON (symbol, metric) symbol, metric, value \
         FROM stock_fundamentals \
         WHERE symbol = ANY($1) AND ts <= $2 AND filing_published_at <= $2 \
           AND (metric <> ALL($3) OR source = 'yfinance') \
         ORDER BY symbol, metric, ts DESC",
        &[&symbols, &today, &flow_slice],
    )?;
    let mut fund: HashMap<String, HashMap<String, f64>> = HashMap::with_capacity(symbols.len());
    for row in frows {
        let sym: String = row.get(0);
        let metric: String = row.get(1);
        let val: Option<f64> = row.get(2);
        if let Some(v) = val.filter(|v| v.is_finite()) {
            fund.entry(sym).or_default().insert(metric, v);
        }
    }

    // 2. Live-price ratio repricing (explicit timestamp params — no interval ambiguity)
    if cfg.reprice_value {
        let ratio_slice: &[&str] = &RATIO_METRICS;
        let since45 = today - Duration::days(45);
        let since10 = today - Duration::days(10);
        let rrows = client.query(
            "SELECT r.symbol, p_now.adj_close AS px_now, p_snap.adj_close AS px_snap \
             FROM ( \
               SELECT symbol, max(ts) AS snap_ts \
               FROM stock_fundamentals \
               WHERE symbol = ANY($1) AND metric = ANY($2) \
                 AND ts >= $3 AND ts <= $4 \
                 AND filing_published_at <= $4 \
               GROUP BY symbol \
             ) r \
             LEFT JOIN LATERAL ( \
               SELECT adj_close FROM stock_prices \
               WHERE symbol = r.symbol \
                 AND ts >= $5 AND ts <= $4 \
                 AND adj_close > 0 \
               ORDER BY ts DESC LIMIT 1 \
             ) p_now ON TRUE \
             LEFT JOIN LATERAL ( \
               SELECT adj_close FROM stock_prices \
               WHERE symbol = r.symbol \
                 AND ts >= r.snap_ts - interval '10 days' AND ts <= r.snap_ts \
                 AND adj_close > 0 \
               ORDER BY ts DESC LIMIT 1 \
             ) p_snap ON TRUE",
            &[&symbols, &ratio_slice, &since45, &today, &since10],
        )?;
        for row in rrows {
            let sym: String = row.get(0);
            let pn: Option<f64> = row.get(1);
            let ps: Option<f64> = row.get(2);
            if let Some(f_map) = fund.get_mut(&sym) {
                reprice_ratios(f_map, pn, ps);
            }
        }
    }

    // 3. Latest daily metrics (bounded 30d hot path + fallback)
    let since30 = today - Duration::days(30);
    let srows = client.query(
        "SELECT DISTINCT ON (symbol) symbol, ts \
         FROM stock_metrics_daily \
         WHERE symbol = ANY($1) AND ts >= $2 \
         ORDER BY symbol, ts DESC",
        &[&symbols, &since30],
    )?;
    let mut stamps: HashMap<String, DateTime<Utc>> = HashMap::with_capacity(symbols.len());
    for row in srows {
        stamps.insert(row.get(0), row.get(1));
    }
    let missing: Vec<String> = symbols
        .iter()
        .filter(|s| !stamps.contains_key(*s))
        .cloned()
        .collect();
    if !missing.is_empty() {
        let fb = client.query(
            "SELECT DISTINCT ON (symbol) symbol, ts \
             FROM stock_metrics_daily \
             WHERE symbol = ANY($1) \
             ORDER BY symbol, ts DESC",
            &[&missing],
        )?;
        for row in fb {
            stamps.insert(row.get(0), row.get(1));
        }
    }
    let mut mets: HashMap<String, HashMap<String, f64>> = HashMap::with_capacity(stamps.len());
    if !stamps.is_empty() {
        let q_syms: Vec<&str> = stamps.keys().map(String::as_str).collect();
        let q_tss: Vec<DateTime<Utc>> = stamps.values().copied().collect();
        let min_ts = *q_tss.iter().min().unwrap();
        let max_ts = *q_tss.iter().max().unwrap();
        let mrows = client.query(
            "SELECT d.symbol, d.metric, d.value \
             FROM stock_metrics_daily d \
             JOIN unnest($1::text[], $2::timestamptz[]) AS u(symbol, ts) \
               ON d.symbol = u.symbol AND d.ts = u.ts \
             WHERE d.ts >= $3 AND d.ts <= $4",
            &[&q_syms, &q_tss, &min_ts, &max_ts],
        )?;
        for row in mrows {
            let sym: String = row.get(0);
            let metric: String = row.get(1);
            let val: Option<f64> = row.get(2);
            if let Some(v) = val.filter(|v| v.is_finite()) {
                mets.entry(sym).or_default().insert(metric, v);
            }
        }
    }

    // 4. Annual yfinance series (both total_revenue + eps in ONE query)
    let ann_metrics: [&str; 2] = ["total_revenue", "eps"];
    let ann_slice: &[&str] = &ann_metrics;
    let arows = client.query(
        "SELECT metric, symbol, ts, value FROM stock_fundamentals \
         WHERE symbol = ANY($1) AND metric = ANY($2) AND ts <= $3 \
           AND filing_published_at <= $3 AND source = 'yfinance' \
         ORDER BY symbol, ts DESC",
        &[&symbols, &ann_slice, &today],
    )?;
    let mut rev_by_y: HashMap<String, BTreeMap<i32, (DateTime<Utc>, f64)>> = HashMap::new();
    let mut eps_by_y: HashMap<String, BTreeMap<i32, (DateTime<Utc>, f64)>> = HashMap::new();
    for row in arows {
        let metric: String = row.get(0);
        let sym: String = row.get(1);
        let ts: DateTime<Utc> = row.get(2);
        let val: Option<f64> = row.get(3);
        if let Some(v) = val.filter(|v| v.is_finite()) {
            let target = if metric == "total_revenue" {
                &mut rev_by_y
            } else {
                &mut eps_by_y
            };
            let entry = target.entry(sym).or_default();
            let y = ts.year();
            match entry.get(&y) {
                Some(&(cur_ts, _)) if cur_ts >= ts => {}
                _ => {
                    entry.insert(y, (ts, v));
                }
            }
        }
    }
    let flatten_ann = |m: HashMap<String, BTreeMap<i32, (DateTime<Utc>, f64)>>| {
        let mut out = HashMap::with_capacity(m.len());
        for (sym, by_y) in m {
            let hist: Vec<(NaiveDate, f64)> = by_y
                .into_iter()
                .rev()
                .map(|(_, (ts, v))| (ts.date_naive(), v))
                .collect();
            out.insert(sym, hist);
        }
        out
    };
    let mut rev = flatten_ann(rev_by_y);
    let mut eps = flatten_ann(eps_by_y);
    let mut fcf_ttm: HashMap<String, f64> = HashMap::new();

    // 5. financial_facts overlay (EDGAR + NSE consolidated) — ONE annual query + ONE TTM query
    if cfg.fund_source == "facts" {
        let day = today.date_naive();
        let src_slice: &[&str] = &FACT_SOURCES;

        let farows = client.query(
            "SELECT DISTINCT ON (metric, symbol, period_end) metric, symbol, period_end, value \
             FROM financial_facts \
             WHERE source = ANY($1) AND symbol = ANY($2) AND metric = ANY($3) \
               AND duration_days BETWEEN 350 AND 380 AND filed <= $4 \
             ORDER BY metric, symbol, period_end, filed DESC",
            &[&src_slice, &symbols, &ann_slice, &day],
        )?;
        let mut f_rev: HashMap<String, Vec<(NaiveDate, f64)>> = HashMap::new();
        let mut f_eps: HashMap<String, Vec<(NaiveDate, f64)>> = HashMap::new();
        for row in farows {
            let metric: String = row.get(0);
            let sym: String = row.get(1);
            let end: NaiveDate = row.get(2);
            let val: f64 = row.get(3);
            if val.is_finite() {
                if metric == "total_revenue" {
                    f_rev.entry(sym).or_default().push((end, val));
                } else {
                    f_eps.entry(sym).or_default().push((end, val));
                }
            }
        }
        for (mut f_map, dst) in [(f_rev, &mut rev), (f_eps, &mut eps)] {
            for (sym, hist) in f_map.drain() {
                let mut h = hist;
                h.sort_by(|a, b| b.0.cmp(&a.0));
                if h.len() >= 2 && (day - h[0].0).num_days() <= FACTS_MAX_AGE_DAYS {
                    dst.insert(sym, h);
                }
            }
        }

        let ttm_metrics: [&str; 2] = ["ocf", "capex"];
        let ttm_slice: &[&str] = &ttm_metrics;
        let min_end = day - Duration::days(800);
        let trows = client.query(
            "SELECT DISTINCT ON (metric, symbol, period_end, duration_days) \
                    metric, symbol, period_end, duration_days, value \
             FROM financial_facts \
             WHERE source = ANY($1) AND symbol = ANY($2) AND metric = ANY($3) \
               AND filed <= $4 AND period_end > $5 \
             ORDER BY metric, symbol, period_end, duration_days, filed DESC",
            &[&src_slice, &symbols, &ttm_slice, &day, &min_end],
        )?;
        let mut ocf_raw: HashMap<String, Vec<(NaiveDate, i32, f64)>> = HashMap::new();
        let mut capex_raw: HashMap<String, Vec<(NaiveDate, i32, f64)>> = HashMap::new();
        for row in trows {
            let metric: String = row.get(0);
            let sym: String = row.get(1);
            let end: NaiveDate = row.get(2);
            let dur: i32 = row.get(3);
            let val: f64 = row.get(4);
            if val.is_finite() {
                if metric == "ocf" {
                    ocf_raw.entry(sym).or_default().push((end, dur, val));
                } else {
                    capex_raw.entry(sym).or_default().push((end, dur, val));
                }
            }
        }
        let mut ocf_map = HashMap::with_capacity(ocf_raw.len());
        for (s, r) in ocf_raw {
            if let Some(v) = ttm_value(&r, day) {
                ocf_map.insert(s, v);
            }
        }
        for (s, r) in capex_raw {
            if let Some(&o) = ocf_map.get(&s) {
                if let Some(c) = ttm_value(&r, day) {
                    fcf_ttm.insert(s, o - c);
                }
            }
        }
    }

    Ok(SharedData {
        fund,
        mets,
        stamps,
        rev,
        eps,
        fcf_ttm,
    })
}

struct StockRow {
    symbol: String,
    ts: DateTime<Utc>,
    sector: Option<String>,
    pe: Option<f64>,
    pb: Option<f64>,
    ev_ebitda: Option<f64>,
    fcf_yield: Option<f64>,
    roe: Option<f64>,
    operating_margin: Option<f64>,
    de: Option<f64>,
    rev_cagr_3y: Option<f64>,
    eps_growth_yoy: Option<f64>,
    eps_accel: Option<f64>,
    ret_6m: Option<f64>,
    ret_12m: Option<f64>,
    pos_52w: Option<f64>,
    sma200_ratio: Option<f64>,
    vol_180d: Option<f64>,
    max_dd_252d: Option<f64>,
    dol_vol_20d: Option<f64>,
}

fn score_and_write_universe(
    client: &mut Client,
    universe: &str,
    constituents: &[(String, Option<String>)],
    data: &SharedData,
    today: DateTime<Utc>,
    cfg: &Config,
) -> Result<(i32, i32, i32), postgres::Error> {
    let empty_map: HashMap<String, f64> = HashMap::new();
    let mut rows: Vec<StockRow> = Vec::with_capacity(constituents.len());

    let slice = match cfg.limit {
        Some(lim) => &constituents[..lim.min(constituents.len())],
        None => constituents,
    };

    for (sym, sector) in slice {
        let Some(&ts) = data.stamps.get(sym) else {
            continue;
        };
        let f_entry = data.fund.get(sym).unwrap_or(&empty_map);
        let m = data.mets.get(sym).unwrap_or(&empty_map);

        let mut rev_cagr = None;
        if let Some(hist) = data.rev.get(sym) {
            if hist.len() >= 2 {
                let back = 3.min(hist.len() - 1);
                let latest_v = hist[0].1;
                let old_v = hist[back].1;
                if old_v > 0.0 && latest_v > 0.0 {
                    let yrs = ((hist[0].0 - hist[back].0).num_days() as f64 / 365.25).max(1.0);
                    rev_cagr = Some((latest_v / old_v).powf(1.0 / yrs) - 1.0);
                }
            }
        }

        let mut eps_g = None;
        let mut eps_accel = None;
        if let Some(e) = data.eps.get(sym) {
            if e.len() >= 2 && e[1].1 != 0.0 {
                let g = e[0].1 / e[1].1 - 1.0;
                eps_g = Some(g);
                if e.len() >= 3 && e[2].1 != 0.0 {
                    let prior_g = e[1].1 / e[2].1 - 1.0;
                    eps_accel = Some(g - prior_g);
                }
            }
        }

        let de = match (f_entry.get("total_debt"), f_entry.get("shareholder_equity")) {
            (Some(&debt), Some(&eq)) if eq != 0.0 => Some(debt / eq),
            _ => None,
        };

        let fcf_v = data.fcf_ttm.get(sym).or_else(|| f_entry.get("fcf")).copied();
        let fcf_y = match (fcf_v, f_entry.get("market_cap")) {
            (Some(fv), Some(&mc)) if mc != 0.0 => Some(fv / mc),
            _ => None,
        };

        rows.push(StockRow {
            symbol: sym.clone(),
            ts,
            sector: sector.clone(),
            pe: f_entry.get("pe").copied(),
            pb: f_entry.get("pb").copied(),
            ev_ebitda: f_entry.get("ev_ebitda").copied(),
            fcf_yield: fcf_y,
            roe: f_entry.get("roe").copied(),
            operating_margin: f_entry.get("operating_margin").copied(),
            de,
            rev_cagr_3y: rev_cagr,
            eps_growth_yoy: eps_g,
            eps_accel,
            ret_6m: m.get("ret_6m").copied(),
            ret_12m: m.get("ret_12m").copied(),
            pos_52w: m.get("pos_52w").copied(),
            sma200_ratio: m.get("sma200_ratio").copied(),
            vol_180d: m.get("vol_180d").copied(),
            max_dd_252d: m.get("max_dd_252d").copied(),
            dol_vol_20d: m.get("dol_vol_20d").copied(),
        });
    }

    if rows.is_empty() {
        println!("WARN {universe}: no rows");
        return Ok((0, 0, 0));
    }

    let n = rows.len();
    let sectors: Vec<Option<String>> = rows.iter().map(|r| r.sector.clone()).collect();
    let rank_col = |vals: Vec<Option<f64>>, neg: bool| -> Vec<f64> {
        sector_pct_rank(&vals, &sectors, neg, &cfg.sector_neutral)
    };

    let p_pe = rank_col(rows.iter().map(|r| r.pe).collect(), true);
    let p_pb = rank_col(rows.iter().map(|r| r.pb).collect(), true);
    let p_ev = rank_col(rows.iter().map(|r| r.ev_ebitda).collect(), true);
    let p_fcf = rank_col(rows.iter().map(|r| r.fcf_yield).collect(), false);
    let p_roe = rank_col(rows.iter().map(|r| r.roe).collect(), false);
    let p_om = rank_col(rows.iter().map(|r| r.operating_margin).collect(), false);
    let p_de = rank_col(rows.iter().map(|r| r.de).collect(), true);
    let p_rev = rank_col(rows.iter().map(|r| r.rev_cagr_3y).collect(), false);
    let p_epsg = rank_col(rows.iter().map(|r| r.eps_growth_yoy).collect(), false);
    let p_epsa = rank_col(rows.iter().map(|r| r.eps_accel).collect(), false);
    let p_r6 = rank_col(rows.iter().map(|r| r.ret_6m).collect(), false);
    let p_r12 = rank_col(rows.iter().map(|r| r.ret_12m).collect(), false);
    let p_pos = rank_col(rows.iter().map(|r| r.pos_52w).collect(), false);
    let p_sma = rank_col(rows.iter().map(|r| r.sma200_ratio).collect(), false);
    let p_vol = rank_col(rows.iter().map(|r| r.vol_180d).collect(), true);
    let p_dd = rank_col(rows.iter().map(|r| r.max_dd_252d).collect(), true);

    let mut value_s = Vec::with_capacity(n);
    let mut quality_s = Vec::with_capacity(n);
    let mut growth_s = Vec::with_capacity(n);
    let mut momentum_s = Vec::with_capacity(n);
    let mut risk_s = Vec::with_capacity(n);
    let mut composite = Vec::with_capacity(n);
    let mut coverage = Vec::with_capacity(n);

    for i in 0..n {
        let v = (p_pe[i] + p_pb[i] + p_ev[i] + p_fcf[i]) / 4.0;
        let q = (p_roe[i] + p_om[i] + p_de[i]) / 3.0;
        let g = 0.45 * p_rev[i] + 0.35 * p_epsg[i] + 0.20 * p_epsa[i];
        let m = (p_r6[i] + p_r12[i] + p_pos[i] + p_sma[i]) / 4.0;
        let k = (p_vol[i] + p_dd[i]) / 2.0;
        let c = (0.25 * v + 0.25 * q + 0.20 * g + 0.20 * m + 0.10 * k) * 100.0;
        value_s.push(v);
        quality_s.push(q);
        growth_s.push(g);
        momentum_s.push(m);
        risk_s.push(k);
        composite.push(c);

        let r = &rows[i];
        let present = [
            r.pe,
            r.pb,
            r.ev_ebitda,
            r.fcf_yield,
            r.roe,
            r.operating_margin,
            r.de,
            r.rev_cagr_3y,
            r.eps_growth_yoy,
            r.ret_6m,
            r.ret_12m,
            r.pos_52w,
            r.sma200_ratio,
            r.vol_180d,
            r.max_dd_252d,
        ]
        .iter()
        .filter(|x| x.is_some_and(f64::is_finite))
        .count();
        coverage.push(present as f64 / 15.0);
    }

    let mut dvols: Vec<f64> = rows
        .iter()
        .filter_map(|r| r.dol_vol_20d.filter(|v| v.is_finite()))
        .collect();
    dvols.sort_by(|a, b| a.total_cmp(b));
    let liq_floor = if dvols.is_empty() {
        0.0
    } else {
        quantile_linear(&dvols, 0.10)
    };

    let eligible: Vec<bool> = (0..n)
        .map(|i| coverage[i] >= 0.60 && rows[i].dol_vol_20d.unwrap_or(0.0) >= liq_floor)
        .collect();

    let mut el_order: Vec<(usize, f64)> = (0..n)
        .filter(|&i| eligible[i])
        .map(|i| (i, composite[i]))
        .collect();
    el_order.sort_by(|a, b| b.1.total_cmp(&a.1));

    let mut ranks: Vec<Option<i32>> = vec![None; n];
    let mut idx = 0;
    while idx < el_order.len() {
        let mut j = idx + 1;
        while j < el_order.len() && el_order[j].1 == el_order[idx].1 {
            j += 1;
        }
        let r_val = (idx + 1) as i32;
        for &(orig_i, _) in &el_order[idx..j] {
            ranks[orig_i] = Some(r_val);
        }
        idx = j;
    }

    let n_scored = n as i32;
    let n_eligible = el_order.len() as i32;
    let n_short = ranks.iter().filter(|r| r.is_some_and(|v| v <= 25)).count() as i32;

    if cfg.dry_run {
        for &(i, c) in el_order.iter().take(50) {
            println!(
                "TOP {} {universe} {} {} {:.2}",
                cfg.fund_source,
                ranks[i].unwrap(),
                rows[i].symbol,
                c
            );
        }
        println!("{universe}: DRY-RUN scored={n_scored} eligible={n_eligible}");
        return Ok((n_scored, n_eligible, n_short));
    }

    let b_syms: Vec<&str> = rows.iter().map(|r| r.symbol.as_str()).collect();
    let b_tss: Vec<DateTime<Utc>> = rows.iter().map(|r| r.ts).collect();
    let b_unis: Vec<&str> = vec![universe; n];
    let min_ts = *b_tss.iter().min().unwrap();
    let max_ts = *b_tss.iter().max().unwrap();

    let mut tx = client.transaction()?;
    tx.execute(
        "DELETE FROM stock_scores d \
         USING unnest($1::text[], $2::timestamptz[]) AS u(symbol, ts) \
         WHERE d.ts >= $3 AND d.ts <= $4 \
           AND d.symbol = u.symbol AND d.ts = u.ts",
        &[&b_syms, &b_tss, &min_ts, &max_ts],
    )?;
    tx.execute(
        "INSERT INTO stock_scores \
         (symbol, ts, universe, value_score, quality_score, growth_score, \
          momentum_score, risk_score, composite, rank, coverage, eligible) \
         SELECT * FROM unnest(\
           $1::text[], $2::timestamptz[], $3::text[], \
           $4::float8[], $5::float8[], $6::float8[], $7::float8[], $8::float8[], \
           $9::float8[], $10::int4[], $11::float8[], $12::bool[])",
        &[
            &b_syms,
            &b_tss,
            &b_unis,
            &value_s,
            &quality_s,
            &growth_s,
            &momentum_s,
            &risk_s,
            &composite,
            &ranks,
            &coverage,
            &eligible,
        ],
    )?;
    tx.execute(
        "DELETE FROM screening_runs WHERE ts = $1 AND universe = $2",
        &[&today, &universe],
    )?;
    tx.execute(
        "INSERT INTO screening_runs (ts, universe, n_scored, n_eligible, n_shortlisted, params_hash) \
         VALUES ($1, $2, $3, $4, $5, $6)",
        &[
            &today,
            &universe,
            &n_scored,
            &n_eligible,
            &n_short,
            &"v1-balanced-25/25-20-20-10",
        ],
    )?;
    tx.commit()?;

    let cmin = composite.iter().copied().fold(f64::INFINITY, f64::min);
    let cmax = composite.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    println!(
        "{universe}: scored={n_scored} eligible={n_eligible} shortlist={n_short} composite[min/max]={cmin:.1}/{cmax:.1}"
    );
    Ok((n_scored, n_eligible, n_short))
}

fn run_db() -> Result<i64, String> {
    let t0 = Instant::now();
    let started = Utc::now();
    let cfg = Config::from_env();
    let today = Utc
        .from_utc_datetime(&started.date_naive().and_hms_opt(0, 0, 0).unwrap());

    let mut client = pg_connect()?;
    let crows = client
        .query(
            "SELECT universe, symbol, sector FROM universe_constituents \
             WHERE active ORDER BY universe, symbol",
            &[],
        )
        .map_err(|e| format!("query constituents: {e:?}"))?;

    let mut by_uni: BTreeMap<String, Vec<(String, Option<String>)>> = BTreeMap::new();
    let mut unique_syms: BTreeMap<String, ()> = BTreeMap::new();
    for row in crows {
        let uni: String = row.get(0);
        let sym: String = row.get(1);
        let sec: Option<String> = row.get(2);
        unique_syms.insert(sym.clone(), ());
        by_uni.entry(uni).or_default().push((sym, sec));
    }
    let all_symbols: Vec<String> = unique_syms.into_keys().collect();
    if all_symbols.is_empty() {
        return Err("no active constituents".to_string());
    }

    let data = load_shared_data(&mut client, &all_symbols, today, &cfg)
        .map_err(|e| format!("load_shared_data: {e:?}"))?;

    let mut tot_scored = 0i64;
    let mut tot_elig = 0i64;
    let mut tot_short = 0i64;

    for (uni, consts) in &by_uni {
        let res = match score_and_write_universe(&mut client, uni, consts, &data, today, &cfg) {
            Ok(r) => r,
            Err(e) => {
                eprintln!("WARN {uni} write error ({e:?}); reconnecting, retrying leg once");
                client = pg_connect()?;
                score_and_write_universe(&mut client, uni, consts, &data, today, &cfg)
                    .map_err(|e2| format!("{uni} retry failed: {e2:?}"))?
            }
        };
        tot_scored += i64::from(res.0);
        tot_elig += i64::from(res.1);
        tot_short += i64::from(res.2);
    }

    let wall_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let rss_s = peak_rss_string();
    println!(
        "SCREENER-OK scored={tot_scored} eligible={tot_elig} shortlisted={tot_short} fund_source={} reprice={}{} wall_ms={wall_ms:.1} peak_rss={rss_s}",
        cfg.fund_source,
        if cfg.reprice_value { "1" } else { "0" },
        if cfg.dry_run { " dry_run" } else { "" }
    );

    if !cfg.dry_run {
        let status = if tot_scored > 0 { "ok" } else { "fail" };
        let err = if tot_scored > 0 {
            None
        } else {
            Some("zero symbols scored")
        };
        record_job_run(&mut client, "stock-screener", started, status, tot_scored, err);
    }
    if tot_scored == 0 {
        return Err("zero symbols scored".to_string());
    }
    Ok(tot_scored)
}

fn main() {
    if let Err(e) = run_db() {
        eprintln!("ERROR: {e}");
        process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pct_rank_handles_ties_and_negate() {
        let v = vec![Some(10.0), Some(20.0), Some(20.0), Some(30.0), None];
        let r = pct_rank(&v, false);
        assert!((r[0] - 0.25).abs() < 1e-12);
        assert!((r[1] - 0.625).abs() < 1e-12);
        assert!((r[2] - 0.625).abs() < 1e-12);
        assert!((r[3] - 1.0).abs() < 1e-12);
        assert!((r[4] - 0.5).abs() < 1e-12);
    }

    #[test]
    fn reprice_ratios_scales_ev_with_fixed_net_debt() {
        let mut f = HashMap::new();
        f.insert("pe".to_string(), 20.0);
        f.insert("pb".to_string(), 4.0);
        f.insert("market_cap".to_string(), 100.0);
        f.insert("total_debt".to_string(), 60.0);
        f.insert("cash_and_equivalents".to_string(), 10.0);
        f.insert("ev_ebitda".to_string(), 15.0);
        reprice_ratios(&mut f, Some(120.0), Some(100.0));
        assert!((f["pe"] - 24.0).abs() < 1e-12);
        assert!((f["pb"] - 4.8).abs() < 1e-12);
        assert!((f["market_cap"] - 120.0).abs() < 1e-12);
        assert!((f["ev_ebitda"] - 17.0).abs() < 1e-12);
    }

    #[test]
    fn ttm_value_combines_annual_plus_ytd_minus_prior() {
        let d = |y, m, day| NaiveDate::from_ymd_opt(y, m, day).unwrap();
        let rows = vec![
            (d(2025, 12, 31), 365, 100.0),
            (d(2025, 6, 30), 181, 40.0),
            (d(2026, 6, 30), 181, 55.0),
        ];
        let v = ttm_value(&rows, d(2026, 8, 1)).unwrap();
        assert!((v - 115.0).abs() < 1e-12);
    }
}
