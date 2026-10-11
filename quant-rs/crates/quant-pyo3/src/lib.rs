#![allow(clippy::useless_conversion)]

use chrono::{DateTime, TimeZone, Utc};
use portfolio_engine::rolling::{parse_breadth_gate_windows, run_rolling_backtest_with_config};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use quant_core::Bar;
use serde::Deserialize;
use sltp_engine::{CoarseSignal, EngineConfig, FineBar, MicrostructureGuardConfig, RustSLTPEngine};
use std::collections::BTreeMap;
use std::fs::File;
use std::io::BufReader;
use std::path::Path;

#[derive(Deserialize)]
#[serde(untagged)]
enum PoolItem {
    Simple(String),
    Detailed { symbol: String },
}

fn load_pools_json(path: &Path) -> anyhow::Result<BTreeMap<String, Vec<String>>> {
    let file = File::open(path)?;
    let reader = BufReader::new(file);
    let raw: BTreeMap<String, Vec<PoolItem>> = serde_json::from_reader(reader)?;

    let mut out = BTreeMap::new();
    for (date, items) in raw {
        let syms: Vec<String> = items
            .into_iter()
            .map(|item| match item {
                PoolItem::Simple(s) => s,
                PoolItem::Detailed { symbol } => symbol,
            })
            .collect();
        out.insert(date, syms);
    }
    Ok(out)
}

#[pyfunction]
#[pyo3(signature = (db_path, pools_json_path, pool_size=5, days=14, capital=500.0, mode=None, daily_bucket=false, breadth_gate=false, fee_taker=None, fee_maker=None, breadth_windows_json=None))]
#[allow(clippy::too_many_arguments, clippy::useless_conversion)]
fn run_rolling_backtest(
    db_path: &str,
    pools_json_path: &str,
    pool_size: usize,
    days: i64,
    capital: f64,
    mode: Option<&str>,
    daily_bucket: bool,
    breadth_gate: bool,
    fee_taker: Option<f64>,
    fee_maker: Option<f64>,
    breadth_windows_json: Option<&str>,
) -> PyResult<String> {
    let windows = breadth_windows_json
        .map(parse_breadth_gate_windows)
        .transpose()
        .map_err(|e| PyValueError::new_err(format!("Invalid breadth windows: {}", e)))?;
    let pools_path = Path::new(pools_json_path);
    let pools = load_pools_json(pools_path)
        .map_err(|e| PyValueError::new_err(format!("Failed to load pools JSON: {}", e)))?;

    let db_p = Path::new(db_path);
    let mode_str = mode.unwrap_or("benchmark");

    let summary = run_rolling_backtest_with_config(
        db_p,
        &pools,
        pool_size,
        days,
        capital,
        mode_str,
        daily_bucket,
        breadth_gate,
        fee_taker,
        fee_maker,
        windows.as_deref(),
    )
    .map_err(|e| PyValueError::new_err(format!("Rust rolling backtest failed: {}", e)))?;

    serde_json::to_string(&summary)
        .map_err(|e| PyValueError::new_err(format!("Serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (opens, highs, lows, closes, timestamps_ms, signals, volumes=None, sl_prices=None, config_json=None, symbol=None, entry_allowed=None))]
#[allow(clippy::too_many_arguments)]
fn run_sltp_simulation(
    opens: Vec<f64>,
    highs: Vec<f64>,
    lows: Vec<f64>,
    closes: Vec<f64>,
    timestamps_ms: Vec<i64>,
    signals: Vec<i32>,
    volumes: Option<Vec<f64>>,
    sl_prices: Option<Vec<f64>>,
    config_json: Option<&str>,
    symbol: Option<&str>,
    entry_allowed: Option<Vec<bool>>,
) -> PyResult<String> {
    let n = opens.len();
    if entry_allowed
        .as_ref()
        .is_some_and(|values| values.len() != n)
    {
        return Err(PyValueError::new_err(
            "entry_allowed length must match execution bars",
        ));
    }
    if n != highs.len()
        || n != lows.len()
        || n != closes.len()
        || n != timestamps_ms.len()
        || n != signals.len()
    {
        return Err(PyValueError::new_err(format!(
            "Array lengths mismatch: opens={}, highs={}, lows={}, closes={}, ts={}, signals={}",
            n,
            highs.len(),
            lows.len(),
            closes.len(),
            timestamps_ms.len(),
            signals.len()
        )));
    }

    if let Some(ref v) = volumes {
        if v.len() != n {
            return Err(PyValueError::new_err(format!(
                "Volumes length mismatch: expected {}, got {}",
                n,
                v.len()
            )));
        }
    }

    if let Some(ref sl) = sl_prices {
        if sl.len() != n {
            return Err(PyValueError::new_err(format!(
                "sl_prices length mismatch: expected {}, got {}",
                n,
                sl.len()
            )));
        }
    }

    let sym = symbol.unwrap_or("UNKNOWN").to_string();
    let mut bars = Vec::with_capacity(n);
    for i in 0..n {
        let ts_val = timestamps_ms[i];
        if ts_val <= 0 {
            return Err(PyValueError::new_err(format!(
                "Non-positive timestamp_ms {} at index {} (symbol={})",
                ts_val, i, sym
            )));
        }

        let ts = match DateTime::from_timestamp_millis(ts_val) {
            Some(t) => t,
            None => {
                return Err(PyValueError::new_err(format!(
                    "Invalid timestamp_ms: {} at index {} (symbol={})",
                    ts_val, i, sym
                )));
            }
        };

        let o = opens[i];
        let h = highs[i];
        let l = lows[i];
        let c = closes[i];

        if !o.is_finite()
            || o <= 0.0
            || !h.is_finite()
            || h <= 0.0
            || !l.is_finite()
            || l <= 0.0
            || !c.is_finite()
            || c <= 0.0
        {
            return Err(PyValueError::new_err(format!(
                "Invalid price (non-positive or non-finite) at index {} for symbol {}: open={}, high={}, low={}, close={}",
                i, sym, o, h, l, c
            )));
        }

        if h < l {
            return Err(PyValueError::new_err(format!(
                "Inconsistent high/low extremes at index {} for symbol {}: high={} < low={}",
                i, sym, h, l
            )));
        }

        let sig = signals[i];
        if sig != -1 && sig != 0 && sig != 1 {
            return Err(PyValueError::new_err(format!(
                "Invalid signal value {} at index {} for symbol {} (must be -1, 0, or 1)",
                sig, i, sym
            )));
        }

        bars.push(Bar {
            symbol: sym.clone(),
            timestamp: ts,
            open: o,
            high: h,
            low: l,
            close: c,
            volume: volumes.as_ref().map(|v| v[i]).unwrap_or(0.0),
        });
    }

    let sl_opt: Vec<Option<f64>> = match sl_prices {
        Some(vec) => vec
            .into_iter()
            .map(|v| {
                if v.is_finite() && v > 0.0 {
                    Some(v)
                } else {
                    None
                }
            })
            .collect(),
        None => vec![None; n],
    };

    let config: EngineConfig = match config_json {
        Some(s) if !s.trim().is_empty() => serde_json::from_str(s).map_err(|e| {
            PyValueError::new_err(format!("Invalid config_json for EngineConfig: {}", e))
        })?,
        _ => EngineConfig::default(),
    };

    let engine =
        RustSLTPEngine::new(config).with_entry_permissions(entry_allowed.unwrap_or_default());
    let result = engine.run_detailed(&bars, &signals, &sl_opt);

    serde_json::to_string(&result)
        .map_err(|e| PyValueError::new_err(format!("Serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (signals_json, fine_opens, fine_highs, fine_lows, fine_closes, fine_volumes, fine_timestamps_ms, config_json=None, guards_json=None, entry_allowed=None))]
#[allow(clippy::too_many_arguments)]
fn run_dual_resolution_simulation_py(
    signals_json: &str,
    fine_opens: Vec<f64>,
    fine_highs: Vec<f64>,
    fine_lows: Vec<f64>,
    fine_closes: Vec<f64>,
    fine_volumes: Vec<f64>,
    fine_timestamps_ms: Vec<i64>,
    config_json: Option<&str>,
    guards_json: Option<&str>,
    entry_allowed: Option<Vec<bool>>,
) -> PyResult<String> {
    let n = fine_opens.len();
    if entry_allowed
        .as_ref()
        .is_some_and(|values| values.len() != n)
    {
        return Err(PyValueError::new_err(
            "entry_allowed length must match fine execution bars",
        ));
    }
    if fine_highs.len() != n
        || fine_lows.len() != n
        || fine_closes.len() != n
        || fine_volumes.len() != n
        || fine_timestamps_ms.len() != n
    {
        return Err(PyValueError::new_err(format!(
            "Input fine slice lengths mismatch: opens={}, highs={}, lows={}, closes={}, volumes={}, timestamps={}",
            n, fine_highs.len(), fine_lows.len(), fine_closes.len(), fine_volumes.len(), fine_timestamps_ms.len()
        )));
    }

    let coarse_signals: Vec<CoarseSignal> = serde_json::from_str(signals_json).map_err(|e| {
        PyValueError::new_err(format!("Invalid signals_json for Vec<CoarseSignal>: {}", e))
    })?;

    for (s_idx, sig) in coarse_signals.iter().enumerate() {
        if Utc
            .timestamp_millis_opt(sig.timestamp_ms)
            .single()
            .is_none()
        {
            return Err(PyValueError::new_err(format!(
                "Out-of-range signal UTC timestamp {} at signal index {}",
                sig.timestamp_ms, s_idx
            )));
        }
        if sig.max_holding_sec == 0 {
            return Err(PyValueError::new_err(format!(
                "max_holding_sec must be positive at signal index {}",
                s_idx
            )));
        }
        if sig.timestamp_ms <= 0 {
            return Err(PyValueError::new_err(format!(
                "Invalid non-positive signal timestamp {} at signal index {}",
                sig.timestamp_ms, s_idx
            )));
        }
        if s_idx > 0 && sig.timestamp_ms <= coarse_signals[s_idx - 1].timestamp_ms {
            return Err(PyValueError::new_err(format!(
                "Signals must have strictly increasing timestamps at signal index {}",
                s_idx
            )));
        }
        if !matches!(sig.direction, -1..=1) {
            return Err(PyValueError::new_err(format!(
                "Invalid signal direction {} (must be -1, 0 or 1) at signal index {}",
                sig.direction, s_idx
            )));
        }
        if !sig.ref_price.is_finite() || sig.ref_price <= 0.0 {
            return Err(PyValueError::new_err(format!(
                "Invalid signal ref_price {} at signal index {}",
                sig.ref_price, s_idx
            )));
        }
        if !sig.order_qty.is_finite() || sig.order_qty < 0.0 {
            return Err(PyValueError::new_err(format!(
                "Invalid signal order_qty {} at signal index {}",
                sig.order_qty, s_idx
            )));
        }
        if let Some(sl) = sig.sl_price {
            if !sl.is_finite() || sl <= 0.0 {
                return Err(PyValueError::new_err(format!(
                    "Invalid signal sl_price {} at signal index {}",
                    sl, s_idx
                )));
            }
        }
        if let Some(tp) = sig.tp_price {
            if !tp.is_finite() || tp <= 0.0 {
                return Err(PyValueError::new_err(format!(
                    "Invalid signal tp_price {} at signal index {}",
                    tp, s_idx
                )));
            }
        }
    }

    let mut fine_bars = Vec::with_capacity(n);
    for i in 0..n {
        let ts_val = fine_timestamps_ms[i];
        if Utc.timestamp_millis_opt(ts_val).single().is_none() {
            return Err(PyValueError::new_err(format!(
                "Out-of-range fine UTC timestamp {} at index {}",
                ts_val, i
            )));
        }
        if ts_val <= 0 {
            return Err(PyValueError::new_err(format!(
                "Invalid non-positive timestamp {} at index {}",
                ts_val, i
            )));
        }
        if i > 0 && ts_val <= fine_timestamps_ms[i - 1] {
            return Err(PyValueError::new_err(format!(
                "Non-monotonic fine timestamp anomaly at index {}: current={}, previous={}",
                i,
                ts_val,
                fine_timestamps_ms[i - 1]
            )));
        }

        let o = fine_opens[i];
        let h = fine_highs[i];
        let l = fine_lows[i];
        let c = fine_closes[i];
        let v = fine_volumes[i];

        if !o.is_finite()
            || o <= 0.0
            || !h.is_finite()
            || h <= 0.0
            || !l.is_finite()
            || l <= 0.0
            || !c.is_finite()
            || c <= 0.0
        {
            return Err(PyValueError::new_err(format!(
                "Non-positive or non-finite price at index {}: O={}, H={}, L={}, C={}",
                i, o, h, l, c
            )));
        }
        if h < l {
            return Err(PyValueError::new_err(format!(
                "High < Low anomaly at index {}: H={}, L={}",
                i, h, l
            )));
        }

        fine_bars.push(FineBar {
            timestamp_ms: ts_val,
            open: o,
            high: h,
            low: l,
            close: c,
            volume: if v.is_finite() && v >= 0.0 { v } else { 0.0 },
        });
    }

    let config: EngineConfig = match config_json {
        Some(s) if !s.trim().is_empty() => serde_json::from_str(s).map_err(|e| {
            PyValueError::new_err(format!("Invalid config_json for EngineConfig: {}", e))
        })?,
        _ => EngineConfig::default(),
    };

    let guards: MicrostructureGuardConfig = match guards_json {
        Some(s) if !s.trim().is_empty() => serde_json::from_str(s).map_err(|e| {
            PyValueError::new_err(format!(
                "Invalid guards_json for MicrostructureGuardConfig: {}",
                e
            ))
        })?,
        _ => MicrostructureGuardConfig::default(),
    };

    let result = sltp_engine::multi_res::run_dual_resolution_simulation_with_permissions(
        &coarse_signals,
        &fine_bars,
        &config,
        &guards,
        &entry_allowed.unwrap_or_default(),
    );

    serde_json::to_string(&result)
        .map_err(|e| PyValueError::new_err(format!("Serialization error: {}", e)))
}

#[pyfunction]
fn supports_runtime_breadth() -> bool {
    true
}

#[pyfunction]
fn supports_entry_permissions() -> bool {
    true
}

#[pyfunction]
fn version() -> &'static str {
    "1.0.0"
}

#[pyfunction]
fn is_available() -> bool {
    true
}

#[pymodule]
fn quant_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(is_available, m)?)?;
    m.add_function(wrap_pyfunction!(run_rolling_backtest, m)?)?;
    m.add_function(wrap_pyfunction!(run_sltp_simulation, m)?)?;
    m.add_function(wrap_pyfunction!(run_dual_resolution_simulation_py, m)?)?;
    m.add_function(wrap_pyfunction!(supports_runtime_breadth, m)?)?;
    m.add_function(wrap_pyfunction!(supports_entry_permissions, m)?)?;
    Ok(())
}
