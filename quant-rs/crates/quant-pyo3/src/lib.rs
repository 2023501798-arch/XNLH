#![allow(clippy::useless_conversion)]

use portfolio_engine::rolling::{parse_breadth_gate_windows, run_rolling_backtest_with_config};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use serde::Deserialize;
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
fn supports_runtime_breadth() -> bool {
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
    m.add_function(wrap_pyfunction!(supports_runtime_breadth, m)?)?;
    Ok(())
}
