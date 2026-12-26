//! Rust incremental rewrite of manifests/stock-screener/scripts/stock_metrics.py.
//!
//! Computes the exact 12 price-derived daily metrics over the last 260 bars of
//! `stock_prices` per active symbol (plus gap-healing over the 5 newest bars):
//!   close, ret_1m, ret_6m, ret_12m, ret_12_1, vol_180d, max_dd_252d,
//!   pos_52w, near_high, sma50_ratio, sma200_ratio, dol_vol_20d.
//!
//! Modes:
//!   stock-metrics             -> in-cluster DB run (reads PGHOST/PGUSER/PGPASSWORD/PGDATABASE,
//!                                optional UNIVERSE_LIMIT & CHUNK_SIZE; writes
//!                                stock_metrics_daily + job_runs)
//!   stock-metrics --csv FILE  -> reads `symbol,ts,close,volume,adj_close` CSV (ascending per
//!                                symbol), prints JSON `{symbol: {metric: value}}` for
//!                                latest bar (matching stock_metrics.compute) for parity & bench.

use chrono::{DateTime, Duration, Utc};
use postgres::{Client, NoTls};
use serde_json::{Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::env;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::process;
use std::time::Instant;

const BARS: usize = 260;
const HEAL_BARS: usize = 5;
const MIN_BARS: usize = 5;
const LOOKBACK_DAYS: i64 = 450;
const DEFAULT_CHUNK_SIZE: usize = 200;

#[derive(Clone, Debug)]
struct Bar {
    ts: DateTime<Utc>,
    close: f64,
    volume: Option<i64>,
    adj_close: Option<f64>,
}

impl Bar {
    #[inline]
    fn px(&self) -> f64 {
        match self.adj_close {
            Some(a) if a.is_finite() => a,
            _ => self.close,
        }
    }
}

/// Exact match for `stock_metrics.compute(df)` over an ascending slice (len <= BARS).
fn compute(bars: &[Bar]) -> Vec<(&'static str, f64)> {
    let n = bars.len();
    if n == 0 {
        return Vec::new();
    }
    let last = n - 1;
    let last_c = bars[last].close;
    let last_px = bars[last].px();

    let mut out = Vec::with_capacity(12);
    if last_c.is_finite() {
        out.push(("close", last_c));
    }

    for (name, lag) in [("ret_1m", 21usize), ("ret_6m", 126), ("ret_12m", 252)] {
        if n > lag {
            let prev = bars[last - lag].px();
            if prev.is_finite() && prev != 0.0 && last_px.is_finite() {
                out.push((name, last_px / prev - 1.0));
            }
        }
    }

    if n > 252 {
        let p252 = bars[last - 252].px();
        let p21 = bars[last - 21].px();
        if p252.is_finite() && p252 != 0.0 && p21.is_finite() {
            out.push(("ret_12_1", p21 / p252 - 1.0));
        }
    }

    // ret = px.pct_change().dropna()
    let mut rets = Vec::with_capacity(n.saturating_sub(1));
    let mut prev_valid: Option<f64> = None;
    for b in bars {
        let p = b.px();
        if p.is_finite() {
            if let Some(prev) = prev_valid {
                if prev != 0.0 {
                    let r = p / prev - 1.0;
                    if r.is_finite() {
                        rets.push(r);
                    }
                }
            }
            prev_valid = Some(p);
        }
    }
    if rets.len() >= 120 {
        let slice = &rets[rets.len().saturating_sub(180)..];
        let k = slice.len() as f64;
        let mean = slice.iter().sum::<f64>() / k;
        let var = slice.iter().map(|&x| (x - mean) * (x - mean)).sum::<f64>() / (k - 1.0);
        let vol = var.sqrt() * 252.0_f64.sqrt();
        if vol.is_finite() {
            out.push(("vol_180d", vol));
        }
    }

    if n >= 60 {
        let w_start = n.saturating_sub(252);
        let mut run_max = f64::NEG_INFINITY;
        let mut max_dd = f64::INFINITY;
        for b in &bars[w_start..] {
            let p = b.px();
            if p.is_finite() {
                if p > run_max {
                    run_max = p;
                }
                if run_max != 0.0 {
                    let dd = p / run_max - 1.0;
                    if dd < max_dd {
                        max_dd = dd;
                    }
                }
            }
        }
        if max_dd.is_finite() {
            out.push(("max_dd_252d", max_dd));
        }

        let mut lo = f64::INFINITY;
        let mut hi = f64::NEG_INFINITY;
        for b in &bars[w_start..] {
            let c = b.close;
            if c.is_finite() {
                if c < lo {
                    lo = c;
                }
                if c > hi {
                    hi = c;
                }
            }
        }
        if lo.is_finite() && hi.is_finite() && last_c.is_finite() {
            if hi > lo {
                out.push(("pos_52w", (last_c - lo) / (hi - lo)));
            }
            if hi > 0.0 {
                out.push(("near_high", last_c / hi));
            }
        }
    }

    for (name, win) in [("sma50_ratio", 50usize), ("sma200_ratio", 200)] {
        if n >= win && last_c.is_finite() {
            let mut sum = 0.0;
            let mut cnt = 0usize;
            for b in &bars[n - win..] {
                if b.close.is_finite() {
                    sum += b.close;
                    cnt += 1;
                }
            }
            if cnt > 0 && sum != 0.0 {
                out.push((name, last_c / (sum / cnt as f64)));
            }
        }
    }

    if n >= 5 {
        let start = n.saturating_sub(20);
        let mut sum = 0.0;
        let mut cnt = 0usize;
        for b in &bars[start..] {
            if let Some(v) = b.volume {
                if b.close.is_finite() {
                    sum += b.close * (v as f64);
                    cnt += 1;
                }
            }
        }
        if cnt > 0 {
            out.push(("dol_vol_20d", sum / cnt as f64));
        }
    }

    out
}

/// Pure port of `stock_metrics.bars_to_write(bar_ts, have_ts, heal=5)`.
/// Returns indices into `bar_ts` that should be computed & written.
fn bars_to_write_indices(
    bar_ts: &[DateTime<Utc>],
    have_ts: &HashSet<DateTime<Utc>>,
    heal: usize,
) -> Vec<usize> {
    let n = bar_ts.len();
    if n == 0 {
        return Vec::new();
    }
    let start = n.saturating_sub(heal);
    let last = n - 1;
    let mut idxs = Vec::with_capacity(heal);
    for (i, ts) in bar_ts.iter().enumerate().take(last).skip(start) {
        if !have_ts.contains(ts) {
            idxs.push(i);
        }
    }
    idxs.push(last);
    idxs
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

fn run_csv(path: &str) -> Result<(), String> {
    let file = File::open(path).map_err(|e| format!("open {path}: {e}"))?;
    let reader = BufReader::new(file);
    let mut series: BTreeMap<String, Vec<Bar>> = BTreeMap::new();
    let epoch = DateTime::<Utc>::from_timestamp(0, 0).unwrap();
    for (idx, line) in reader.lines().enumerate() {
        let line = line.map_err(|e| format!("read line {idx}: {e}"))?;
        if idx == 0 && line.starts_with("symbol,") {
            continue;
        }
        let mut parts = line.split(',');
        let (Some(sym), Some(_ts), Some(close_s), Some(vol_s), adj_s) = (
            parts.next(),
            parts.next(),
            parts.next(),
            parts.next(),
            parts.next(),
        ) else {
            continue;
        };
        let Ok(close) = close_s.trim().parse::<f64>() else {
            continue;
        };
        let volume = vol_s.trim().parse::<i64>().ok();
        let adj_close = adj_s.and_then(|s| s.trim().parse::<f64>().ok());
        series.entry(sym.to_string()).or_default().push(Bar {
            ts: epoch,
            close,
            volume,
            adj_close,
        });
    }
    let mut root = Map::new();
    for (sym, bars) in &series {
        if bars.len() < MIN_BARS {
            continue;
        }
        let tail = &bars[bars.len().saturating_sub(BARS)..];
        let mut obj = Map::new();
        for (name, val) in compute(tail) {
            obj.insert(name.to_string(), Value::from(val));
        }
        root.insert(sym.clone(), Value::Object(obj));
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
    cfg.host(&host)
        .user(&user)
        .password(&password)
        .dbname(&dbname);
    cfg.connect(NoTls).map_err(|e| format!("pg connect: {e}"))
}

fn record_job_run(
    client: &mut Client,
    started: DateTime<Utc>,
    status: &str,
    rows: i64,
    err: Option<&str>,
) {
    if let Err(e) = client.execute(
        "INSERT INTO job_runs (job_name, started_at, ended_at, status, rows_written, error) \
         VALUES ('stock-metrics', $1, now(), $2, $3, $4)",
        &[&started, &status, &rows, &err],
    ) {
        eprintln!("WARN job_runs bookkeeping failed: {e}");
    }
}

fn fetch_chunk_bars(
    client: &mut Client,
    chunk: &[String],
    since: DateTime<Utc>,
) -> Result<HashMap<String, Vec<Bar>>, String> {
    let rows = client
        .query(
            "SELECT symbol, ts, close, volume, adj_close \
             FROM stock_prices \
             WHERE symbol = ANY($1) AND ts >= $2 \
             ORDER BY symbol, ts",
            &[&chunk, &since],
        )
        .map_err(|e| format!("bulk prices query: {e}"))?;

    let mut by_sym: HashMap<String, Vec<Bar>> = HashMap::with_capacity(chunk.len());
    for row in rows {
        let sym: String = row.get(0);
        let ts: DateTime<Utc> = row.get(1);
        let close: Option<f64> = row.get(2);
        let volume: Option<i64> = row.get(3);
        let adj_close: Option<f64> = row.get(4);
        by_sym.entry(sym).or_default().push(Bar {
            ts,
            close: close.unwrap_or(f64::NAN),
            volume,
            adj_close,
        });
    }

    let max_keep = BARS + HEAL_BARS;
    for bars in by_sym.values_mut() {
        if bars.len() > max_keep {
            let drop_n = bars.len() - max_keep;
            bars.drain(0..drop_n);
        }
    }

    // Fallback for any symbol with < 265 bars in the 450d window (stale/delisted or sparse
    // listings) so results are 100% identical to `ORDER BY ts DESC LIMIT 265`.
    let need_fallback: Vec<&String> = chunk
        .iter()
        .filter(|s| by_sym.get(*s).map_or(0, Vec::len) < max_keep)
        .collect();
    if !need_fallback.is_empty() {
        let fb_stmt = client
            .prepare(
                "SELECT ts, close, volume, adj_close \
                 FROM stock_prices \
                 WHERE symbol = $1 \
                 ORDER BY ts DESC LIMIT $2",
            )
            .map_err(|e| format!("prep fallback: {e}"))?;
        let lim = max_keep as i64;
        for sym in need_fallback {
            let frows = client
                .query(&fb_stmt, &[sym, &lim])
                .map_err(|e| format!("fallback {sym}: {e}"))?;
            let mut bars: Vec<Bar> = frows
                .into_iter()
                .rev()
                .map(|r| {
                    let close: Option<f64> = r.get(1);
                    Bar {
                        ts: r.get(0),
                        close: close.unwrap_or(f64::NAN),
                        volume: r.get(2),
                        adj_close: r.get(3),
                    }
                })
                .collect();
            if bars.len() > max_keep {
                let drop_n = bars.len() - max_keep;
                bars.drain(0..drop_n);
            }
            by_sym.insert(sym.clone(), bars);
        }
    }

    Ok(by_sym)
}

fn write_batch(
    client: &mut Client,
    syms: &[String],
    tss: &[DateTime<Utc>],
    metrics: &[&str],
    vals: &[f64],
    min_ts: DateTime<Utc>,
    max_ts: DateTime<Utc>,
) -> Result<(), postgres::Error> {
    let mut tx = client.transaction()?;
    tx.execute(
        "DELETE FROM stock_metrics_daily d \
         USING unnest($1::text[], $2::timestamptz[], $3::text[]) AS u(symbol, ts, metric) \
         WHERE d.ts >= $4 AND d.ts <= $5 \
           AND d.symbol = u.symbol AND d.ts = u.ts AND d.metric = u.metric",
        &[&syms, &tss, &metrics, &min_ts, &max_ts],
    )?;
    tx.execute(
        "INSERT INTO stock_metrics_daily (symbol, ts, metric, value) \
         SELECT * FROM unnest($1::text[], $2::timestamptz[], $3::text[], $4::double precision[])",
        &[&syms, &tss, &metrics, &vals],
    )?;
    tx.commit()
}

fn run_db() -> Result<i64, String> {
    let t0 = Instant::now();
    let started = Utc::now();
    let limit: Option<usize> = env::var("UNIVERSE_LIMIT")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .filter(|&v| v > 0);
    let chunk_size: usize = env::var("CHUNK_SIZE")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .filter(|&v| v > 0)
        .unwrap_or(DEFAULT_CHUNK_SIZE);

    let mut client = pg_connect()?;
    let sym_rows = client
        .query(
            "SELECT DISTINCT symbol FROM universe_constituents WHERE active ORDER BY 1",
            &[],
        )
        .map_err(|e| format!("query symbols: {e}"))?;
    let mut symbols: Vec<String> = sym_rows.into_iter().map(|r| r.get(0)).collect();
    if let Some(lim) = limit {
        symbols.truncate(lim);
    }

    let since = started - Duration::days(LOOKBACK_DAYS);
    let mut computed: i64 = 0;
    let mut skipped: i64 = 0;
    let mut written: i64 = 0;
    let mut healed: i64 = 0;

    for chunk in symbols.chunks(chunk_size) {
        let by_sym = fetch_chunk_bars(&mut client, chunk, since)?;

        // Determine the earliest heal-window timestamp across eligible symbols in this chunk
        let mut eligible: Vec<&String> = Vec::with_capacity(chunk.len());
        let mut min_heal_ts: Option<DateTime<Utc>> = None;
        for sym in chunk {
            let Some(bars) = by_sym.get(sym) else {
                skipped += 1;
                continue;
            };
            if bars.len() < MIN_BARS {
                skipped += 1;
                continue;
            }
            let heal_start = bars.len().saturating_sub(HEAL_BARS);
            let ts = bars[heal_start].ts;
            min_heal_ts = Some(match min_heal_ts {
                Some(cur) => cur.min(ts),
                None => ts,
            });
            eligible.push(sym);
        }

        if eligible.is_empty() {
            continue;
        }

        let eligible_owned: Vec<String> = eligible.iter().map(|s| (*s).clone()).collect();
        let have_rows = client
            .query(
                "SELECT DISTINCT symbol, ts FROM stock_metrics_daily \
                 WHERE symbol = ANY($1) AND ts >= $2",
                &[&eligible_owned, &min_heal_ts.unwrap()],
            )
            .map_err(|e| format!("query have: {e}"))?;
        let mut have_map: HashMap<String, HashSet<DateTime<Utc>>> =
            HashMap::with_capacity(eligible.len());
        for row in have_rows {
            let s: String = row.get(0);
            let t: DateTime<Utc> = row.get(1);
            have_map.entry(s).or_default().insert(t);
        }

        let empty_set: HashSet<DateTime<Utc>> = HashSet::new();
        let mut batch_syms: Vec<String> = Vec::with_capacity(eligible.len() * 12);
        let mut batch_tss: Vec<DateTime<Utc>> = Vec::with_capacity(eligible.len() * 12);
        let mut batch_metrics: Vec<&'static str> = Vec::with_capacity(eligible.len() * 12);
        let mut batch_vals: Vec<f64> = Vec::with_capacity(eligible.len() * 12);
        let mut chunk_computed: i64 = 0;
        let mut chunk_healed: i64 = 0;

        for sym in &eligible {
            let bars = &by_sym[*sym];
            let bar_ts: Vec<DateTime<Utc>> = bars.iter().map(|b| b.ts).collect();
            let have = have_map.get(*sym).unwrap_or(&empty_set);
            let idxs = bars_to_write_indices(&bar_ts, have, HEAL_BARS);

            let mut sym_days_written = 0i64;
            for idx in idxs {
                let start = (idx + 1).saturating_sub(BARS);
                let metrics = compute(&bars[start..=idx]);
                if metrics.is_empty() {
                    continue;
                }
                let ts = bars[idx].ts;
                for (m, v) in metrics {
                    batch_syms.push((*sym).clone());
                    batch_tss.push(ts);
                    batch_metrics.push(m);
                    batch_vals.push(v);
                }
                sym_days_written += 1;
            }
            if sym_days_written == 0 {
                skipped += 1;
            } else {
                chunk_computed += 1;
                chunk_healed += sym_days_written - 1;
            }
        }

        if batch_syms.is_empty() {
            continue;
        }

        let min_ts = *batch_tss.iter().min().unwrap();
        let max_ts = *batch_tss.iter().max().unwrap();

        match write_batch(
            &mut client,
            &batch_syms,
            &batch_tss,
            &batch_metrics,
            &batch_vals,
            min_ts,
            max_ts,
        ) {
            Ok(()) => {
                computed += chunk_computed;
                healed += chunk_healed;
                written += batch_syms.len() as i64;
            }
            Err(e) => {
                eprintln!("WARN chunk write failed ({e}); reconnecting and retrying once");
                client = pg_connect()?;
                write_batch(
                    &mut client,
                    &batch_syms,
                    &batch_tss,
                    &batch_metrics,
                    &batch_vals,
                    min_ts,
                    max_ts,
                )
                .map_err(|e2| format!("chunk retry failed: {e2}"))?;
                computed += chunk_computed;
                healed += chunk_healed;
                written += batch_syms.len() as i64;
            }
        }
    }

    let wall_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let rss_s = peak_rss_mb()
        .map(|m| format!("{m:.1}MB"))
        .unwrap_or_else(|| "n/a".to_string());
    println!(
        "METRICS-OK computed={computed} skipped={skipped} rows={written} healed_days={healed} wall_ms={wall_ms:.1} peak_rss={rss_s}"
    );
    let status = if computed > 0 { "ok" } else { "fail" };
    let err = if computed > 0 {
        None
    } else {
        Some("zero symbols computed")
    };
    record_job_run(&mut client, started, status, written, err);
    if computed == 0 {
        return Err("zero symbols computed".to_string());
    }
    Ok(written)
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

    fn mk_ts(day: i64) -> DateTime<Utc> {
        DateTime::<Utc>::from_timestamp(1_700_000_000 + day * 86_400, 0).unwrap()
    }

    #[test]
    fn bars_to_write_matches_python_tests() {
        let ts: Vec<_> = (1..=7).map(mk_ts).collect();
        // nothing missing -> newest only
        let have: HashSet<_> = (2..=7).map(mk_ts).collect();
        assert_eq!(bars_to_write_indices(&ts, &have, 5), vec![6]);

        // skipped day 5 is filled alongside newest (7)
        let have2: HashSet<_> = [3, 4, 6].into_iter().map(mk_ts).collect();
        assert_eq!(bars_to_write_indices(&ts, &have2, 5), vec![4, 6]);

        // only heal window inspected
        let ts10: Vec<_> = (1..=10).map(mk_ts).collect();
        assert_eq!(
            bars_to_write_indices(&ts10, &HashSet::new(), 3),
            vec![7, 8, 9]
        );
    }

    #[test]
    fn compute_full_260_bars_emits_all_12_metrics() {
        let mut bars = Vec::new();
        for i in 0..260 {
            let c = 100.0 + (i as f64) * 0.5 + ((i % 5) as f64) * 1.5;
            bars.push(Bar {
                ts: mk_ts(i as i64),
                close: c,
                volume: Some(1_000_000 + (i as i64) * 100),
                adj_close: Some(c * 0.98),
            });
        }
        let m: BTreeMap<_, _> = compute(&bars).into_iter().collect();
        assert_eq!(m.len(), 12);
        assert!((m["close"] - bars[259].close).abs() < 1e-12);
        assert!(m["ret_12m"] > 0.0);
        assert!(m["ret_12_1"] > 0.0);
        assert!(m["vol_180d"] > 0.0);
        assert!(m["max_dd_252d"] <= 0.0);
        assert!(m["pos_52w"] >= 0.0 && m["pos_52w"] <= 1.0);
        assert!(m["near_high"] > 0.0 && m["near_high"] <= 1.0);
        assert!(m["sma50_ratio"] > 0.0);
        assert!(m["sma200_ratio"] > 0.0);
        assert!(m["dol_vol_20d"] > 0.0);
    }

    #[test]
    fn compute_short_series_omits_long_windows() {
        let bars: Vec<Bar> = (0..10)
            .map(|i| Bar {
                ts: mk_ts(i),
                close: 50.0 + i as f64,
                volume: Some(1000),
                adj_close: None,
            })
            .collect();
        let m: BTreeMap<_, _> = compute(&bars).into_iter().collect();
        assert_eq!(m.len(), 2); // close + dol_vol_20d only
        assert!(m.contains_key("close"));
        assert!(m.contains_key("dol_vol_20d"));
    }
}
