//! Rust incremental rewrite of ops-tools/ml3.py + manifests/ml/ml3_volatility.py.
//!
//! Computes daily EWMA (lambda=0.94), variance-targeted GARCH(1,1), and
//! variance-targeted GJR-GARCH(1,1) volatility forecasts across all active symbols
//! in `stock_prices`, writing idempotently to `app.vol_forecasts` + `job_runs`.
//!
//! Modes:
//!   ml3-volatility [run] [--days 252] [--horizon 1] [--models ewma,garch,gjr_garch]
//!                        [--symbols A,B]
//!   ml3-volatility --csv FILE [--horizon 1] [--models ewma,garch,gjr_garch]
//!                        -> reads `symbol,ts,close` CSV, prints JSON for parity & bench.

use chrono::{DateTime, Duration, NaiveDate, TimeZone, Utc};
use marketdata_rust::{peak_rss_string, pg_connect, record_job_run};
use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::env;
use std::f64::consts::PI;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::process;
use std::time::Instant;

const EWMA_LAMBDA: f64 = 0.94;
const MIN_OBS: usize = 50;
const PENALTY: f64 = 1e10;

#[derive(Clone, Debug)]
struct ForecastRow {
    symbol: String,
    ts: DateTime<Utc>,
    model: &'static str,
    horizon: i32,
    forecast: f64,
}

/// Population variance (ddof = 0), matching `numpy.var(r)`.
#[inline]
fn pop_var(r: &[f64]) -> f64 {
    let n = r.len() as f64;
    if n == 0.0 {
        return 0.0;
    }
    let mean = r.iter().sum::<f64>() / n;
    r.iter().map(|&x| (x - mean) * (x - mean)).sum::<f64>() / n
}

/// Exact match for `ml3_volatility.ewma_forecast` (RiskMetrics lambda = 0.94).
fn ewma_one(r: &[f64], lambda: f64, horizon: i32) -> Option<f64> {
    if r.is_empty() {
        return None;
    }
    let mut var = r[0] * r[0];
    for &prev_r in &r[..r.len() - 1] {
        var = lambda * var + (1.0 - lambda) * prev_r * prev_r;
    }
    let last_r = *r.last().unwrap();
    let var_next = lambda * var + (1.0 - lambda) * last_r * last_r;
    let fc = var_next.sqrt() * (horizon as f64).sqrt();
    if fc.is_finite() {
        Some(fc)
    } else {
        None
    }
}

/// Exact match for `ml3_volatility.horizon_vol`.
fn horizon_vol(var_next: f64, omega: f64, persistence: f64, horizon: i32) -> f64 {
    let h = horizon.max(1) as usize;
    if persistence >= 1.0 {
        return (var_next.max(0.0) * (h as f64)).sqrt();
    }
    let vbar = omega / (1.0 - persistence);
    let mut total = 0.0;
    let mut pk = 1.0;
    for _ in 0..h {
        total += vbar + pk * (var_next - vbar);
        pk *= persistence;
    }
    total.max(0.0).sqrt()
}

/// Combined negative log-likelihood AND one-step-ahead `var_next` (zero heap allocation).
/// Matches `ml3_volatility._nll` + `cond_var` identically.
#[inline]
fn nll_and_next(r: &[f64], v0: f64, omega: f64, alpha: f64, gamma: f64, beta: f64) -> (f64, f64) {
    if omega <= 0.0
        || alpha < 0.0
        || gamma < 0.0
        || beta < 0.0
        || alpha + 0.5 * gamma + beta >= 1.0
    {
        return (PENALTY, f64::NAN);
    }
    let two_pi = 2.0 * PI;
    let mut prev = v0;
    let mut nll = 0.0;
    for &rt in r {
        if !prev.is_finite() || prev <= 0.0 {
            return (PENALTY, f64::NAN);
        }
        let r2 = rt * rt;
        nll += (two_pi * prev).ln() + r2 / prev;
        let coeff = if rt < 0.0 { alpha + gamma } else { alpha };
        prev = omega + coeff * r2 + beta * prev;
    }
    (0.5 * nll, prev)
}

/// Exact line-for-line port of `scipy.optimize._optimize._minimize_neldermead`
/// (standard coefficients rho=1, chi=2, psi=0.5, sigma=0.5; maxiter=2000;
/// xatol=1e-4; fatol=1e-4).
fn nelder_mead<const D: usize, F>(x0: [f64; D], mut f: F) -> ([f64; D], f64)
where
    F: FnMut([f64; D]) -> f64,
{
    const RHO: f64 = 1.0;
    const CHI: f64 = 2.0;
    const PSI: f64 = 0.5;
    const SIGMA: f64 = 0.5;
    const NONZDELT: f64 = 0.05;
    const ZDELT: f64 = 0.00025;
    const MAXITER: usize = 2000;
    const XATOL: f64 = 1e-4;
    const FATOL: f64 = 1e-4;

    let n = D;
    let mut sim: Vec<[f64; D]> = Vec::with_capacity(n + 1);
    sim.push(x0);
    for k in 0..n {
        let mut y = x0;
        y[k] = if y[k] != 0.0 {
            (1.0 + NONZDELT) * y[k]
        } else {
            ZDELT
        };
        sim.push(y);
    }
    let mut fsim: Vec<f64> = sim.iter().map(|&p| f(p)).collect();

    let sort_simplex = |sim: &mut Vec<[f64; D]>, fsim: &mut Vec<f64>| {
        let mut order: Vec<usize> = (0..=n).collect();
        order.sort_by(|&a, &b| fsim[a].total_cmp(&fsim[b]));
        let new_sim: Vec<[f64; D]> = order.iter().map(|&i| sim[i]).collect();
        let new_f: Vec<f64> = order.iter().map(|&i| fsim[i]).collect();
        *sim = new_sim;
        *fsim = new_f;
    };

    sort_simplex(&mut sim, &mut fsim);

    for _ in 0..MAXITER {
        let mut max_dx = 0.0_f64;
        let mut max_df = 0.0_f64;
        for i in 1..=n {
            for j in 0..n {
                let d = (sim[i][j] - sim[0][j]).abs();
                if d > max_dx {
                    max_dx = d;
                }
            }
            let df = (fsim[i] - fsim[0]).abs();
            if df > max_df {
                max_df = df;
            }
        }
        if max_dx <= XATOL && max_df <= FATOL {
            break;
        }

        let mut xbar = [0.0_f64; D];
        for v in &sim[..n] {
            for j in 0..n {
                xbar[j] += v[j];
            }
        }
        for v in &mut xbar {
            *v /= n as f64;
        }

        let mut xr = [0.0_f64; D];
        for j in 0..n {
            xr[j] = (1.0 + RHO) * xbar[j] - RHO * sim[n][j];
        }
        let fxr = f(xr);
        let mut doshrink = false;

        if fxr < fsim[0] {
            let mut xe = [0.0_f64; D];
            for j in 0..n {
                xe[j] = (1.0 + RHO * CHI) * xbar[j] - RHO * CHI * sim[n][j];
            }
            let fxe = f(xe);
            if fxe < fxr {
                sim[n] = xe;
                fsim[n] = fxe;
            } else {
                sim[n] = xr;
                fsim[n] = fxr;
            }
        } else if fxr < fsim[n - 1] {
            sim[n] = xr;
            fsim[n] = fxr;
        } else {
            if fxr < fsim[n] {
                let mut xc = [0.0_f64; D];
                for j in 0..n {
                    xc[j] = (1.0 + PSI * RHO) * xbar[j] - PSI * RHO * sim[n][j];
                }
                let fxc = f(xc);
                if fxc <= fxr {
                    sim[n] = xc;
                    fsim[n] = fxc;
                } else {
                    doshrink = true;
                }
            } else {
                let mut xcc = [0.0_f64; D];
                for j in 0..n {
                    xcc[j] = (1.0 - PSI) * xbar[j] + PSI * sim[n][j];
                }
                let fxcc = f(xcc);
                if fxcc < fsim[n] {
                    sim[n] = xcc;
                    fsim[n] = fxcc;
                } else {
                    doshrink = true;
                }
            }
            if doshrink {
                for j in 1..=n {
                    for k in 0..n {
                        sim[j][k] = sim[0][k] + SIGMA * (sim[j][k] - sim[0][k]);
                    }
                    fsim[j] = f(sim[j]);
                }
            }
        }
        sort_simplex(&mut sim, &mut fsim);
    }

    (sim[0], fsim[0])
}

/// Variance-targeted MLE of (omega, alpha, gamma, beta); returns forecast vol for `horizon`.
fn fit_garch_forecast(r: &[f64], gjr: bool, horizon: i32) -> Option<f64> {
    if r.len() < MIN_OBS {
        return None;
    }
    let v = pop_var(r);
    if !(v > 0.0) || !v.is_finite() {
        return None;
    }
    let (omega, alpha, gamma, beta, fun) = if gjr {
        let (p, fun) = nelder_mead([0.05, 0.10, 0.85], |p| {
            let (a, g, b) = (p[0], p[1], p[2]);
            let om = v * (1.0 - a - 0.5 * g - b);
            nll_and_next(r, v, om, a, g, b).0
        });
        let om = v * (1.0 - p[0] - 0.5 * p[1] - p[2]);
        (om, p[0], p[1], p[2], fun)
    } else {
        let (p, fun) = nelder_mead([0.10, 0.85], |p| {
            let (a, b) = (p[0], p[1]);
            let om = v * (1.0 - a - b);
            nll_and_next(r, v, om, a, 0.0, b).0
        });
        let om = v * (1.0 - p[0] - p[1]);
        (om, p[0], 0.0, p[1], fun)
    };
    if !fun.is_finite() || fun >= 1e9 {
        return None;
    }
    let (_, var_next) = nll_and_next(r, v, omega, alpha, gamma, beta);
    if !var_next.is_finite() {
        return None;
    }
    let fc = horizon_vol(var_next, omega, alpha + 0.5 * gamma + beta, horizon);
    if fc.is_finite() {
        Some(fc)
    } else {
        None
    }
}

/// Compute all requested models across `series` in parallel across available CPU cores.
fn compute_all(
    series: &[(String, DateTime<Utc>, Vec<f64>)],
    models: &[&'static str],
    horizon: i32,
) -> (Vec<ForecastRow>, BTreeMap<&'static str, (usize, usize)>) {
    let threads = std::thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(1)
        .min(series.len().max(1));
    let chunk_size = series.len().div_ceil(threads);

    let per_thread: Vec<(Vec<ForecastRow>, BTreeMap<&'static str, (usize, usize)>)> =
        std::thread::scope(|s| {
            let mut handles = Vec::with_capacity(threads);
            for chunk in series.chunks(chunk_size) {
                handles.push(s.spawn(move || {
                    let mut rows = Vec::with_capacity(chunk.len() * models.len());
                    let mut stats: BTreeMap<&'static str, (usize, usize)> = BTreeMap::new();
                    for (sym, ts, rets) in chunk {
                        for &m in models {
                            let fc = match m {
                                "ewma" => ewma_one(rets, EWMA_LAMBDA, horizon),
                                "garch" => fit_garch_forecast(rets, false, horizon),
                                "gjr_garch" => fit_garch_forecast(rets, true, horizon),
                                _ => None,
                            };
                            let entry = stats.entry(m).or_insert((0, 0));
                            if let Some(val) = fc {
                                entry.0 += 1;
                                rows.push(ForecastRow {
                                    symbol: sym.clone(),
                                    ts: *ts,
                                    model: m,
                                    horizon,
                                    forecast: val,
                                });
                            } else {
                                entry.1 += 1;
                            }
                        }
                    }
                    (rows, stats)
                }));
            }
            handles.into_iter().map(|h| h.join().unwrap()).collect()
        });

    let mut all_rows = Vec::with_capacity(series.len() * models.len());
    let mut totals: BTreeMap<&'static str, (usize, usize)> = BTreeMap::new();
    for (mut rows, stats) in per_thread {
        all_rows.append(&mut rows);
        for (m, (ok, skip)) in stats {
            let e = totals.entry(m).or_insert((0, 0));
            e.0 += ok;
            e.1 += skip;
        }
    }
    (all_rows, totals)
}

fn parse_models(spec: &str) -> Result<Vec<&'static str>, String> {
    let mut out = Vec::new();
    for raw in spec.split(',') {
        match raw.trim() {
            "ewma" => out.push("ewma"),
            "garch" => out.push("garch"),
            "gjr_garch" => out.push("gjr_garch"),
            "" => {}
            other => return Err(format!("unknown model: {other}")),
        }
    }
    if out.is_empty() {
        return Err("no models selected".to_string());
    }
    Ok(out)
}

fn closes_to_returns(pairs: &[(DateTime<Utc>, f64)]) -> Option<(DateTime<Utc>, Vec<f64>)> {
    if pairs.len() < 2 {
        return None;
    }
    let mut rets = Vec::with_capacity(pairs.len() - 1);
    let mut last_ts = pairs[0].0;
    for w in pairs.windows(2) {
        let (p0, p1) = (w[0].1, w[1].1);
        if p0.is_finite() && p1.is_finite() && p0 != 0.0 {
            let r = p1 / p0 - 1.0;
            if r.is_finite() {
                rets.push(r);
                last_ts = w[1].0;
            }
        }
    }
    if rets.is_empty() {
        None
    } else {
        Some((last_ts, rets))
    }
}

fn run_csv(path: &str, models: &[&'static str], horizon: i32) -> Result<(), String> {
    let file = File::open(path).map_err(|e| format!("open {path}: {e}"))?;
    let reader = BufReader::new(file);
    let mut raw: BTreeMap<String, Vec<(DateTime<Utc>, f64)>> = BTreeMap::new();
    let epoch = Utc.timestamp_opt(0, 0).unwrap();
    for (idx, line) in reader.lines().enumerate() {
        let line = line.map_err(|e| format!("line {idx}: {e}"))?;
        if idx == 0 && line.starts_with("symbol,") {
            continue;
        }
        let mut parts = line.split(',');
        let (Some(sym), Some(ts_s), Some(px_s)) = (parts.next(), parts.next(), parts.next()) else {
            continue;
        };
        let Ok(px) = px_s.trim().parse::<f64>() else {
            continue;
        };
        let ts = NaiveDate::parse_from_str(ts_s.trim().get(0..10).unwrap_or(""), "%Y-%m-%d")
            .ok()
            .and_then(|d| d.and_hms_opt(0, 0, 0))
            .map(|dt| Utc.from_utc_datetime(&dt))
            .unwrap_or(epoch);
        raw.entry(sym.to_string()).or_default().push((ts, px));
    }
    let series: Vec<(String, DateTime<Utc>, Vec<f64>)> = raw
        .into_iter()
        .filter_map(|(sym, pairs)| {
            let (ts, rets) = closes_to_returns(&pairs)?;
            Some((sym, ts, rets))
        })
        .collect();
    let (rows, _) = compute_all(&series, models, horizon);
    let mut root = Map::new();
    for r in rows {
        let entry = root
            .entry(r.symbol)
            .or_insert_with(|| Value::Object(Map::new()));
        if let Value::Object(map) = entry {
            map.insert(r.model.to_string(), Value::from(r.forecast));
        }
    }
    println!("{}", Value::Object(root));
    Ok(())
}

fn run_db(
    symbols_arg: Option<String>,
    days: i64,
    horizon: i32,
    models: &[&'static str],
) -> Result<i64, String> {
    let t0 = Instant::now();
    let started = Utc::now();
    let mut client = pg_connect()?;

    let symbols: Vec<String> = match symbols_arg {
        Some(s) => s
            .split(',')
            .map(|x| x.trim().to_string())
            .filter(|x| !x.is_empty())
            .collect(),
        None => {
            let since14 = started - Duration::days(14);
            let rows = client
                .query(
                    "SELECT DISTINCT symbol FROM stock_prices \
                     WHERE ts >= $1 ORDER BY symbol",
                    &[&since14],
                )
                .map_err(|e| format!("query active symbols: {e}"))?;
            rows.into_iter().map(|r| r.get(0)).collect()
        }
    };

    if symbols.is_empty() {
        println!("ML-3: no active symbols");
        record_job_run(&mut client, "ml3-volatility", started, "ok", 0, None);
        return Ok(0);
    }

    let since = started - Duration::days(days);
    let mut raw: BTreeMap<String, Vec<(DateTime<Utc>, f64)>> = BTreeMap::new();
    // Chunked bounded reads (500 symbols/chunk) keep memory & DB statement size small
    for chunk in symbols.chunks(500) {
        let rows = client
            .query(
                "SELECT symbol, (ts AT TIME ZONE 'UTC')::date AS d, COALESCE(adj_close, close) AS px \
                 FROM stock_prices \
                 WHERE symbol = ANY($1) AND ts >= $2 \
                 ORDER BY symbol, ts",
                &[&chunk, &since],
            )
            .map_err(|e| format!("query prices: {e}"))?;
        for row in rows {
            let sym: String = row.get(0);
            let d: NaiveDate = row.get(1);
            let px: Option<f64> = row.get(2);
            if let Some(p) = px {
                if p.is_finite() {
                    let ts = Utc.from_utc_datetime(&d.and_hms_opt(0, 0, 0).unwrap());
                    raw.entry(sym).or_default().push((ts, p));
                }
            }
        }
    }

    let series: Vec<(String, DateTime<Utc>, Vec<f64>)> = raw
        .into_iter()
        .filter_map(|(sym, pairs)| {
            let (ts, rets) = closes_to_returns(&pairs)?;
            Some((sym, ts, rets))
        })
        .collect();

    if series.is_empty() {
        println!("ML-3: no return data");
        record_job_run(&mut client, "ml3-volatility", started, "ok", 0, None);
        return Ok(0);
    }

    let (rows, stats) = compute_all(&series, models, horizon);
    for m in models {
        let (ok, skip) = stats.get(m).copied().unwrap_or((0, 0));
        println!("ML-3: {m} — {ok} forecasts computed, {skip} skipped");
    }

    let mut written: i64 = 0;
    let mut tx = client.transaction().map_err(|e| format!("begin tx: {e}"))?;
    for chunk in rows.chunks(2000) {
        let syms: Vec<&str> = chunk.iter().map(|r| r.symbol.as_str()).collect();
        let tss: Vec<DateTime<Utc>> = chunk.iter().map(|r| r.ts).collect();
        let mods: Vec<&str> = chunk.iter().map(|r| r.model).collect();
        let hors: Vec<i32> = chunk.iter().map(|r| r.horizon).collect();
        let fcs: Vec<f64> = chunk.iter().map(|r| r.forecast).collect();
        let n = tx
            .execute(
                "INSERT INTO app.vol_forecasts (symbol, ts, model, horizon, forecast) \
                 SELECT * FROM unnest($1::text[], $2::timestamptz[], $3::text[], $4::int4[], $5::float8[]) \
                 ON CONFLICT (symbol, ts, model, horizon) DO UPDATE SET forecast = EXCLUDED.forecast",
                &[&syms, &tss, &mods, &hors, &fcs],
            )
            .map_err(|e| format!("upsert vol_forecasts: {e}"))?;
        written += n as i64;
    }
    tx.commit().map_err(|e| format!("commit: {e}"))?;

    let wall_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let rss_s = peak_rss_string();
    println!(
        "ML3-OK symbols={} written={written} wall_ms={wall_ms:.1} peak_rss={rss_s}",
        series.len()
    );
    let status = if written > 0 { "ok" } else { "fail" };
    let err = if written > 0 {
        None
    } else {
        Some("zero forecasts written")
    };
    record_job_run(&mut client, "ml3-volatility", started, status, written, err);
    if written == 0 {
        return Err("zero forecasts written".to_string());
    }
    Ok(written)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let mut csv_path: Option<String> = None;
    let mut symbols: Option<String> = None;
    let mut days: i64 = 252;
    let mut horizon: i32 = 1;
    let mut models_s = "ewma,garch,gjr_garch".to_string();

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "run" => i += 1,
            "--csv" if i + 1 < args.len() => {
                csv_path = Some(args[i + 1].clone());
                i += 2;
            }
            "--symbols" if i + 1 < args.len() => {
                symbols = Some(args[i + 1].clone());
                i += 2;
            }
            "--days" if i + 1 < args.len() => {
                days = args[i + 1].parse().unwrap_or(252);
                i += 2;
            }
            "--horizon" if i + 1 < args.len() => {
                horizon = args[i + 1].parse().unwrap_or(1);
                i += 2;
            }
            "--models" if i + 1 < args.len() => {
                models_s = args[i + 1].clone();
                i += 2;
            }
            other => {
                eprintln!("unknown argument: {other}");
                process::exit(2);
            }
        }
    }

    let models = match parse_models(&models_s) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("ERROR: {e}");
            process::exit(2);
        }
    };

    let res = if let Some(path) = csv_path {
        run_csv(&path, &models, horizon)
    } else {
        run_db(symbols, days, horizon, &models).map(|_| ())
    };
    if let Err(e) = res {
        eprintln!("ERROR: {e}");
        process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn synthetic_returns(n: usize) -> Vec<f64> {
        // Deterministic LCG + Box-Muller-like pseudo-returns (~2% daily vol with clustering)
        let mut x: u64 = 42;
        let mut out = Vec::with_capacity(n);
        let mut vol = 0.015_f64;
        for _ in 0..n {
            x = x.wrapping_mul(6364136223846793005).wrapping_add(1);
            let u1 = ((x >> 11) as f64) / ((1u64 << 53) as f64);
            let z = (u1 - 0.5) * 3.464101615;
            let r = z * vol;
            vol = (0.00001 + 0.08 * r * r + 0.88 * vol * vol).sqrt();
            out.push(r);
        }
        out
    }

    #[test]
    fn ewma_matches_closed_form() {
        let r = vec![0.01, -0.02, 0.015, -0.005];
        let v0 = 0.01_f64 * 0.01;
        let v1 = 0.94 * v0 + 0.06 * (0.01 * 0.01);
        let v2 = 0.94 * v1 + 0.06 * (0.02 * 0.02);
        let v3 = 0.94 * v2 + 0.06 * (0.015 * 0.015);
        let v_next = 0.94 * v3 + 0.06 * (0.005 * 0.005);
        let got = ewma_one(&r, 0.94, 1).unwrap();
        assert!((got - v_next.sqrt()).abs() < 1e-15);
    }

    #[test]
    fn garch_and_gjr_fit_converge_and_stay_positive() {
        let r = synthetic_returns(240);
        let ew = ewma_one(&r, 0.94, 1).unwrap();
        let g = fit_garch_forecast(&r, false, 1).unwrap();
        let gjr = fit_garch_forecast(&r, true, 1).unwrap();
        assert!(ew > 0.0 && ew < 0.2);
        assert!(g > 0.0 && g < 0.2);
        assert!(gjr > 0.0 && gjr < 0.2);
        // Short history (< 50) must return None
        assert!(fit_garch_forecast(&r[..49], false, 1).is_none());
    }

    #[test]
    fn horizon_vol_scales_ewma_like_when_persistent() {
        let h1 = horizon_vol(0.0004, 0.00001, 0.975, 1);
        let h5 = horizon_vol(0.0004, 0.00001, 0.975, 5);
        assert!((h1 - 0.02).abs() < 1e-15);
        assert!((h5 - 0.02 * 5.0_f64.sqrt()).abs() < 1e-12);
    }
}
