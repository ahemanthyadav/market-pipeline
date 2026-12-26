//! Rust incremental rewrite of manifests/ingestion/ta/ta-compute.py.
//!
//! Computes the exact 9 indicators over `index_prices` closes (matching pandas
//! `ewm(adjust=False)` and `rolling(n).std(ddof=1)` to floating-point parity):
//!   RSI14 (Wilder), MACD (12/26), MACD_SIGNAL (9), MACD_HIST,
//!   SMA20, SMA50, BB_UPPER, BB_MIDDLE, BB_LOWER.
//!
//! Modes:
//!   ta-compute             -> in-cluster DB run (reads PGHOST/PGUSER/PGPASSWORD/PGDATABASE,
//!                             writes technical_indicators + job_runs)
//!   ta-compute --csv FILE  -> reads `ticker,ts,close` CSV, prints JSON
//!                             `{ticker: {indicator: value}}` for parity & benchmarking.

use chrono::{DateTime, Utc};
use postgres::{Client, NoTls};
use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::env;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::process;
use std::time::Instant;

const MIN_BARS: usize = 50;

/// Exact match for pandas `Series.ewm(alpha=alpha, adjust=False).mean()` over finite values.
fn ewm_series(vals: &[f64], alpha: f64) -> Vec<f64> {
    let mut out = Vec::with_capacity(vals.len());
    let mut prev = 0.0_f64;
    for (i, &v) in vals.iter().enumerate() {
        prev = if i == 0 {
            v
        } else {
            alpha * v + (1.0 - alpha) * prev
        };
        out.push(prev);
    }
    out
}

/// Exact match for pandas `rsi_wilder(close, period=14)`:
/// `delta = close.diff()` (index 0 is NaN, so EWM starts at index 1 with min_periods=period).
fn rsi_wilder_last(close: &[f64], period: usize) -> Option<f64> {
    if close.len() <= period {
        return None;
    }
    let alpha = 1.0 / (period as f64);
    let mut avg_gain = 0.0_f64;
    let mut avg_loss = 0.0_f64;
    let mut count = 0_usize;
    for i in 1..close.len() {
        let d = close[i] - close[i - 1];
        let g = if d > 0.0 { d } else { 0.0 };
        let l = if d < 0.0 { -d } else { 0.0 };
        if count == 0 {
            avg_gain = g;
            avg_loss = l;
        } else {
            avg_gain = alpha * g + (1.0 - alpha) * avg_gain;
            avg_loss = alpha * l + (1.0 - alpha) * avg_loss;
        }
        count += 1;
    }
    if count < period || avg_loss == 0.0 {
        return None;
    }
    let rs = avg_gain / avg_loss;
    Some(100.0 - (100.0 / (1.0 + rs)))
}

fn sma_last(vals: &[f64], window: usize) -> Option<f64> {
    if vals.len() < window {
        return None;
    }
    let slice = &vals[vals.len() - window..];
    Some(slice.iter().sum::<f64>() / (window as f64))
}

/// Sample standard deviation (`ddof = 1`), matching pandas `Series.rolling(window).std()`.
fn std_last(vals: &[f64], window: usize) -> Option<f64> {
    if vals.len() < window || window < 2 {
        return None;
    }
    let slice = &vals[vals.len() - window..];
    let mean = slice.iter().sum::<f64>() / (window as f64);
    let var = slice.iter().map(|&x| (x - mean) * (x - mean)).sum::<f64>() / ((window - 1) as f64);
    Some(var.sqrt())
}

/// Compute the 9 indicators for the last bar of `close`. Returns ordered `(name, value)` pairs.
fn compute(close: &[f64]) -> Vec<(&'static str, f64)> {
    let ema12 = ewm_series(close, 2.0 / 13.0);
    let ema26 = ewm_series(close, 2.0 / 27.0);
    let macd: Vec<f64> = ema12.iter().zip(ema26.iter()).map(|(a, b)| a - b).collect();
    let signal = ewm_series(&macd, 2.0 / 10.0);

    let last = close.len() - 1;
    let macd_v = macd[last];
    let sig_v = signal[last];
    let hist_v = macd_v - sig_v;

    let mut out = Vec::with_capacity(9);
    if let Some(rsi) = rsi_wilder_last(close, 14) {
        if rsi.is_finite() {
            out.push(("RSI14", rsi));
        }
    }
    if macd_v.is_finite() {
        out.push(("MACD", macd_v));
    }
    if sig_v.is_finite() {
        out.push(("MACD_SIGNAL", sig_v));
    }
    if hist_v.is_finite() {
        out.push(("MACD_HIST", hist_v));
    }
    if let Some(s20) = sma_last(close, 20) {
        out.push(("SMA20", s20));
        if let Some(sd20) = std_last(close, 20) {
            out.push(("BB_UPPER", s20 + 2.0 * sd20));
            out.push(("BB_MIDDLE", s20));
            out.push(("BB_LOWER", s20 - 2.0 * sd20));
        }
    }
    if let Some(s50) = sma_last(close, 50) {
        out.push(("SMA50", s50));
    }
    out
}

fn run_csv(path: &str) -> Result<(), String> {
    let file = File::open(path).map_err(|e| format!("open {path}: {e}"))?;
    let reader = BufReader::new(file);
    let mut series: BTreeMap<String, Vec<f64>> = BTreeMap::new();
    for (idx, line) in reader.lines().enumerate() {
        let line = line.map_err(|e| format!("read line {idx}: {e}"))?;
        if idx == 0 && line.starts_with("ticker,") {
            continue;
        }
        let mut parts = line.splitn(3, ',');
        let (Some(ticker), Some(_ts), Some(close_s)) = (parts.next(), parts.next(), parts.next())
        else {
            continue;
        };
        if let Ok(c) = close_s.trim().parse::<f64>() {
            if c.is_finite() {
                series.entry(ticker.to_string()).or_default().push(c);
            }
        }
    }
    let mut root = Map::new();
    for (ticker, closes) in &series {
        if closes.len() < MIN_BARS {
            continue;
        }
        let mut obj = Map::new();
        for (name, val) in compute(closes) {
            obj.insert(name.to_string(), Value::from(val));
        }
        root.insert(ticker.clone(), Value::Object(obj));
    }
    println!("{}", Value::Object(root));
    Ok(())
}

fn pg_connect() -> Result<Client, String> {
    let host = env::var("PGHOST")
        .unwrap_or_else(|_| "timescaledb.market-data.svc.cluster.local".to_string());
    let user = env::var("PGUSER").unwrap_or_else(|_| "postgres".to_string());
    let password = env::var("PGPASSWORD").map_err(|_| "PGPASSWORD not set".to_string())?;
    let dbname = env::var("PGDATABASE").unwrap_or_else(|_| "postgres".to_string());
    let mut cfg = postgres::Config::new();
    cfg.host(&host).user(&user).password(&password).dbname(&dbname);
    cfg.connect(NoTls).map_err(|e| format!("pg connect: {e}"))
}

fn record_job_run(client: &mut Client, started: DateTime<Utc>, status: &str, rows: i64, err: Option<&str>) {
    if let Err(e) = client.execute(
        "INSERT INTO job_runs (job_name, started_at, ended_at, status, rows_written, error) \
         VALUES ('ta-compute', $1, now(), $2, $3, $4)",
        &[&started, &status, &rows, &err],
    ) {
        eprintln!("WARN job_runs bookkeeping failed: {e}");
    }
}

fn peak_rss_mb() -> Option<f64> {
    let f = File::open("/proc/self/status").ok()?;
    for line in BufReader::new(f).lines().map_while(Result::ok) {
        if let Some(rest) = line.strip_prefix("VmHWM:") {
            let kb: f64 = rest.split_whitespace().next()?.parse().ok()?;
            return Some(kb / 1024.0);
        }
    }
    None
}

fn run_db() -> Result<i32, String> {
    let t0 = Instant::now();
    let started = Utc::now();
    let mut client = pg_connect()?;
    let ticker_rows = client
        .query("SELECT DISTINCT ticker FROM index_prices ORDER BY 1", &[])
        .map_err(|e| format!("query tickers: {e}"))?;
    let tickers: Vec<String> = ticker_rows.iter().map(|r| r.get(0)).collect();
    println!("{} tickers in index_prices", tickers.len());

    let mut computed: i32 = 0;
    let mut skipped: i32 = 0;

    let mut tx = client.transaction().map_err(|e| format!("begin tx: {e}"))?;
    let sel = tx
        .prepare(
            "SELECT ts, close FROM index_prices \
             WHERE ticker = $1 AND close IS NOT NULL ORDER BY ts",
        )
        .map_err(|e| format!("prep select: {e}"))?;
    let del = tx
        .prepare(
            "DELETE FROM technical_indicators \
             WHERE ticker = $1 AND ts = $2 AND indicator_name = $3",
        )
        .map_err(|e| format!("prep delete: {e}"))?;
    let ins = tx
        .prepare(
            "INSERT INTO technical_indicators (ticker, ts, indicator_name, value) \
             VALUES ($1, $2, $3, $4)",
        )
        .map_err(|e| format!("prep insert: {e}"))?;

    for ticker in &tickers {
        let bars = tx.query(&sel, &[ticker]).map_err(|e| format!("bars {ticker}: {e}"))?;
        if bars.len() < MIN_BARS {
            skipped += 1;
            continue;
        }
        let mut closes = Vec::with_capacity(bars.len());
        let mut last_ts: DateTime<Utc> = started;
        for row in &bars {
            last_ts = row.get(0);
            let c: f64 = row.get(1);
            closes.push(c);
        }
        for (name, val) in compute(&closes) {
            tx.execute(&del, &[ticker, &last_ts, &name])
                .map_err(|e| format!("del {ticker}/{name}: {e}"))?;
            tx.execute(&ins, &[ticker, &last_ts, &name, &val])
                .map_err(|e| format!("ins {ticker}/{name}: {e}"))?;
        }
        computed += 1;
    }
    tx.commit().map_err(|e| format!("commit: {e}"))?;
    let wall_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let rss_s = peak_rss_mb()
        .map(|m| format!("{m:.1}MB"))
        .unwrap_or_else(|| "n/a".to_string());
    println!(
        "TA-COMPUTE-OK tickers={computed} skipped={skipped} wall_ms={wall_ms:.1} peak_rss={rss_s}"
    );
    let status = if computed > 0 { "ok" } else { "fail" };
    let err = if computed > 0 { None } else { Some("zero tickers computed") };
    record_job_run(&mut client, started, status, i64::from(computed), err);
    if computed == 0 {
        return Err("zero tickers computed".to_string());
    }
    Ok(computed)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() == 3 && args[1] == "--csv" {
        if let Err(e) = run_csv(&args[2]) {
            eprintln!("ERROR: {e}");
            process::exit(1);
        }
        return;
    }
    if let Err(e) = run_db() {
        eprintln!("ERROR: {e}");
        process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sma_and_bollinger_exact() {
        let mut closes = Vec::new();
        for i in 0..60 {
            closes.push(100.0 + (i as f64) + ((i % 3) as f64) * 2.0);
        }
        let res: BTreeMap<_, _> = compute(&closes).into_iter().collect();
        assert_eq!(res.len(), 9);
        assert!((res["BB_MIDDLE"] - res["SMA20"]).abs() < 1e-12);
        assert!(res["BB_UPPER"] > res["SMA20"]);
        assert!(res["BB_LOWER"] < res["SMA20"]);
        assert!(res["RSI14"] > 50.0 && res["RSI14"] <= 100.0);
        assert!((res["MACD_HIST"] - (res["MACD"] - res["MACD_SIGNAL"])).abs() < 1e-12);
    }

    #[test]
    fn monotonic_up_omits_rsi_like_pandas_na() {
        let closes: Vec<f64> = (1..=60).map(|i| 100.0 + i as f64).collect();
        // avg_loss == 0 -> pandas divides by NA -> RSI14 dropped
        assert!(rsi_wilder_last(&closes, 14).is_none());
    }

    #[test]
    fn alternating_series_rsi_near_50() {
        let closes: Vec<f64> = (0..100)
            .map(|i| if i % 2 == 0 { 100.0 } else { 101.0 })
            .collect();
        let rsi = rsi_wilder_last(&closes, 14).unwrap();
        assert!((rsi - 50.0).abs() < 5.0, "rsi={rsi}");
    }
}
