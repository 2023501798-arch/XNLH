//! AssetScore v2 — 三层选股打分引擎 (Rust 纯同源实现)
//! ========================================================
//! 对应 Python `quant/universe/asset_score_v2.py`
//!
//! 三层职责:
//!   1. LongTerm Strength (主排序键):
//!      全历史 (eval_date < T, 严格排他防前视): PF + Expectancy + WinRate + Stability + SampleSize + MDD
//!      横截面 percentile rank 加权 -> L_score (0~100)
//!      percentile 公式: rank = (n_below - 1)/(n - 1) * 100.0
//!
//!   2. Recent Health (只淘汰不抬人):
//!      近 30D/60D: Exp + PF + Trend + 流动性百分位
//!      淘汰条件: exp < -0.3 或 pf < 0.7 或 trend < -0.15 或 vol_percentile < 50.0
//!      (2026-09-29: 成交额百分位阈值与 Python 对齐为 50.0; 旧注释 20.0 已废止)
//!
//!   3. ATR 链式重排:
//!      L_score 差 <= 5.0 (tie_range) 视作同档, 同档内按当日 ATR 百分位差 > 20% (pct_diff) 链式交换
//!
//!   4. No-Trade 断崖截断:
//!      L_score < 50.0 截断; 与前一名断崖差距 > 15.0 截断; 截取 Top pool_size (5).

use anyhow::Result;
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LongTermMetricsConfig {
    pub pf: f64,
    pub expectancy: f64,
    pub win_rate: f64,
    pub stability: f64,
    pub sample_size: f64,
    pub mdd: f64,
}

impl Default for LongTermMetricsConfig {
    // 权重必须与 Python 生产配置 (quant/universe/config.py ASSET_SCORE_V2
    // .long_term_metrics) 逐项一致。此前 expectancy 0.25 (Python 0.30)、
    // mdd 0.10 (Python 0.05), 导致 L_score 本身就是另一个数 ——
    // xnlh-ops rotate 选出的池与 Python 不同。
    fn default() -> Self {
        Self {
            pf: 0.25,
            expectancy: 0.30,
            win_rate: 0.15,
            stability: 0.15,
            sample_size: 0.10,
            mdd: 0.05,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RecentHealthConfig {
    pub min_exp_30d: f64,
    pub min_pf_30d: f64,
    pub max_decay_trend: f64,
    pub min_volume_percentile: f64,
    // T-74: 30D 交易样本不足时不得用 exp/pf 淘汰标的 (与 Python 同阈值)。
    // 09-15 插针退役后 30D 窗口内交易数由约 20 笔降至约 7 笔, 6~7 笔样本上
    // 一两笔亏损就能把期望打成负值 —— 那是噪声, 不是标的真实劣化。
    pub min_trades_30d: usize,
}

impl Default for RecentHealthConfig {
    // 必须与 Python (quant/universe/config.py .recent_health) 逐项一致。
    // 此前 min_exp_30d -0.3 (Python 0.0)、min_pf_30d 0.7 (Python 1.0)、
    // min_volume_percentile 50.0 (与 Python config.py:278 对齐; 旧值 20.0 已废止),
    // min_trades_30d 8 (T-74 小样本豁免, 与 Python 对齐)。
    fn default() -> Self {
        Self {
            min_exp_30d: 0.0,
            min_pf_30d: 1.0,
            max_decay_trend: -0.15,
            min_volume_percentile: 50.0,
            min_trades_30d: 8,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AssetScoreV2Config {
    pub pool_size: usize,
    pub strong_pool_size: usize,
    pub min_evals: usize,
    pub rotation_days: i64,
    pub production_pool_size: usize,
    pub long_term_metrics: LongTermMetricsConfig,
    pub recent_health: RecentHealthConfig,
    pub context_reorder_range: f64,
    pub context_pct_diff: f64,
    pub min_long_term_rank: f64,
    pub no_trade_gap: f64,
}

impl Default for AssetScoreV2Config {
    fn default() -> Self {
        Self {
            pool_size: 5,
            strong_pool_size: 30,
            min_evals: 2,
            rotation_days: 14,
            production_pool_size: 5,
            long_term_metrics: LongTermMetricsConfig::default(),
            recent_health: RecentHealthConfig::default(),
            context_reorder_range: 5.0,
            context_pct_diff: 20.0,
            min_long_term_rank: 40.0,
            no_trade_gap: 15.0,
        }
    }
}

/// 横截面 Percentile Rank: rank = (n_below - 1) / (n - 1) * 100.0
/// 与 Python _percentile_rank 100% 逐字对齐
pub fn percentile_rank(values: &[f64]) -> Vec<f64> {
    let n = values.len();
    if n == 0 {
        return Vec::new();
    }
    if n == 1 {
        return vec![50.0];
    }

    let mut sorted_vals = values.to_vec();
    sorted_vals.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));

    let mut ranks = Vec::with_capacity(n);
    for &v in values {
        // searchsorted side='right': 统计 <= v 的元素个数
        let n_below = sorted_vals.iter().filter(|&&x| x <= v).count();
        let r = (n_below as f64 - 1.0) / (n as f64 - 1.0) * 100.0;
        ranks.push(r);
    }
    ranks
}

#[derive(Debug, Clone)]
pub struct LongTermRaw {
    pub symbol: String,
    pub pf: f64,
    pub expectancy: f64,
    pub win_rate: f64,
    pub stability: f64,
    pub sample_size: f64,
    pub mdd: f64,
    pub n_evals: usize,
    pub n_positive: usize,
}

/// 计算全历史原始指标 (严格 eval_date < T 排他, 防前视)
pub fn compute_long_term_raw(
    conn: &Connection,
    symbol: &str,
    eval_date: &str,
) -> Result<Option<LongTermRaw>> {
    // 1. asset_scores: expectancy_30d, pf_30d
    let mut stmt = conn.prepare(
        "SELECT expectancy_30d, pf_30d
         FROM asset_scores
         WHERE symbol=?1 AND eval_date < ?2
         ORDER BY eval_date ASC",
    )?;

    let rows = stmt.query_map([symbol, eval_date], |r| {
        Ok((r.get::<_, Option<f64>>(0)?, r.get::<_, Option<f64>>(1)?))
    })?;

    let mut exps = Vec::new();
    let mut pfs = Vec::new();
    for row in rows {
        let (e, p) = row?;
        if let Some(exp) = e {
            exps.push(exp);
        }
        if let Some(pf) = p {
            if pf < 999.0 {
                pfs.push(pf);
            }
        }
    }

    if exps.is_empty() {
        return Ok(None);
    }

    let n_evals = exps.len();
    let n_positive = exps.iter().filter(|&&e| e > 0.0).count();

    // pf: 中位数
    let pf_median = if pfs.is_empty() {
        0.0
    } else {
        let mut sorted_pfs = pfs.clone();
        sorted_pfs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mid = sorted_pfs.len() / 2;
        if sorted_pfs.len() % 2 == 0 {
            (sorted_pfs[mid - 1] + sorted_pfs[mid]) / 2.0
        } else {
            sorted_pfs[mid]
        }
    };

    let avg_exp = exps.iter().sum::<f64>() / n_evals as f64;

    // 2. win_rate from rolling_eval
    let mut wr_stmt = conn.prepare(
        "SELECT win_rate FROM rolling_eval
         WHERE symbol=?1 AND window='30D' AND eval_date < ?2
         ORDER BY eval_date ASC",
    )?;
    let wr_rows = wr_stmt.query_map([symbol, eval_date], |r| r.get::<_, Option<f64>>(0))?;
    let mut wrs = Vec::new();
    for w in wr_rows {
        if let Some(val) = w? {
            wrs.push(val);
        }
    }
    let win_rate = if wrs.is_empty() {
        0.0
    } else {
        wrs.iter().sum::<f64>() / wrs.len() as f64
    };

    let positive_rate = if n_evals > 0 {
        n_positive as f64 / n_evals as f64
    } else {
        0.0
    };

    // 3. mdd from rolling_eval
    let mut mdd_stmt = conn.prepare(
        "SELECT mdd FROM rolling_eval
         WHERE symbol=?1 AND window='30D' AND eval_date < ?2
         ORDER BY eval_date ASC",
    )?;
    let mdd_rows = mdd_stmt.query_map([symbol, eval_date], |r| r.get::<_, Option<f64>>(0))?;
    let mut mdds = Vec::new();
    for m in mdd_rows {
        if let Some(val) = m? {
            mdds.push(val);
        }
    }
    let avg_mdd = if mdds.is_empty() {
        0.0
    } else {
        mdds.iter().sum::<f64>() / mdds.len() as f64
    };

    Ok(Some(LongTermRaw {
        symbol: symbol.to_string(),
        pf: pf_median,
        expectancy: avg_exp,
        win_rate,
        stability: positive_rate,
        sample_size: n_evals as f64,
        mdd: avg_mdd,
        n_evals,
        n_positive,
    }))
}

/// 横截面加权为 L_score (0~100)
pub fn compute_long_term_rank(raw_list: &[LongTermRaw], cfg: &AssetScoreV2Config) -> Vec<f64> {
    if raw_list.is_empty() {
        return Vec::new();
    }
    let n = raw_list.len();
    let pfs: Vec<f64> = raw_list.iter().map(|r| r.pf).collect();
    let exps: Vec<f64> = raw_list.iter().map(|r| r.expectancy).collect();
    let wrs: Vec<f64> = raw_list.iter().map(|r| r.win_rate).collect();
    let stabs: Vec<f64> = raw_list.iter().map(|r| r.stability).collect();
    let samples: Vec<f64> = raw_list.iter().map(|r| r.sample_size).collect();
    let mdds: Vec<f64> = raw_list.iter().map(|r| r.mdd).collect();

    let pf_ranks = percentile_rank(&pfs);
    let exp_ranks = percentile_rank(&exps);
    let wr_ranks = percentile_rank(&wrs);
    let stab_ranks = percentile_rank(&stabs);
    let sample_ranks = percentile_rank(&samples);
    let mdd_raw_ranks = percentile_rank(&mdds);
    let mdd_ranks: Vec<f64> = mdd_raw_ranks.into_iter().map(|r| 100.0 - r).collect(); // 越小越好

    let w = &cfg.long_term_metrics;
    let mut scores = Vec::with_capacity(n);
    for i in 0..n {
        let s = w.pf * pf_ranks[i]
            + w.expectancy * exp_ranks[i]
            + w.win_rate * wr_ranks[i]
            + w.stability * stab_ranks[i]
            + w.sample_size * sample_ranks[i]
            + w.mdd * mdd_ranks[i];
        scores.push((s * 10.0).round() / 10.0);
    }
    scores
}

#[derive(Debug, Clone)]
pub struct RecentHealthResult {
    pub passed: bool,
    pub exp_30d: Option<f64>,
    pub pf_30d: Option<f64>,
    pub trades_30d: Option<i64>,
    pub low_sample: bool,
    pub trend: f64,
    pub reason: String,
}

/// 一个符号在选股链路里的所有名字形式 (2026-09-29 修: XYZ- 门禁失明)。
///
/// universe.db 的 symbols 表存 HL 全名 (XYZ-NCLD), 而 alpha_os 的 ohlcv_1h
/// 存裸名 (NCLD); binance 时代的 USDT 后缀一并覆盖。修复前门禁
/// v_map.get(symbol) 对 XYZ- 前缀符号恒 None, 静默失效。
pub fn vol_key_variants(symbol: &str) -> Vec<String> {
    if symbol.is_empty() {
        return Vec::new();
    }
    let base = symbol.strip_suffix("USDT").unwrap_or(symbol);
    let mut out: Vec<String> = vec![
        symbol.to_string(),
        base.to_string(),
        format!("{}USDT", base),
    ];
    if let Some(stripped) = base.strip_prefix("XYZ-") {
        out.push(stripped.to_string());
        out.push(format!("{}USDT", stripped));
    } else {
        out.push(format!("XYZ-{}", base));
    }
    out.sort();
    out.dedup();
    out
}

/// 用 (宇宙名, 库侧名) 列表把库侧百分位补注册到宇宙侧名字 (2026-09-29 第二层修复)。
/// HL 短代码与 alpha_os 全名是两套名字 (XYZ-SKHX -> SKHYNIX), 仅靠前缀变体
/// 覆盖不到; universe.symbols.base_asset 存的正是库侧名字。
pub fn extend_vol_map_with_aliases(
    map: &mut HashMap<String, f64>,
    alias_rows: &[(String, Option<String>)],
) {
    for (u_sym, base) in alias_rows {
        let Some(base) = base else { continue };
        if u_sym.is_empty() || base.is_empty() {
            continue;
        }
        let Some(pct) = lookup_vol_pct(map, base) else {
            continue;
        };
        for key in vol_key_variants(u_sym) {
            map.insert(key, pct);
        }
    }
}

/// 按归一化形式查成交额百分位 (与 Python _lookup_vol_pct 同源)。
pub fn lookup_vol_pct(map: &HashMap<String, f64>, symbol: &str) -> Option<f64> {
    vol_key_variants(symbol)
        .iter()
        .find_map(|k| map.get(k).copied())
}

/// 按 Python asset_score_v2.run_scoring 的同源口径构造 24H 成交额百分位映射:
/// 每符号取最新 24 根 1H bar (ts <= eval_date 23:59:59) 的 sum(close*volume),
/// 全库按成交额排序后 idx/(n-1)*100; 键注册全部名字变体。
/// 查询失败返回 Err (与 Python 双源失败即中止选股的 fail-closed 口径一致)。
pub fn build_vol_percentile_map(
    kline_conn: &Connection,
    eval_date: &str,
) -> Result<HashMap<String, f64>, rusqlite::Error> {
    let cutoff = format!("{} 23:59:59", eval_date);
    let mut stmt = kline_conn.prepare(
        "SELECT symbol, sum(close * volume) as vol_24h
         FROM (
            SELECT symbol, close, volume,
                   row_number() over (partition by symbol order by ts desc) as rn
            FROM ohlcv_1h WHERE ts <= ?1
         )
         WHERE rn <= 24
         GROUP BY symbol",
    )?;
    let rows = stmt.query_map([cutoff], |r| {
        let sym: String = r.get(0)?;
        let vol: Option<f64> = r.get(1)?;
        Ok((sym, vol.unwrap_or(0.0)))
    })?;
    let mut vals: Vec<(String, f64)> = Vec::new();
    for r in rows {
        let (s, v) = r?;
        vals.push((s, v));
    }
    vals.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
    let n = vals.len();
    let mut map: HashMap<String, f64> = HashMap::new();
    if n > 1 {
        for (idx, (sym, _)) in vals.iter().enumerate() {
            let pct = idx as f64 / (n as f64 - 1.0) * 100.0;
            for key in vol_key_variants(sym) {
                map.insert(key, pct);
            }
        }
    }
    Ok(map)
}

/// 第二层 Recent Health 检查 (PASS / FAIL)
pub fn check_recent_health(
    conn: &Connection,
    symbol: &str,
    eval_date: &str,
    cfg: &AssetScoreV2Config,
    vol_percentile_map: Option<&HashMap<String, f64>>,
) -> Result<RecentHealthResult> {
    let th = &cfg.recent_health;

    // 1. 最近 30D rolling_eval (严格 < T)
    let mut stmt = conn.prepare(
        "SELECT expectancy, pf, trades
         FROM rolling_eval
         WHERE symbol=?1 AND window='30D' AND eval_date < ?2
         ORDER BY eval_date DESC
         LIMIT 1",
    )?;

    let mut rows = stmt.query([symbol, eval_date])?;
    let (exp_30d, pf_30d, trades_30d) = if let Some(row) = rows.next()? {
        (
            row.get::<_, Option<f64>>(0)?,
            row.get::<_, Option<f64>>(1)?,
            row.get::<_, Option<i64>>(2)?,
        )
    } else {
        (None, None, None)
    };

    // 2. Trend: 最近 5 次 30D expectancy 的简单线性回归斜率
    let mut hist_stmt = conn.prepare(
        "SELECT expectancy FROM rolling_eval
         WHERE symbol=?1 AND window='30D' AND eval_date < ?2
         ORDER BY eval_date DESC
         LIMIT 5",
    )?;
    let h_rows = hist_stmt.query_map([symbol, eval_date], |r| r.get::<_, Option<f64>>(0))?;
    let mut exps_desc = Vec::new();
    for r in h_rows {
        if let Some(val) = r? {
            exps_desc.push(val);
        }
    }

    let mut trend = 0.0;
    if exps_desc.len() >= 2 {
        let mut exps_asc = exps_desc;
        exps_asc.reverse(); // 时间正序
        let n = exps_asc.len() as f64;
        let x_mean = (n - 1.0) / 2.0;
        let y_mean = exps_asc.iter().sum::<f64>() / n;
        let mut num = 0.0;
        let mut den = 0.0;
        for (i, &y) in exps_asc.iter().enumerate() {
            let x = i as f64;
            num += (x - x_mean) * (y - y_mean);
            den += (x - x_mean).powi(2);
        }
        if den > 1e-9 {
            trend = num / den;
        }
    }

    let (Some(e30), Some(p30)) = (exp_30d, pf_30d) else {
        return Ok(RecentHealthResult {
            passed: false,
            exp_30d,
            pf_30d,
            trades_30d,
            low_sample: false,
            trend: (trend * 10000.0).round() / 10000.0,
            reason: "FAIL: no_30d_eval (insufficient history)".to_string(),
        });
    };

    let mut reasons = Vec::new();

    // T-74 (2026-09-20): 30D 交易笔数不足时, exp/pf 是统计噪声而非标的真实劣化,
    // 不得用作淘汰判据 (与 Python 同口径)。
    // clippy::match_like_matches_macro — 布尔判定用 matches! 表达
    let low_sample = matches!(
        (trades_30d, th.min_trades_30d),
        (Some(t), min_t) if min_t > 0 && (t as usize) < min_t
    );

    let note = if low_sample {
        let t_val = trades_30d.unwrap_or(0);
        format!(
            "[LOW_SAMPLE trades_30d={}<{}: exp/pf 判据豁免]",
            t_val, th.min_trades_30d
        )
    } else {
        if e30 < th.min_exp_30d {
            reasons.push(format!("exp_30d={:.3}<{}", e30, th.min_exp_30d));
        }
        if p30 < th.min_pf_30d {
            reasons.push(format!("pf_30d={:.2}<{}", p30, th.min_pf_30d));
        }
        String::new()
    };

    if trend < th.max_decay_trend {
        reasons.push(format!("trend={:.4}<{}", trend, th.max_decay_trend));
    }

    if th.min_volume_percentile > 0.0 {
        if let Some(v_map) = vol_percentile_map {
            // 2026-09-29: 归一化查找, 覆盖 XYZ- 全名/裸名/USDT 三种形式
            if let Some(sym_vol_pct) = lookup_vol_pct(v_map, symbol) {
                if sym_vol_pct < th.min_volume_percentile {
                    reasons.push(format!(
                        "vol_pctile={:.1}<{} (流动性不足)",
                        sym_vol_pct, th.min_volume_percentile
                    ));
                }
            } else {
                reasons.push("vol_pctile=None (无法获取成交额数据，拒绝准入)".to_string());
            }
        }
    }

    let passed = reasons.is_empty();
    let reason_str = if passed {
        if note.is_empty() {
            "PASS".to_string()
        } else {
            format!("PASS {}", note)
        }
    } else {
        let base = format!("FAIL: {}", reasons.join("; "));
        if note.is_empty() {
            base
        } else {
            format!("{}  {}", base, note)
        }
    };

    Ok(RecentHealthResult {
        passed,
        exp_30d: Some((e30 * 10000.0).round() / 10000.0),
        pf_30d: Some((p30 * 1000.0).round() / 1000.0),
        trades_30d,
        low_sample,
        trend: (trend * 10000.0).round() / 10000.0,
        reason: reason_str,
    })
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ScoredAsset {
    pub rank: usize,
    pub symbol: String,
    pub eval_date: String,
    pub l_score: f64,
    pub recent_health: String,
    pub atr_pct: f64,
    pub atr_percentile: f64,
    pub n_evals: usize,
}

/// 计算三层 AssetScore v2 完整评估 (与 Python compute_asset_scores 100% 同源)
pub fn compute_asset_scores(
    conn: &Connection,
    eval_date: &str,
    symbols_opt: Option<&[String]>,
    cfg_opt: Option<&AssetScoreV2Config>,
    vol_percentile_map: Option<&HashMap<String, f64>>,
) -> Result<Vec<ScoredAsset>> {
    let default_cfg = AssetScoreV2Config::default();
    let cfg = cfg_opt.unwrap_or(&default_cfg);

    // 1. 获取标的池
    let symbols: Vec<String> = match symbols_opt {
        Some(syms) => syms.to_vec(),
        None => {
            let mut stmt = conn.prepare("SELECT symbol FROM symbols ORDER BY symbol")?;
            let rows = stmt.query_map([], |r| r.get::<_, String>(0))?;
            rows.filter_map(|r| r.ok()).collect()
        }
    };

    // 2. Step 1: 全历史原始指标
    let mut raw_list = Vec::new();
    for sym in &symbols {
        if let Some(lt) = compute_long_term_raw(conn, sym, eval_date)? {
            if lt.n_evals >= cfg.min_evals {
                raw_list.push(lt);
            }
        }
    }

    if raw_list.is_empty() {
        return Ok(Vec::new());
    }

    // 3. Step 2: 横截面 percentile rank -> L_score
    let l_scores = compute_long_term_rank(&raw_list, cfg);
    struct Candidate {
        raw: LongTermRaw,
        l_score: f64,
        health: Option<RecentHealthResult>,
        atr_pct: f64,
        atr_percentile: f64,
    }

    let mut candidates: Vec<Candidate> = raw_list
        .into_iter()
        .zip(l_scores)
        .map(|(raw, l_score)| Candidate {
            raw,
            l_score,
            health: None,
            atr_pct: 0.0,
            atr_percentile: 50.0,
        })
        .collect();

    candidates.sort_by(|a, b| {
        b.l_score
            .partial_cmp(&a.l_score)
            .unwrap_or(std::cmp::Ordering::Equal)
    });

    // 4. Step 3: 取强者池 Top N (strong_pool_size = 30)
    let take_n = cfg.strong_pool_size.min(candidates.len());
    let strong_pool = candidates.drain(..take_n).collect::<Vec<_>>();

    // 5. 计算当日 ATR 百分位映射
    let mut atr_stmt =
        conn.prepare("SELECT symbol, atr_pct FROM context_features WHERE eval_date=?1")?;
    let atr_rows = atr_stmt.query_map([eval_date], |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, Option<f64>>(1)?))
    })?;
    let mut atr_map: HashMap<String, f64> = HashMap::new();
    let mut atr_vals = Vec::new();
    for r in atr_rows {
        let (sym, opt_atr) = r?;
        if let Some(val) = opt_atr {
            atr_vals.push((sym.clone(), val));
            atr_map.insert(sym, val);
        }
    }
    atr_vals.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
    let mut atr_percentile_map: HashMap<String, f64> = HashMap::new();
    let n_atr = atr_vals.len();
    if n_atr > 1 {
        for (idx, (sym, _)) in atr_vals.into_iter().enumerate() {
            let pct = (idx as f64) / ((n_atr - 1) as f64) * 100.0;
            atr_percentile_map.insert(sym, (pct * 10.0).round() / 10.0);
        }
    }

    // 6. Step 4: Recent Health 淘汰
    let mut survivors = Vec::new();
    for mut item in strong_pool {
        let h = check_recent_health(conn, &item.raw.symbol, eval_date, cfg, vol_percentile_map)?;
        let atr_pct = atr_map.get(&item.raw.symbol).copied().unwrap_or(0.0);
        let atr_p = atr_percentile_map
            .get(&item.raw.symbol)
            .copied()
            .unwrap_or(50.0);
        item.atr_pct = atr_pct;
        item.atr_percentile = atr_p;
        let pass = h.passed;
        item.health = Some(h);
        if pass {
            survivors.push(item);
        }
    }

    // 7. Step 5: ATR 链式重排
    survivors.sort_by(|a, b| {
        b.l_score
            .partial_cmp(&a.l_score)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let tie_range = cfg.context_reorder_range;
    let pct_diff = cfg.context_pct_diff;

    for i in 0..survivors.len().saturating_sub(1) {
        let mut j = i + 1;
        while j < survivors.len() && (survivors[i].l_score - survivors[j].l_score) <= tie_range {
            if survivors[j].atr_percentile > survivors[i].atr_percentile + pct_diff {
                survivors.swap(i, j);
            }
            j += 1;
        }
    }

    // 8. Step 6: No-Trade 断崖截断
    let mut final_items = Vec::new();
    for (i, cand) in survivors.into_iter().enumerate() {
        if cand.l_score < cfg.min_long_term_rank {
            break;
        }
        if i > 0 {
            let gap = final_items
                .last()
                .map(|c: &Candidate| c.l_score)
                .unwrap_or(0.0)
                - cand.l_score;
            if gap > cfg.no_trade_gap {
                break;
            }
        }
        final_items.push(cand);
    }

    let final_take = cfg.pool_size.min(final_items.len());
    let mut output = Vec::with_capacity(final_take);
    for (i, cand) in final_items.into_iter().take(final_take).enumerate() {
        output.push(ScoredAsset {
            rank: i + 1,
            symbol: cand.raw.symbol,
            eval_date: eval_date.to_string(),
            l_score: cand.l_score,
            recent_health: cand
                .health
                .map(|h| h.reason)
                .unwrap_or_else(|| "PASS".into()),
            atr_pct: cand.atr_pct,
            atr_percentile: cand.atr_percentile,
            n_evals: cand.raw.n_evals,
        });
    }

    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_percentile_rank_calculation() {
        let vals = vec![10.0, 20.0, 30.0, 40.0, 50.0];
        let r = percentile_rank(&vals);
        assert_eq!(r.len(), 5);
        assert!((r[0] - 0.0).abs() < 1e-6);
        assert!((r[1] - 25.0).abs() < 1e-6);
        assert!((r[2] - 50.0).abs() < 1e-6);
        assert!((r[3] - 75.0).abs() < 1e-6);
        assert!((r[4] - 100.0).abs() < 1e-6);
    }

    #[test]
    fn test_percentile_rank_single_value() {
        let vals = vec![42.0];
        let r = percentile_rank(&vals);
        assert_eq!(r, vec![50.0]);
    }

    #[test]
    fn test_recent_health_t74_low_sample_exemption() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE rolling_eval (
                symbol TEXT, eval_date TEXT, window TEXT, expectancy REAL, pf REAL, trades INTEGER
            );",
        )
        .unwrap();

        // 插入一条样本量不足 (trades=6 < 8), 且 exp < 0, pf < 1.0 的记录
        conn.execute(
            "INSERT INTO rolling_eval VALUES ('KORU', '2026-09-19', '30D', -0.5, 0.6, 6)",
            [],
        )
        .unwrap();

        let cfg = AssetScoreV2Config::default();
        let res = check_recent_health(&conn, "KORU", "2026-09-20", &cfg, None).unwrap();

        // 验证 T-74 规则: 样本不足 8 笔时豁免 exp/pf 淘汰判据
        assert!(res.low_sample);
        assert_eq!(res.trades_30d, Some(6));
        assert!(res.passed, "应通过 T-74 样本不足豁免: {}", res.reason);
        assert!(res.reason.contains("LOW_SAMPLE"));
    }

    // ---- 2026-09-29 成交额门禁键名失明 incident 回归 ----

    #[test]
    fn test_vol_key_variants_cover_all_forms() {
        let v = vol_key_variants("XYZ-NCLD");
        assert!(v.contains(&"XYZ-NCLD".to_string()));
        assert!(v.contains(&"NCLD".to_string()));
        assert!(v.contains(&"NCLDUSDT".to_string()));
        let v2 = vol_key_variants("NCLD");
        assert!(v2.contains(&"XYZ-NCLD".to_string()));
        let v3 = vol_key_variants("SNDKUSDT");
        assert!(v3.contains(&"SNDK".to_string()));
        assert!(v3.contains(&"XYZ-SNDK".to_string()));
        assert!(vol_key_variants("").is_empty());
    }

    #[test]
    fn test_lookup_vol_pct_cross_forms() {
        let mut m = HashMap::new();
        m.insert("NCLD".to_string(), 14.0);
        assert_eq!(lookup_vol_pct(&m, "XYZ-NCLD"), Some(14.0));
        let mut m2 = HashMap::new();
        m2.insert("XYZ-NCLD".to_string(), 37.0);
        assert_eq!(lookup_vol_pct(&m2, "NCLD"), Some(37.0));
        assert_eq!(lookup_vol_pct(&m, "XYZ-OTHER"), None);
    }

    #[test]
    fn test_build_vol_percentile_map_registers_variants() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, close REAL, volume REAL);",
        )
        .unwrap();
        // 两个符号: NCLD 成交额低, SNDK 成交额高; 各写 30 根
        for i in 0..30 {
            let ts = format!("2026-09-28 {:02}:00:00", i % 24);
            conn.execute(
                "INSERT INTO ohlcv_1h VALUES (?1, ?2, ?3, ?4)",
                rusqlite::params![ts, "NCLD", 10.0, 100.0],
            )
            .unwrap();
            conn.execute(
                "INSERT INTO ohlcv_1h VALUES (?1, ?2, ?3, ?4)",
                rusqlite::params![ts, "SNDK", 10.0, 10000.0],
            )
            .unwrap();
        }
        let m = build_vol_percentile_map(&conn, "2026-09-29").unwrap();
        // 裸名与 XYZ- 全名都必须有键
        assert!(m.contains_key("NCLD"));
        assert!(m.contains_key("XYZ-NCLD"));
        assert!(m.contains_key("SNDK"));
        // NCLD = 低成交额 -> 百分位 0; SNDK = 100
        assert_eq!(lookup_vol_pct(&m, "XYZ-NCLD"), Some(0.0));
        assert_eq!(lookup_vol_pct(&m, "XYZ-SNDK"), Some(100.0));
    }

    #[test]
    fn test_extend_vol_map_with_aliases() {
        // 第二层修复回归: 库侧名 (SKHYNIX) 的百分位必须补注册到宇宙侧名 (XYZ-SKHX)
        let mut m = HashMap::new();
        m.insert("SKHYNIX".to_string(), 90.0);
        let rows: Vec<(String, Option<String>)> = vec![
            ("XYZ-SKHX".to_string(), Some("SKHYNIX".to_string())),
            ("XYZ-BAD".to_string(), None),
            (String::new(), Some("SKHYNIX".to_string())),
        ];
        extend_vol_map_with_aliases(&mut m, &rows);
        assert_eq!(lookup_vol_pct(&m, "XYZ-SKHX"), Some(90.0));
        assert_eq!(lookup_vol_pct(&m, "SKHX"), Some(90.0));
        assert!(lookup_vol_pct(&m, "XYZ-BAD").is_none());
    }
    #[test]
    fn test_recent_health_volume_gate_fires_for_xyz_symbol() {
        // 回归: 修复前 Rust rotate 传 None + 键名不匹配, 门禁对 XYZ- 符号全失效
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE rolling_eval (
                symbol TEXT, eval_date TEXT, window TEXT, expectancy REAL, pf REAL, trades INTEGER
            );",
        )
        .unwrap();
        for (d, e) in [
            ("01", 0.010),
            ("08", 0.011),
            ("15", 0.012),
            ("22", 0.013),
            ("25", 0.014),
        ] {
            conn.execute(
                "INSERT INTO rolling_eval VALUES (?1, ?2, '30D', ?3, 1.5, 20)",
                rusqlite::params!["XYZ-NCLD", format!("2026-09-{}", d), e],
            )
            .unwrap();
        }
        let cfg = AssetScoreV2Config::default();

        // 库名裸名形式的映射表 (与线上同构): 低百分位必须 FAIL
        let mut low = HashMap::new();
        low.insert("NCLD".to_string(), 14.0);
        let r = check_recent_health(&conn, "XYZ-NCLD", "2026-09-29", &cfg, Some(&low)).unwrap();
        assert!(!r.passed, "低成交额百分位必须判 FAIL: {}", r.reason);
        assert!(
            r.reason.contains("vol_pctile=14.0<50"),
            "reason 应含流动性不足说明: {}",
            r.reason
        );

        // 高百分位不因流动性被踢
        let mut ok = HashMap::new();
        ok.insert("NCLD".to_string(), 70.0);
        let r2 = check_recent_health(&conn, "XYZ-NCLD", "2026-09-29", &cfg, Some(&ok)).unwrap();
        assert!(r2.passed, "高百分位不应被流动性门禁拦: {}", r2.reason);
    }

    #[test]
    fn test_recent_health_volume_gate_fails_when_symbol_missing() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE rolling_eval (
                symbol TEXT, eval_date TEXT, window TEXT, expectancy REAL, pf REAL, trades INTEGER
            );",
        )
        .unwrap();
        conn.execute(
            "INSERT INTO rolling_eval VALUES ('XYZ-NCLD', '2026-09-25', '30D', 0.014, 1.5, 20)",
            [],
        )
        .unwrap();
        let cfg = AssetScoreV2Config::default();
        let mut map = HashMap::new();
        map.insert("OTHERCO".to_string(), 80.0);
        let r = check_recent_health(&conn, "XYZ-NCLD", "2026-09-29", &cfg, Some(&map)).unwrap();
        assert!(!r.passed, "无成交额数据的标的必须拒入 (fail-closed)");
        assert!(r.reason.contains("无法获取成交额数据"));
    }
}
