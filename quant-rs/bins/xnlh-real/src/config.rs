use sha2::{Digest, Sha256};
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

/// 目录确实含有效 *.db (>1KB) 才视为数据目录 (对齐 config.paths._has_valid_db)
fn has_valid_db(dir: &Path) -> bool {
    let Ok(entries) = dir.read_dir() else {
        return false;
    };
    entries.filter_map(|e| e.ok()).any(|e| {
        let p = e.path();
        p.extension().map(|x| x == "db").unwrap_or(false)
            && p.is_file()
            && p.metadata().map(|m| m.len() > 1024).unwrap_or(false)
    })
}

pub const LEVERAGE: f64 = 2.0;
pub const WEIGHT_PER_ASSET: f64 = 0.20;
pub const MAX_POSITIONS: usize = 5;

// SL/TP Plan C 基线
pub const FIXED_SL: f64 = 0.03;
pub const BE_THRESHOLD: f64 = 0.015;
pub const BE_BUFFER: f64 = 0.002;
pub const TRAILING_SL: f64 = 0.015;
pub const TAKE_PROFIT: f64 = 0.08;
pub const MAX_HOLD_HOURS: usize = 3;
// 孤儿止损单需连续观察这么多轮才撤 (get_positions 单 DEX 失败是降级返回, 防抖动误撤活仓止损)
pub const ORPHAN_CONFIRM_ROUNDS: u32 = 2;
// 交易所侧 SL 触发单的成交滑点上限 (对齐 Python broker T-23: 零缓冲在跳空时会被 IOC 杀单)
pub const SL_SLIPPAGE_RATE: f64 = 0.02;

// 信号基线 (Mode B 纯突破)
pub const WICK_THRESHOLD: f64 = 0.38;
pub const BODY_THRESHOLD: f64 = 0.55;
pub const ENABLE_SWEEP: bool = false;

// 费率基线 (Hyperliquid 现役 VIP0 费率: 0.0086% taker, 0.0029% maker)
pub const FEE_TAKER: f64 = 0.000086;
pub const FEE_MAKER: f64 = 0.000029;

// 熔断基线
pub const MAX_DRAWDOWN_LIMIT: f64 = 0.10;
pub const DAILY_LOSS_LIMIT: f64 = 0.05;
pub const CONSECUTIVE_LOSS_LIMIT: u32 = 6;
pub const COOLDOWN_HOURS: i64 = 12;

/// C-09: 计算参数签名
pub fn calculate_params_hash() -> String {
    let mut hasher = Sha256::new();
    let s = format!(
        "lev={:.2};w={:.2};max_p={};sl={:.4};be_th={:.4};be_buf={:.4};trail={:.4};tp={:.4};hold={};sweep={};fee={:.6};mdd={:.2};daily={:.2};consec={};cooldown={}",
        LEVERAGE, WEIGHT_PER_ASSET, MAX_POSITIONS,
        FIXED_SL, BE_THRESHOLD, BE_BUFFER, TRAILING_SL, TAKE_PROFIT, MAX_HOLD_HOURS,
        ENABLE_SWEEP, FEE_TAKER, MAX_DRAWDOWN_LIMIT, DAILY_LOSS_LIMIT, CONSECUTIVE_LOSS_LIMIT, COOLDOWN_HOURS
    );
    hasher.update(s.as_bytes());
    format!("{:x}", hasher.finalize())
}

/// C-09: 期望参数哈希 —— 启动 fail-closed 断言基准。
///
/// **参数有意变更时, 必须同步更新此常量**（这正是 C-09 的目的: 参数改动显式可审阅,
/// 禁止静默漂移 —— Python 时代"参数三层事实源"缺陷的 Rust 封死手段）。
/// 更新方法: 改动参数后运行 `xnlh-real --once --dry-run`, 把启动日志
/// `[Config] Single Source of Truth Param Hash:` 的值复制到此处, 再跑 `cargo test` 确认。
pub const EXPECTED_PARAM_HASH: &str =
    "bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85";

/// C-09 启动断言: 计算哈希并与期望比对, 不一致 → Err (调用方拒绝启动, fail-closed)。
pub fn assert_params_hash() -> Result<(), String> {
    let actual = calculate_params_hash();
    if actual == EXPECTED_PARAM_HASH {
        Ok(())
    } else {
        Err(format!(
            "参数哈希不匹配 — 拒绝启动 (C-09 fail-closed)\n  期望: {}\n  实际: {}\n  若为有意变更: 同步更新 config.rs EXPECTED_PARAM_HASH 后重建部署; 否则回退参数改动。",
            EXPECTED_PARAM_HASH, actual
        ))
    }
}

#[derive(Debug, Clone)]
pub struct AppConfig {
    pub data_dir: PathBuf,
    pub alpha_db_path: PathBuf,
    pub poll_interval_secs: u64,
    pub allow_default_pool: bool,
    pub dry_run: bool,
    /// T-72: 是否允许开**空仓**。默认 true（双向，与回测口径一致）。
    /// 设 `ALLOW_SHORT=0` 可**免编译**退回只做多 —— 空头出问题时的快速降级开关，
    /// 比回滚二进制快得多。注意：只拦**新开**空仓，已持有的空仓照常按规则出场。
    pub allow_short: bool,
}

impl AppConfig {
    pub fn load() -> Self {
        let _ = load_dotenv();
        // 与 quant/config/paths.py 同源顺序: XNLH_DATA_DIR > 云端绝对路径 > 根级 data/ >
        // quant/data/ (T-69: quant/data 是部署残副本, 根级 data/ 才是本地主库, 顺序不可颠倒)
        let data_dir = env::var("XNLH_DATA_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|_| {
                if PathBuf::from("/opt/xnlh/data").exists() {
                    PathBuf::from("/opt/xnlh/data")
                } else if has_valid_db(Path::new("data")) {
                    PathBuf::from("data")
                } else if has_valid_db(Path::new("quant/data")) {
                    PathBuf::from("quant/data")
                } else if has_valid_db(Path::new("../quant/data")) {
                    PathBuf::from("../quant/data")
                } else {
                    PathBuf::from("data")
                }
            });
        let _ = fs::create_dir_all(&data_dir);

        let alpha_db_path = env::var("XNLH_ALPHA_DB")
            .map(PathBuf::from)
            .unwrap_or_else(|_| data_dir.join("alpha_os.db"));

        // T-72: 默认值由 45 改为 **1** —— 45 是从未生效的历史残留, 而循环实际一直
        // 按 1s 跑。若沿用 45 作为默认值, 修复"死配置"的瞬间会把 REST 兜底轨周期
        // 放大 45 倍 (该轨是 WS 失活时的出场兜底), 等于静默劣化出场延迟。
        // 保持 1 = 沿用当前真实行为; 需要慢速轮询由运维显式设置并接受告警。
        let poll_interval_secs = env::var("POLL_INTERVAL_SECS")
            .ok()
            .and_then(|v| v.parse().ok())
            .unwrap_or(1);

        let allow_default_pool = env::var("XNLH_ALLOW_DEFAULT_POOL")
            .map(|v| v.trim() == "1")
            .unwrap_or(false);

        let dry_run = env::var("DRY_RUN")
            .map(|v| v.trim() == "1" || v.trim().eq_ignore_ascii_case("true"))
            .unwrap_or(false);

        // T-72: 默认允许做空; 仅当显式设为 0/false/no/off 时退回只做多
        let allow_short = env::var("ALLOW_SHORT")
            .map(|v| {
                let t = v.trim().to_ascii_lowercase();
                !(t == "0" || t == "false" || t == "no" || t == "off")
            })
            .unwrap_or(true);

        Self {
            data_dir,
            alpha_db_path,
            poll_interval_secs,
            allow_default_pool,
            dry_run,
            allow_short,
        }
    }
}

pub fn load_dotenv() -> anyhow::Result<()> {
    for path in [
        ".env",
        "../.env",
        "quant/.env",
        "../quant/.env",
        "/opt/xnlh/.env",
    ] {
        if let Ok(content) = fs::read_to_string(path) {
            for line in content.lines() {
                let line = line.trim();
                if line.is_empty() || line.starts_with('#') {
                    continue;
                }
                if let Some((k, v)) = line.split_once('=') {
                    let key = k.trim();
                    let val = v.trim().trim_matches('"').trim_matches('\'');
                    if env::var(key).is_err() {
                        env::set_var(key, val);
                    }
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// C-09 守护: 任何参数有意/无意的变更, 若未同步更新 EXPECTED_PARAM_HASH,
    /// 此测试与运行时启动断言会同时失败 —— 参数改动必须显式、可审阅。
    #[test]
    fn test_params_hash_matches_expected() {
        assert_eq!(
            calculate_params_hash(),
            EXPECTED_PARAM_HASH,
            "参数已变更 — 请同步更新 config.rs 的 EXPECTED_PARAM_HASH (C-09)"
        );
    }

    #[test]
    fn test_assert_params_hash_ok() {
        assert!(assert_params_hash().is_ok());
    }
}
