use anyhow;
use portfolio_engine::rolling::{run_rolling_backtest_with_config, RollingSummary};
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
#[pyo3(signature = (db_path, pools_json_path, pool_size=5, days=14, capital=500.0, mode=None, daily_bucket=false, breadth_gate=false, fee_taker=None, fee_maker=None))]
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
) -> PyResult<String> {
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
    )
    .map_err(|e| PyValueError::new_err(format!("Rust rolling backtest failed: {}", e)))?;

    serde_json::to_string(&summary)
        .map_err(|e| PyValueError::new_err(format!("Serialization error: {}", e)))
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
    Ok(())
}
