//! xnlh-ops breadth — 面包度见顶拐点门禁 (P1-1)
//! ============================================================
//! 契约来源: quant/scripts/check_breadth.py (load_breadth / scan_cycles /
//! _resolve / state_asof / judge) — 本模块是其逐比特同源的 Rust 移植。
//!
//! 同源要点 (2026-09-17 P1-1 八项硬化):
//!   1. 覆盖率分子 = 当日有数据的全部框架标的 (含未成熟), 分母 = 合格标的 → cov 可 >1
//!      (对齐 Python `daily.notna().sum(axis=1) / n_raw_elig`)
//!   2. ma20 为**日历窗** rolling(20, min_periods=20): 20 个日历日内须全部有收盘,
//!      缺一日即 NaN → above=False (绝不用"最近 20 个有值"跨缺口回溯)
//!   3. 低波剔除: vol20 日历窗 returns rolling(20, min_periods=15).std();
//!      数据不足 → NaN → rank 不参与 → **保留** (对齐 pandas na_option='keep');
//!      rank(pct=True, method='first') 平局按列序 (= DB DISTINCT symbol 顺序)
//!   4. 恢复通道 1 首日 prev = b0 当日 B 值 (非 0.0 — 防过早恢复确认)
//!   5. 宇宙对齐 = hl_meta.json 动态过滤 (is_hip2 && 'XYZ-' 前缀, 清洁名;
//!      与 Python SymbolResolver 一致, **不过滤退市**); meta 缺失 → 空宇宙 →
//!      FAIL (fail-closed, 对齐 Python "空 close_frames → b 为空" 行为)
//!   6. 200 行门槛按**原始 symbol 原始行数**口径 (合并 base 前)
//!   7. 7 日 ref = 有效日序列 rolling(7).max() 含当日, min 7 点
//!   8. exclude_crypto 参数化 (include-crypto 时 min_sym_gate=50)
//!
//! 已知显式偏差 (仅错误路径, 正常判定路径零偏差):
//!   - 有效日 < 7 (ref 不可算): Python 产出 NaN (json 序列化会破坏引擎解析),
//!     此处 fail-closed 返回 FAIL
//!   - FAIL 原因文本在 hl_meta 缺失时附加提示 (引擎不消费 reason, 仅运维可读)

use anyhow::{Context, Result};
use chrono::{Duration, NaiveDate};
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::{Path, PathBuf};

// ---- 常数 (与 check_breadth.py 逐项一致) ----
pub const B_TREND: f64 = 0.45; // 条件①: 高位分界 (趋势态)
pub const B_DEEP: f64 = 0.55; // 条件③: depth 确认上限
pub const DROP_PP: f64 = 0.10; // 条件②: 7 日急坠定义 (pp)
pub const LOOKBACK_DAYS: usize = 7;
pub const MIN_HISTORY: usize = 30; // 上市满 30 个有数据日才计入合格
pub const B_COLD: f64 = 0.30; // 恢复前置: 真崩盘确认线
pub const CONFIRM_DEEP: usize = 2; // 深度通道连续确认天数
pub const CONFIRM_RISE: usize = 3; // 不再急坠通道连续确认天数
pub const MIN_SYMBOLS: usize = 50; // include-crypto 时的当日有效性地板
pub const MIN_SYMBOLS_EX_CRYPTO: usize = 35; // 排除 crypto 后的地板 (Python min_sym_gate)
pub const MIN_COVERAGE: f64 = 0.80; // 覆盖率地板 (防半冻结日假 B)
pub const EXCLUDE_LOW_VOL_PCT: f64 = 0.30; // 剔除全市场后 30% 低波防御标的
pub const MIN_BARS: usize = 200; // 初生标的门槛: 原始行数 (按原始 symbol 口径)

pub const CRYPTO_EXCLUSIONS: &[&str] = &[
    "BTC", "ETH", "SOL", "BNB", "DOGE", "XRP", "1000PEPE", "NEAR", "LINK", "ZEC", "PUMP", "HYPE",
    "RED", "EDEN", "CYS", "CLO", "BTW", "BSP", "FWDI", "VVV", "CRCL", "BMNR", "BNC", "AVAX", "SUI",
    "APT", "FET", "TAO", "RENDER", "BITO", "1000SHIB", "1000BONK", "WIF", "PEPE", "FLOKI", "SATS",
];

#[derive(Serialize, Deserialize, Debug, Clone)]
pub struct CyclePayload {
    pub trigger: String,
    pub below_30: Option<String>,
    pub rise: Option<String>,
    pub resume: Option<String>,
    pub min_b: f64,
}

#[derive(Serialize, Deserialize, Debug, Clone)]
pub struct BreadthJudgeResult {
    pub asof: Option<String>,
    pub day: Option<String>,
    pub n_elig: usize,
    pub b_now: Option<f64>,
    pub b_ref_7d: Option<f64>,
    pub drop_pp: Option<f64>,
    pub new_trigger: bool,
    pub state: String, // "ON" | "OFF" | "FAIL"
    pub cycle: Option<CyclePayload>,
    pub needs_human: bool,
    pub reason: Option<String>,
}

/// 格式化门禁状态翻转时的 Telegram HTML 告警消息 (T-OPS-24)
/// The coverage floor cannot see a partial refresh: symbols without history count in its numerator
/// and delisted ones stay in its denominator. The refresh's own failure list is direct evidence.
pub fn refresh_problem(attempted: usize, failed: usize) -> Option<String> {
    if attempted == 0 {
        return None;
    }
    let refreshed = attempted.saturating_sub(failed) as f64 / attempted as f64;
    (refreshed < MIN_COVERAGE).then(|| format!("全宇宙刷新失败 {failed}/{attempted} 个标的"))
}

/// Why today's result must not be written, if any.
pub fn not_judged_reason(
    refresh_error: Option<String>,
    res: &BreadthJudgeResult,
) -> Option<String> {
    refresh_error.or_else(|| {
        (res.state == "FAIL").then(|| res.reason.clone().unwrap_or_else(|| "未知原因".into()))
    })
}

pub fn format_gate_not_updated_message(reason: &str) -> String {
    format!(
        "⚠️ <b>面包度门禁今天没有更新</b>\n{}\n旧状态继续生效。超过 1 天仍未更新时，引擎停止开新仓；已有持仓照常出场。",
        crate::heartbeat::telegram_html(reason)
    )
}

pub fn format_breadth_flip_message(prev_state: &str, cur: &BreadthJudgeResult) -> String {
    let icon = match cur.state.as_str() {
        "OFF" => "🟢",
        "ON" => "🔴",
        _ => "⚠️",
    };
    let implication = match cur.state.as_str() {
        "OFF" => "<b>恢复开仓</b> (请关注第一笔成交)",
        "ON" => "<b>拦截开仓</b> (仅允许平仓/止盈止损)",
        _ => "<b>Fail-Closed 拦截开仓</b>",
    };
    let b_now_str = cur
        .b_now
        .map(|v| format!("{:.1}%", v * 100.0))
        .unwrap_or_else(|| "N/A".to_string());
    let b_ref_str = cur
        .b_ref_7d
        .map(|v| format!("{:.1}%", v * 100.0))
        .unwrap_or_else(|| "N/A".to_string());
    let drop_pp_str = cur
        .drop_pp
        .map(|v| format!("{:+.1}pp", v))
        .unwrap_or_else(|| "N/A".to_string());
    let asof_str = cur.asof.as_deref().unwrap_or("N/A");

    let mut msg = format!(
        "{icon} <b>【面包度门禁状态翻转: {cur_state}】</b>\n\n\
        状态变动: <code>{prev_state}</code> ➔ <b>{cur_state}</b>\n\
        交易影响: {implication}\n\
        最新指标: B={b_now_str}, 7日高点={b_ref_str}, 跌幅={drop_pp_str}, 合格标的={n_elig}\n\
        数据截面 (asof): <code>{asof_str}</code>",
        icon = icon,
        cur_state = cur.state,
        prev_state = prev_state,
        implication = implication,
        b_now_str = b_now_str,
        b_ref_str = b_ref_str,
        drop_pp_str = drop_pp_str,
        n_elig = cur.n_elig,
        asof_str = asof_str,
    );

    if let Some(r) = &cur.reason {
        let escaped = r
            .replace('&', "&amp;")
            .replace('<', "&lt;")
            .replace('>', "&gt;");
        msg.push_str(&format!("\n原因: {}", escaped));
    }
    if cur.needs_human {
        msg.push_str("\n⚠ <b>提示: 活跃已超 7 天无恢复 — 需人工重判</b>");
    }

    msg
}

/// 判定是否应触发门禁状态翻转告警 (T-OPS-24)
/// - 首次运行 (prev_state 为 None 或空) -> false (防上线首跑假警)
/// - 新旧状态相同 -> false (无翻转)
/// - 新旧状态不同且有有效旧状态 -> true (触发翻转)
pub fn should_alert_breadth_flip(prev_state: Option<&str>, cur_state: &str) -> bool {
    match prev_state {
        Some(prev) => !prev.is_empty() && prev != cur_state,
        None => false,
    }
}

#[derive(Debug, Clone)]
struct BreadthCycle {
    trigger: NaiveDate,
    below: Option<NaiveDate>,
    rise: Option<NaiveDate>,
    resume: Option<NaiveDate>,
    min_b: f64,
}

/// 判定选项 (与 Python judge() 参数一一对应)
pub struct JudgeOptions {
    pub day: Option<NaiveDate>,
    pub exclude_low_vol_pct: f64,
    pub exclude_crypto: bool,
    pub align_universe: bool,
    pub hl_meta_path: Option<PathBuf>,
}

impl Default for JudgeOptions {
    fn default() -> Self {
        Self {
            day: None,
            exclude_low_vol_pct: EXCLUDE_LOW_VOL_PCT,
            exclude_crypto: true,
            align_universe: true,
            hl_meta_path: None,
        }
    }
}

/// 宇宙上下文: filter=None 表示不对齐 (单测/合成宇宙路径);
/// Some(set) 表示对齐 (空集 = meta 不可用 → 全排除 → fail-closed)
struct UniverseCtx {
    filter: Option<BTreeSet<String>>,
    hint: Option<String>,
}

struct Computed {
    data_end: Option<String>,
    b: BTreeMap<NaiveDate, f64>,
    n_elig: BTreeMap<NaiveDate, usize>,
    ref_map: BTreeMap<NaiveDate, f64>,
    cycles: Vec<BreadthCycle>,
    hint: Option<String>,
}

// ==========================================
// 公开入口
// ==========================================

pub fn judge_breadth(alpha_db: &Path, opts: &JudgeOptions) -> Result<BreadthJudgeResult> {
    let conn = Connection::open(alpha_db)
        .with_context(|| format!("打开 alpha_os 数据库失败: {}", alpha_db.display()))?;
    let ctx = resolve_universe(opts, alpha_db);
    judge_on(&conn, opts, &ctx)
}

/// 历史全部触发/恢复周期 (--history, 对齐 Python --history 输出语义)
pub fn breadth_history(alpha_db: &Path, opts: &JudgeOptions) -> Result<Vec<CyclePayload>> {
    let conn = Connection::open(alpha_db)
        .with_context(|| format!("打开 alpha_os 数据库失败: {}", alpha_db.display()))?;
    let ctx = resolve_universe(opts, alpha_db);
    let comp = compute_on(&conn, opts, &ctx)?;
    Ok(comp.cycles.iter().map(to_cycle_payload).collect())
}

/// 全序列导出 (对账工具用): 每个有效日 (日期, B, n_elig, 7 日内高点 ref)
pub fn breadth_series(
    alpha_db: &Path,
    opts: &JudgeOptions,
) -> Result<Vec<(NaiveDate, f64, usize, Option<f64>)>> {
    let conn = Connection::open(alpha_db)
        .with_context(|| format!("打开 alpha_os 数据库失败: {}", alpha_db.display()))?;
    let ctx = resolve_universe(opts, alpha_db);
    let comp = compute_on(&conn, opts, &ctx)?;
    Ok(comp
        .b
        .keys()
        .map(|&d| {
            (
                d,
                comp.b[&d],
                comp.n_elig.get(&d).copied().unwrap_or(0),
                comp.ref_map.get(&d).copied(),
            )
        })
        .collect())
}

// ==========================================
// 宇宙对齐 (hl_meta.json, 对齐 SymbolResolver.list_hip2_symbols + is_stock)
// ==========================================

fn resolve_universe(opts: &JudgeOptions, alpha_db: &Path) -> UniverseCtx {
    if !opts.align_universe {
        return UniverseCtx {
            filter: None,
            hint: None,
        };
    }
    let mut cands: Vec<PathBuf> = Vec::new();
    if let Some(p) = &opts.hl_meta_path {
        cands.push(p.clone());
    } else {
        if let Some(par) = alpha_db.parent() {
            cands.push(par.join("hl_meta.json"));
        }
        cands.push(PathBuf::from("quant/data/hl_meta.json"));
        cands.push(PathBuf::from("data/hl_meta.json"));
    }
    for p in &cands {
        if !p.exists() {
            continue;
        }
        return match std::fs::read_to_string(p)
            .ok()
            .and_then(|s| parse_hip2_universe(&s))
        {
            Some(uni) => UniverseCtx {
                filter: Some(uni),
                hint: None,
            },
            None => UniverseCtx {
                filter: Some(BTreeSet::new()),
                hint: Some(format!("hl_meta.json 解析失败: {}", p.display())),
            },
        };
    }
    UniverseCtx {
        filter: Some(BTreeSet::new()),
        hint: Some(format!(
            "hl_meta.json 未找到 (候选: {})",
            cands
                .iter()
                .map(|p| p.display().to_string())
                .collect::<Vec<_>>()
                .join(", ")
        )),
    }
}

/// 解析 hl_meta.json → HIP-2 股票清洁名集合。
/// 语义对齐 SymbolResolver: is_hip2 显式键优先, 否则默认 `name 以 XYZ- 开头 || dex != main`;
/// 收录条件 = is_hip2 && name 以 'XYZ-' 开头; **不过滤 is_delisted** (与 Python 一致)。
fn parse_hip2_universe(content: &str) -> Option<BTreeSet<String>> {
    let val: serde_json::Value = serde_json::from_str(content).ok()?;
    let mut uni = BTreeSet::new();
    // 形态一: symbols 为非空 dict (现行 hl_meta.json)
    let records: Vec<&serde_json::Value> = match val.get("symbols").and_then(|s| s.as_object()) {
        Some(obj) if !obj.is_empty() => obj.values().collect(),
        _ => val
            .get("records")
            .and_then(|r| r.as_array())
            .map(|a| a.iter().collect())
            .unwrap_or_default(),
    };
    for rec in records {
        let name = rec.get("name").and_then(|n| n.as_str()).unwrap_or("");
        if name.is_empty() {
            continue;
        }
        let dex = rec.get("dex").and_then(|d| d.as_str()).unwrap_or("main");
        let is_hip2 = rec
            .get("is_hip2")
            .and_then(|b| b.as_bool())
            .unwrap_or(name.starts_with("XYZ-") || dex != "main");
        if is_hip2 && name.starts_with("XYZ-") {
            uni.insert(name.replace("XYZ-", "").replace("USDT", ""));
        }
    }
    Some(uni)
}

// ==========================================
// 核心计算
// ==========================================

fn judge_on(
    conn: &Connection,
    opts: &JudgeOptions,
    ctx: &UniverseCtx,
) -> Result<BreadthJudgeResult> {
    let mut res = BreadthJudgeResult {
        asof: None,
        day: None,
        n_elig: 0,
        b_now: None,
        b_ref_7d: None,
        drop_pp: None,
        new_trigger: false,
        state: "FAIL".to_string(),
        cycle: None,
        needs_human: false,
        reason: None,
    };

    let comp = compute_on(conn, opts, ctx)?;
    res.asof = comp.data_end.clone();

    if comp.b.is_empty() {
        let mut reason = "面包度数据不足 (合格标的 <35 或覆盖 <80%)".to_string();
        if let Some(h) = &comp.hint {
            reason.push_str(&format!(" [{}]", h));
        }
        res.reason = Some(reason);
        return Ok(res);
    }

    let target_day = match opts.day {
        Some(d) => d,
        None => comp
            .data_end
            .as_deref()
            .and_then(|s| {
                s.get(..10)
                    .and_then(|day| NaiveDate::parse_from_str(day, "%Y-%m-%d").ok())
            })
            .unwrap_or_else(|| *comp.b.keys().last().unwrap()),
    };
    res.day = Some(target_day.format("%Y-%m-%d").to_string());

    let Some(&b_now) = comp.b.get(&target_day) else {
        res.reason = Some(format!(
            "{} 当日不可判 (宇宙未成熟/覆盖不足, 数据未刷新?)",
            target_day.format("%Y-%m-%d")
        ));
        return Ok(res);
    };
    let Some(&b_ref) = comp.ref_map.get(&target_day) else {
        // 防御性偏差 (见模块头注释): Python 此处产出 NaN, 会破坏下游 JSON 消费
        res.reason = Some(format!(
            "{} 有效日不足 {} 个, 无法计算 7 日内高点",
            target_day.format("%Y-%m-%d"),
            LOOKBACK_DAYS
        ));
        return Ok(res);
    };

    let drop = b_now - b_ref;
    res.n_elig = comp.n_elig.get(&target_day).copied().unwrap_or(0);
    res.b_now = Some(round4(b_now));
    res.b_ref_7d = Some(round4(b_ref));
    res.drop_pp = Some(round1(drop * 100.0));
    res.new_trigger = b_now >= B_TREND && drop <= -DROP_PP && b_now <= B_DEEP;

    match state_asof(&comp.cycles, target_day) {
        Some(c) => {
            res.state = "ON".to_string();
            res.cycle = Some(to_cycle_payload(c));
            res.needs_human = (target_day - c.trigger).num_days() > 7 && c.resume.is_none();
        }
        None => res.state = "OFF".to_string(),
    }
    Ok(res)
}

fn compute_on(conn: &Connection, opts: &JudgeOptions, ctx: &UniverseCtx) -> Result<Computed> {
    let data_end: Option<String> = conn
        .query_row("SELECT max(ts) FROM ohlcv_1h", [], |r| r.get(0))
        .ok();

    // ---- 1. 装载框架标的 (两段查询与 Python 完全同款:
    //      DISTINCT symbol 顺序 = pandas DataFrame 列序 = rank(method='first') 平局契约;
    //      逐原始 symbol 的行序 = 幂等去重 keep-last 契约) ----
    let mut sym_stmt = conn.prepare("SELECT DISTINCT symbol FROM ohlcv_1h")?;
    let raw_syms: Vec<String> = sym_stmt
        .query_map([], |r| r.get::<_, String>(0))?
        .collect::<std::result::Result<_, _>>()?;

    let mut bar_stmt = conn.prepare("SELECT ts, close FROM ohlcv_1h WHERE symbol = ?1")?;
    let mut base_hourly: HashMap<String, BTreeMap<String, f64>> = HashMap::new();
    let mut col_order: Vec<String> = Vec::new();

    for raw in &raw_syms {
        let base = raw.replace("XYZ-", "").replace("USDT", "");
        if let Some(uni) = &ctx.filter {
            if !uni.contains(&base) {
                continue;
            }
        }
        if opts.exclude_crypto
            && (CRYPTO_EXCLUSIONS.contains(&base.as_str())
                || CRYPTO_EXCLUSIONS.contains(&raw.as_str()))
        {
            continue;
        }
        let rows: Vec<(String, f64)> = bar_stmt
            .query_map(params![raw], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, f64>(1)?))
            })?
            .collect::<std::result::Result<_, _>>()?;
        if rows.len() < MIN_BARS {
            continue; // 原始行数口径 (合并 base 之前)
        }
        if !base_hourly.contains_key(&base) {
            col_order.push(base.clone());
        }
        let entry = base_hourly.entry(base).or_default();
        for (ts, c) in rows {
            entry.insert(hour_key(&ts), c); // 同小时后写覆盖 = keep last
        }
    }

    // ---- 2. 日频化: 每自然日取最后一根 1H close ----
    let mut sym_daily: HashMap<String, BTreeMap<NaiveDate, f64>> = HashMap::new();
    let mut all_dates: BTreeSet<NaiveDate> = BTreeSet::new();
    for base in &col_order {
        let dm = sym_daily.entry(base.clone()).or_default();
        for (hk, c) in &base_hourly[base] {
            if let Some(Ok(d)) = hk
                .get(..10)
                .map(|day| NaiveDate::parse_from_str(day, "%Y-%m-%d"))
            {
                dm.insert(d, *c); // 小时升序迭代 → 当日最后 hour 胜出
                all_dates.insert(d);
            }
        }
    }

    let min_sym_gate = if opts.exclude_crypto {
        MIN_SYMBOLS_EX_CRYPTO
    } else {
        MIN_SYMBOLS
    };
    let eff_min_symbols = if opts.exclude_low_vol_pct > 0.0 {
        (min_sym_gate as f64 * (1.0 - opts.exclude_low_vol_pct)) as usize
    } else {
        min_sym_gate
    };

    // ---- 3. 逐日计算 B (只在"至少一个标的有数据"的日期上评估;
    //      全宇宙无数据的日历日在 pandas 中 cov=0 必然无效, 等价跳过) ----
    let mut b: BTreeMap<NaiveDate, f64> = BTreeMap::new();
    let mut n_elig_map: BTreeMap<NaiveDate, usize> = BTreeMap::new();

    for d in &all_dates {
        // 合格标的: 截至 d 累计有数据天数 >= 30 (保持列序)
        let elig: Vec<&String> = col_order
            .iter()
            .filter(|base| sym_daily[*base].range(..=*d).count() >= MIN_HISTORY)
            .collect();
        let n_raw_elig = elig.len();
        if n_raw_elig < min_sym_gate {
            continue;
        }
        // 覆盖率分子 = 当日有数据的全部框架标的 (含未成熟) — 对齐 daily.notna().sum(axis=1)
        let present = col_order
            .iter()
            .filter(|base| sym_daily[*base].contains_key(d))
            .count();
        if (present as f64) / (n_raw_elig as f64) < MIN_COVERAGE {
            continue;
        }

        // 低波剔除: vol20 不足 → NaN → 不参与 rank → 保留
        let kept: Vec<&String> = if opts.exclude_low_vol_pct > 0.0 {
            let mut vols: Vec<(usize, f64)> = Vec::new(); // (elig 下标, vol)
            for (i, base) in elig.iter().enumerate() {
                if let Some(v) = vol20(&sym_daily[*base], *d) {
                    vols.push((i, v));
                }
            }
            let n = vols.len();
            if n == 0 {
                elig.clone()
            } else {
                // 稳定排序: 平局保持列序 = rank(method='first')
                vols.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
                let mut low_idx = vec![false; elig.len()];
                for (rank, (i, _)) in vols.iter().enumerate() {
                    if (rank + 1) as f64 / n as f64 <= opts.exclude_low_vol_pct {
                        low_idx[*i] = true;
                    }
                }
                elig.iter()
                    .enumerate()
                    .filter(|(i, _)| !low_idx[*i])
                    .map(|(_, b)| *b)
                    .collect()
            }
        } else {
            elig.clone()
        };

        let n_elig = kept.len();
        if n_elig < eff_min_symbols || n_elig <= 10 {
            continue;
        }

        // 站上 20 日线: 日历窗 20 日全满才有 ma20 (缺一日 → NaN → 不 above)
        let mut above = 0usize;
        for base in &kept {
            let dm = &sym_daily[*base];
            let Some(&today) = dm.get(d) else { continue };
            let mut closes: Vec<f64> = Vec::with_capacity(20);
            // 时间正序 (d-19 → d) 收集, Neumaier 补偿求和 — 与 pandas rolling.mean
            // 位级一致 (朴素求和在 px == ma20 精确相等日翻转判定, 2026-07-01 EWT 实证)
            for k in (0..20i64).rev() {
                match dm.get(&(*d - Duration::days(k))) {
                    Some(&c) => closes.push(c),
                    None => break,
                }
            }
            if closes.len() == 20 {
                let sma = neumaier_sum(closes.iter().copied()) / 20.0;
                if today > sma {
                    above += 1;
                }
            }
        }

        b.insert(*d, above as f64 / n_elig as f64);
        n_elig_map.insert(*d, n_elig);
    }

    // ---- 4. 7 日内最高 B (有效日序列 rolling(7).max, 含当日, min 7 点) ----
    let b_vec: Vec<(NaiveDate, f64)> = b.iter().map(|(&d, &v)| (d, v)).collect();
    let mut ref_map: BTreeMap<NaiveDate, f64> = BTreeMap::new();
    for i in (LOOKBACK_DAYS - 1)..b_vec.len() {
        let w = &b_vec[i + 1 - LOOKBACK_DAYS..=i];
        let max_b = w.iter().map(|(_, v)| *v).fold(f64::NEG_INFINITY, f64::max);
        ref_map.insert(w.last().unwrap().0, max_b);
    }

    // ---- 5. 全历史周期扫描 ----
    let cycles = scan_cycles(&b, &ref_map);

    Ok(Computed {
        data_end,
        b,
        n_elig: n_elig_map,
        ref_map,
        cycles,
        hint: ctx.hint.clone(),
    })
}

/// ts → 小时整点键 (等价 pandas index.floor('h')); 兼容 'T' 分隔符
fn hour_key(ts: &str) -> String {
    let norm = ts.trim().replace('T', " ");
    if let Some(hour) = norm.get(..13) {
        format!("{}:00:00", hour)
    } else {
        norm
    }
}

/// Neumaier 补偿求和 — 与 pandas 2.x rolling 内核的补偿求和位级一致。
/// 浮点加法非结合: 朴素求和在 px == ma20 精确相等的Knife-edge日会翻转 above 判定
/// (2026-07-01 EWT 实证: 朴素=...72 vs pandas=...70, px=...71)。
fn neumaier_sum(iter: impl Iterator<Item = f64>) -> f64 {
    let mut sum = 0.0f64;
    let mut comp = 0.0f64;
    for v in iter {
        let t = sum + v;
        if sum.abs() >= v.abs() {
            comp += (sum - t) + v;
        } else {
            comp += (v - t) + sum;
        }
        sum = t;
    }
    sum + comp
}

/// vol20 = returns.rolling(20, min_periods=15).std()
/// returns(x) 需 x 与 x-1 两个**日历日**均有收盘; 样本 std (ddof=1), 补偿求和;
/// 返回 None = NaN (数据不足/含 inf) → 调用方保留该标的 (na_option='keep')
fn vol20(dm: &BTreeMap<NaiveDate, f64>, d: NaiveDate) -> Option<f64> {
    let mut rets: Vec<f64> = Vec::new();
    for k in (0..20i64).rev() {
        let x = d - Duration::days(k);
        let prev = x - Duration::days(1);
        if let (Some(&c1), Some(&c0)) = (dm.get(&x), dm.get(&prev)) {
            if c0 == 0.0 {
                if c1 > 0.0 {
                    rets.push(f64::INFINITY); // c1/0 = +inf → std 必 NaN → 保留
                }
                // 0/0 = NaN → 不计入 (对齐 pandas 非 NaN 计数口径)
            } else {
                rets.push((c1 - c0) / c0);
            }
        }
    }
    if rets.len() < 15 {
        return None;
    }
    let n = rets.len() as f64;
    let mean = neumaier_sum(rets.iter().copied()) / n;
    let var = neumaier_sum(rets.iter().map(|r| (r - mean).powi(2))) / (n - 1.0);
    let std = var.sqrt();
    if std.is_finite() {
        Some(std)
    } else {
        None
    }
}

// ==========================================
// 门禁状态机 (scan_cycles / _resolve / state_asof)
// ==========================================

fn scan_cycles(
    b_map: &BTreeMap<NaiveDate, f64>,
    ref_map: &BTreeMap<NaiveDate, f64>,
) -> Vec<BreadthCycle> {
    let mut trigger_days = Vec::new();
    for (&d, &b) in b_map {
        if let Some(&ref_b) = ref_map.get(&d) {
            let drop = b - ref_b;
            if b >= B_TREND && drop <= -DROP_PP && b <= B_DEEP {
                trigger_days.push(d);
            }
        }
    }

    let mut cycles: Vec<BreadthCycle> = Vec::new();
    for t in trigger_days {
        if let Some(prev) = cycles.last() {
            if prev.resume.is_none() || Some(t) < prev.resume {
                continue; // 门禁仍活跃: 同一轮灾难的延续触发
            }
        }
        let post: Vec<(NaiveDate, f64)> = b_map.range(t..).map(|(&d, &b)| (d, b)).collect();
        let (below, rise, min_b) = resolve_recovery(&post);
        let resume = rise.map(|r| r + Duration::days(1));
        cycles.push(BreadthCycle {
            trigger: t,
            below,
            rise,
            resume,
            min_b,
        });
    }
    cycles
}

/// 双通道恢复判定 (对齐 Python _resolve):
/// 通道 1 (深度): 首次跌破 30% 后, 自最低点回升 >= 10pp 且为真实上行, 连续 2 日确认
/// 通道 2 (不再急坠): 7 日回撤修复至 -10pp 内 且 B >= 45%, 连续 3 日确认
fn resolve_recovery(post: &[(NaiveDate, f64)]) -> (Option<NaiveDate>, Option<NaiveDate>, f64) {
    if post.is_empty() {
        return (None, None, 0.0);
    }
    let min_b = post.iter().map(|(_, b)| *b).fold(1.0f64, f64::min);
    let below_idx = post.iter().position(|(_, b)| *b < B_COLD);
    let below_day = below_idx.map(|i| post[i].0);

    let mut candidates: Vec<(NaiveDate, Option<NaiveDate>)> = Vec::new();

    // 通道 1: 深度崩盘
    if let Some(bi) = below_idx {
        let b0 = post[bi].0;
        let b0_val = post[bi].1; // P1-1 修复: 首日 prev = b0 当日 B
                                 // 包含 b0 本身: 跌破 30% 当日往往就是真实最低点 (如 2026-09-15 的 26.5%),
                                 // 若只取 post.index > b0, 会把反弹首日错当成 low, 吞掉第 1 天确认
        let seg_with_b0: Vec<(NaiveDate, f64)> =
            post.iter().filter(|(d, _)| *d >= b0).copied().collect();
        let mut low = if seg_with_b0.is_empty() {
            min_b
        } else {
            seg_with_b0.iter().map(|(_, b)| *b).fold(1.0f64, f64::min)
        };
        let seg: Vec<(NaiveDate, f64)> = post.iter().filter(|(d, _)| *d > b0).copied().collect();
        let mut run = 0usize;
        for i in 0..seg.len() {
            let (d, v) = seg[i];
            let prev_v = if i > 0 { seg[i - 1].1 } else { b0_val };
            if v >= low + DROP_PP && v > prev_v {
                run += 1;
                if run >= CONFIRM_DEEP {
                    candidates.push((d, Some(b0)));
                    break;
                }
            } else {
                run = 0;
                low = low.min(v);
            }
        }
    }

    // 通道 2: 不再急坠
    let mut run = 0usize;
    for i in (LOOKBACK_DAYS - 1)..post.len() {
        let (d, v) = post[i];
        let w = &post[i + 1 - LOOKBACK_DAYS..=i];
        let ref_b = w.iter().map(|(_, b)| *b).fold(f64::NEG_INFINITY, f64::max);
        if v >= B_TREND && (v - ref_b) > -DROP_PP {
            run += 1;
            if run >= CONFIRM_RISE {
                candidates.push((d, None));
                break;
            }
        } else {
            run = 0;
        }
    }

    if candidates.is_empty() {
        return (below_day, None, min_b);
    }
    candidates.sort_by_key(|c| c.0);
    let (rise_d, b0) = candidates[0];
    (b0, Some(rise_d), min_b)
}

fn state_asof(cycles: &[BreadthCycle], day: NaiveDate) -> Option<&BreadthCycle> {
    cycles
        .iter()
        .filter(|c| c.trigger <= day && (c.resume.is_none() || c.resume.unwrap() > day))
        .last()
}

// ==========================================
// 辅助
// ==========================================

fn to_cycle_payload(c: &BreadthCycle) -> CyclePayload {
    CyclePayload {
        trigger: c.trigger.format("%Y-%m-%d").to_string(),
        below_30: c.below.map(|d| d.format("%Y-%m-%d").to_string()),
        rise: c.rise.map(|d| d.format("%Y-%m-%d").to_string()),
        resume: c.resume.map(|d| d.format("%Y-%m-%d").to_string()),
        min_b: round4(c.min_b),
    }
}

fn round4(x: f64) -> f64 {
    (x * 10000.0).round() / 10000.0
}

fn round1(x: f64) -> f64 {
    (x * 10.0).round() / 10.0
}

// ==========================================
// 单元测试 (P1-5 对账前的算法级防线)
// ==========================================

#[cfg(test)]
mod tests {
    use super::*;

    fn mkconn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE ohlcv_1h (symbol TEXT NOT NULL, ts TEXT NOT NULL, close REAL NOT NULL)",
        )
        .unwrap();
        conn
    }

    /// 2026-01-01 起的第 n 天
    fn d(n: i64) -> NaiveDate {
        NaiveDate::from_ymd_opt(2026, 1, 1).unwrap() + Duration::days(n - 1)
    }

    /// 一天 24 根小时线 (同价) — 满足 200 原始行门槛
    fn put_day(conn: &Connection, sym: &str, day: NaiveDate, close: f64) {
        for h in 0..24 {
            let ts = format!("{} {:02}:00:00", day.format("%Y-%m-%d"), h);
            conn.execute(
                "INSERT INTO ohlcv_1h (symbol, ts, close) VALUES (?1, ?2, ?3)",
                params![sym, ts, close],
            )
            .unwrap();
        }
    }

    fn no_align() -> UniverseCtx {
        UniverseCtx {
            filter: None,
            hint: None,
        }
    }

    fn opts(day: Option<NaiveDate>) -> JudgeOptions {
        JudgeOptions {
            day,
            exclude_low_vol_pct: 0.0,
            exclude_crypto: true,
            align_universe: false,
            hl_meta_path: None,
        }
    }

    // ---- 纯状态机: 通道 1 首日 prev = b0 当日 B (P1-1 核心修复) ----
    #[test]
    fn test_deep_channel_first_day_prev_is_b0() {
        // seg = [0.26, 0.28, 0.15, 0.30, 0.31], b0=0.29, low=0.15
        // d3(0.26) ≥ low+0.10 但 0.26 < b0(0.29) → 正确实现不确认 (reset);
        // 旧 bug (prev=0.0) 会在 d3 计 run=1 → 与 d4 连成 2 → 提前在 d4 恢复。
        // 正确路径: d4 run=1 → d5(0.15) reset → d6 run=1 → d7 run=2 → rise=d7
        let post = vec![
            (d(1), 0.50),
            (d(2), 0.29),
            (d(3), 0.26),
            (d(4), 0.28),
            (d(5), 0.15),
            (d(6), 0.30),
            (d(7), 0.31),
        ];
        let (below, rise, min_b) = resolve_recovery(&post);
        assert_eq!(below, Some(d(2)));
        assert_eq!(
            rise,
            Some(d(7)),
            "首日 0.26<b0(0.29) 不得确认; 旧 bug 会给 d(4)"
        );
        assert!((min_b - 0.15).abs() < 1e-9);
    }

    // ---- 纯状态机: 触发三条件边界 (45%/55%/-10pp 全闭区间, 独立控制 ref) ----
    #[test]
    fn test_trigger_boundaries() {
        let trig = |b: f64, r: f64| -> usize {
            let mut bm = BTreeMap::new();
            bm.insert(d(8), b);
            let mut rm = BTreeMap::new();
            rm.insert(d(8), r);
            scan_cycles(&bm, &rm).len()
        };
        assert_eq!(
            trig(0.45, 0.55),
            1,
            "B=45% 且 drop 恰 -10pp → 触发 (①②边界)"
        );
        assert_eq!(trig(0.55, 0.66), 1, "B=55% 且 drop -11pp → 触发 (③上界; ref=0.65 时浮点 drop=-0.0999...98 不触发, Python 同)");
        assert_eq!(trig(0.44, 0.55), 0, "B<45% 不触发 (①)");
        assert_eq!(trig(0.56, 0.67), 0, "B>55% 不触发 (③)");
        assert_eq!(trig(0.46, 0.55), 0, "drop -9pp 不触发 (②)");
    }

    // ---- 纯状态机: 深度通道完整周期 + 延续触发合并 ----
    #[test]
    fn test_deep_channel_cycle_and_merge() {
        let mut bm = BTreeMap::new();
        for i in 1..=7 {
            bm.insert(d(i), 0.55);
        }
        bm.insert(d(8), 0.45); // 触发日
        bm.insert(d(9), 0.27); // 跌破 30%
        bm.insert(d(10), 0.45); // 二次触发 → 应被合并 (活跃周期内)
        bm.insert(d(11), 0.40);
        bm.insert(d(12), 0.42);
        bm.insert(d(13), 0.50);
        bm.insert(d(14), 0.55);
        let mut rm = BTreeMap::new();
        for i in 1..=14 {
            rm.insert(d(i), 0.55);
        }
        let cycles = scan_cycles(&bm, &rm);
        assert_eq!(cycles.len(), 1, "延续触发不得另开周期");
        let c = &cycles[0];
        assert_eq!(c.trigger, d(8));
        assert_eq!(c.below, Some(d(9)));
        assert_eq!(c.rise, Some(d(13)));
        assert_eq!(c.resume, Some(d(14)));
        // 状态: resume 日当天即恢复 OFF (resume > day 为 false)
        assert!(state_asof(&cycles, d(12)).is_some());
        assert!(state_asof(&cycles, d(13)).is_some());
        assert!(state_asof(&cycles, d(14)).is_none());
    }

    // ---- 纯状态机: 通道 2 (不再急坠) 恢复 ----
    #[test]
    fn test_no_crash_channel_recovery() {
        let mut bm = BTreeMap::new();
        for i in 1..=7 {
            bm.insert(d(i), 0.55);
        }
        bm.insert(d(8), 0.45); // 触发 (drop -10pp)
        for i in 9..=16 {
            bm.insert(d(i), 0.46 + (i - 9) as f64 * 0.01); // 0.46..0.53 缓步回升
        }
        let mut rm = BTreeMap::new();
        for i in 1..=16 {
            rm.insert(d(i), 0.55);
        }
        let cycles = scan_cycles(&bm, &rm);
        assert_eq!(cycles.len(), 1);
        let c = &cycles[0];
        assert_eq!(c.below, None, "未跌破 30%, 通道 2 独力恢复");
        assert_eq!(c.rise, Some(d(16)));
        assert_eq!(c.resume, Some(d(17)));
    }

    // ---- 纯状态机: 无恢复 → 持续 ON + needs_human ----
    #[test]
    fn test_no_recovery_needs_human() {
        let mut bm = BTreeMap::new();
        for i in 1..=7 {
            bm.insert(d(i), 0.55);
        }
        bm.insert(d(8), 0.45);
        for i in 9..=20 {
            bm.insert(d(i), 0.28);
        }
        let mut rm = BTreeMap::new();
        for i in 1..=20 {
            rm.insert(d(i), 0.55);
        }
        let cycles = scan_cycles(&bm, &rm);
        assert_eq!(cycles.len(), 1);
        let c = &cycles[0];
        assert!(c.resume.is_none(), "深度冻结, 无恢复");
        let active = state_asof(&cycles, d(20)).unwrap();
        assert!(
            (d(20) - active.trigger).num_days() > 7,
            "超过 7 天 → needs_human"
        );
    }

    // ---- 管线: ma20 日历窗语义 (缺口日 → 20 日内不 above) ----
    #[test]
    fn test_ma20_calendar_window_gap() {
        let conn = mkconn();
        for s in 1..=40 {
            let sym = format!("S{:02}", s);
            for i in 1..=60 {
                if s == 1 && i == 55 {
                    continue; // S01 缺第 55 天
                }
                put_day(&conn, &sym, d(i), 100.0 + i as f64); // 严格递增 → 恒 above
            }
        }
        // 第 50 天: S01 窗口 31..50 完整 → 全部 above → B=1.0
        let r = judge_on(&conn, &opts(Some(d(50))), &no_align()).unwrap();
        assert_eq!(r.state, "OFF");
        assert_eq!(r.b_now, Some(1.0));
        assert_eq!(r.n_elig, 40);
        // 第 60 天: S01 窗口 41..60 含缺口 55 → 不 above → B=39/40
        let r = judge_on(&conn, &opts(Some(d(60))), &no_align()).unwrap();
        assert_eq!(
            r.b_now,
            Some(0.975),
            "缺口日必须使 S01 在 20 日窗内不 above"
        );
        assert_eq!(r.n_elig, 40);
    }

    // ---- 管线: 覆盖率分子含未成熟标的 (cov 可 >1) ----
    #[test]
    fn test_coverage_numerator_includes_young() {
        let conn = mkconn();
        // 35 只成熟标的, 其中 8 只第 40 天无数据 (停更在 39)
        for s in 1..=35 {
            let sym = format!("E{:02}", s);
            let last = if s >= 28 { 39 } else { 40 };
            for i in 1..=last {
                put_day(&conn, &sym, d(i), 100.0 + i as f64);
            }
        }
        // 15 只年轻标的 (仅 31..40, 10 天, 240 行 ≥ 200)
        for s in 1..=15 {
            let sym = format!("Y{:02}", s);
            for i in 31..=40 {
                put_day(&conn, &sym, d(i), 50.0 + i as f64);
            }
        }
        // 第 40 天: 若分子只算合格标的 → 27/35=0.771 < 0.80 → 误判无效;
        // Python 口径 (27+15)/35=1.2 → 有效, B=27/35
        let r = judge_on(&conn, &opts(None), &no_align()).unwrap();
        assert_ne!(
            r.state, "FAIL",
            "覆盖分子含年轻标的, 当日应可判: {:?}",
            r.reason
        );
        assert_eq!(r.day.as_deref(), Some("2026-02-09")); // d(40) = 2026-02-09
        assert_eq!(r.b_now, Some(round4(27.0 / 35.0)));
        assert_eq!(r.n_elig, 35);
    }

    // ---- 管线: 200 原始行门槛 (按原始 symbol 行数, 合并 base 前) ----
    #[test]
    fn test_min_bars_raw_row_filter() {
        let conn = mkconn();
        for s in 1..=36 {
            let sym = format!("F{:02}", s);
            for i in 1..=40 {
                put_day(&conn, &sym, d(i), 100.0 + i as f64);
            }
        }
        // SHORT: 35 天 × 每天 1 根 = 35 行 (hist=35 本可合格, 但 <200 行 → 剔除)
        for i in 1..=35 {
            let ts = format!("{} 12:00:00", d(i).format("%Y-%m-%d"));
            conn.execute(
                "INSERT INTO ohlcv_1h (symbol, ts, close) VALUES ('SHORT', ?1, 90.0)",
                params![ts],
            )
            .unwrap();
        }
        let r = judge_on(&conn, &opts(None), &no_align()).unwrap();
        assert_ne!(r.state, "FAIL");
        assert_eq!(r.n_elig, 36, "SHORT (35 行 < 200) 必须被剔除");
    }

    // ---- 管线: 宇宙对齐 (hl_meta.json 动态过滤) + meta 缺失 fail-closed ----
    #[test]
    fn test_universe_alignment_and_fail_closed() {
        let conn = mkconn();
        for s in 1..=35 {
            let raw = format!("XYZ-S{:02}", s);
            for i in 1..=40 {
                put_day(&conn, &raw, d(i), 100.0 + i as f64);
            }
        }
        // 局外标的 (不在 meta, 也不在 crypto 排除表)
        for i in 1..=40 {
            put_day(&conn, "OUTSIDER", d(i), 100.0 + i as f64);
        }
        // 1) 对齐: 只认 meta 内 XYZ- 标的
        let uni: BTreeSet<String> = (1..=35).map(|s| format!("S{:02}", s)).collect();
        let ctx = UniverseCtx {
            filter: Some(uni),
            hint: None,
        };
        let r = judge_on(&conn, &opts(None), &ctx).unwrap();
        assert_ne!(r.state, "FAIL");
        assert_eq!(r.n_elig, 35, "OUTSIDER 必须被宇宙对齐剔除");
        // 2) meta 缺失 → 空宇宙 → fail-closed FAIL
        let ctx_empty = UniverseCtx {
            filter: Some(BTreeSet::new()),
            hint: Some("hl_meta.json 未找到".into()),
        };
        let r = judge_on(&conn, &opts(None), &ctx_empty).unwrap();
        assert_eq!(r.state, "FAIL");
        assert!(r.reason.as_deref().unwrap().contains("hl_meta.json"));
        // 3) 解析器: symbols-dict 形态 (现行 hl_meta.json)
        let meta = r#"{"symbols": {
            "BTC": {"name": "BTC", "dex": "main", "category": "crypto"},
            "XYZ-AAPL": {"name": "XYZ-AAPL", "dex": "xyz", "category": "hip2_stock"},
            "BUILDER1": {"name": "BUILDER1", "dex": "abcd", "category": "builder"}
        }}"#;
        let uni = parse_hip2_universe(meta).unwrap();
        assert_eq!(
            uni,
            BTreeSet::from(["AAPL".to_string()]),
            "只收录 XYZ- 前缀 HIP-2; builder DEX (无前缀) 与 crypto 不收录"
        );
        // 4) 解析器: 显式 is_hip2=false 的 XYZ- 标的不收录
        let meta2 =
            r#"{"symbols": {"XYZ-ODD": {"name": "XYZ-ODD", "dex": "xyz", "is_hip2": false}}}"#;
        assert!(parse_hip2_universe(meta2).unwrap().is_empty());
    }

    // ---- 管线: 低波剔除对数据不足标的的保留 (NaN → keep) ----
    #[test]
    fn test_low_vol_insufficient_kept() {
        let conn = mkconn();
        // 50 只满数据标的 (include-crypto 口径 min_sym_gate=50)
        for s in 1..=50 {
            let sym = format!("G{:02}", s);
            for i in 1..=60 {
                put_day(&conn, &sym, d(i), 100.0 + i as f64 * 0.5 + s as f64 * 0.01);
            }
        }
        // GAPPY: 60 天但每隔一天缺一天 (30 个数据日, ≥30 合格; 近 20 日窗内 rets≈10 < 15 → vol NaN)
        for i in (1..=60).step_by(2) {
            put_day(&conn, "GAPPY", d(i), 100.0 + i as f64);
        }
        let mut o = opts(None);
        o.exclude_crypto = false; // 50 只门構试验路径
        o.exclude_low_vol_pct = 0.30;
        let r = judge_on(&conn, &o, &no_align()).unwrap();
        assert_ne!(r.state, "FAIL");
        // 51 只合格, 低波剔除 ~30%: GAPPY 的 vol 为 NaN → 必须保留在分母中
        // (若被错误剔除, n_elig 会少 1; 具体剔除数取决于其余 50 只的 vol 排名)
        // clippy::unnecessary_min_or_max — (51*30)/100 = 15 恒 < 50, .min(50) 是死代码
        let expected_removed = (51usize * 30) / 100; // rank <= 0.30 的只数
        assert_eq!(
            r.n_elig,
            51 - expected_removed,
            "GAPPY (vol=NaN) 不得计入低波剔除"
        );
    }

    #[test]
    fn test_format_breadth_flip_message_on_to_off() {
        let cur = BreadthJudgeResult {
            asof: Some("2026-10-01 07:00:00".to_string()),
            day: Some("2026-10-01".to_string()),
            n_elig: 68,
            b_now: Some(0.485),
            b_ref_7d: Some(0.620),
            drop_pp: Some(-13.5),
            new_trigger: false,
            state: "OFF".to_string(),
            cycle: None,
            needs_human: false,
            reason: None,
        };
        let msg = format_breadth_flip_message("ON", &cur);
        assert!(msg.contains("🟢"), "OFF 状态图标应为 🟢: {}", msg);
        assert!(msg.contains("恢复开仓"), "OFF 应提示恢复开仓: {}", msg);
        assert!(
            msg.contains("<code>ON</code> ➔ <b>OFF</b>"),
            "翻转路径显示: {}",
            msg
        );
        assert!(msg.contains("B=48.5%"), "指标应含 B=48.5%: {}", msg);
        assert!(msg.contains("7日高点=62.0%"), "指标应含 7日高点: {}", msg);
        assert!(msg.contains("跌幅=-13.5pp"), "指标应含 跌幅: {}", msg);
        assert!(msg.contains("合格标的=68"), "指标应含 合格标的数: {}", msg);
        assert!(msg.contains("2026-10-01 07:00:00"), "需包含 asof: {}", msg);
    }

    #[test]
    fn test_format_breadth_flip_message_off_to_on() {
        let cur = BreadthJudgeResult {
            asof: Some("2026-09-30 07:00:00".to_string()),
            day: Some("2026-09-30".to_string()),
            n_elig: 70,
            b_now: Some(0.4714),
            b_ref_7d: Some(0.6429),
            drop_pp: Some(-17.1),
            new_trigger: true,
            state: "ON".to_string(),
            cycle: None,
            needs_human: false,
            reason: None,
        };
        let msg = format_breadth_flip_message("OFF", &cur);
        assert!(msg.contains("🔴"), "ON 状态图标应为 🔴: {}", msg);
        assert!(msg.contains("拦截开仓"), "ON 应提示拦截开仓: {}", msg);
        assert!(
            msg.contains("<code>OFF</code> ➔ <b>ON</b>"),
            "翻转路径显示: {}",
            msg
        );
        assert!(msg.contains("B=47.1%"), "指标应含 B: {}", msg);
    }

    #[test]
    fn partial_refresh_stops_the_judgement_at_the_coverage_floor() {
        assert_eq!(refresh_problem(0, 0), None);
        assert_eq!(refresh_problem(100, 0), None);
        assert_eq!(refresh_problem(100, 20), None, "exactly on the floor");
        assert!(refresh_problem(100, 21).unwrap().contains("21/100"));
        assert!(refresh_problem(100, 100).is_some());
    }

    #[test]
    fn refresh_failure_outranks_a_result_that_looks_valid() {
        let judged = |state: &str, reason: Option<&str>| BreadthJudgeResult {
            asof: None,
            day: None,
            n_elig: 0,
            b_now: None,
            b_ref_7d: None,
            drop_pp: None,
            new_trigger: false,
            state: state.to_string(),
            cycle: None,
            needs_human: false,
            reason: reason.map(ToString::to_string),
        };
        assert_eq!(not_judged_reason(None, &judged("OFF", None)), None);
        assert_eq!(not_judged_reason(None, &judged("ON", None)), None);
        assert_eq!(
            not_judged_reason(Some("刷新".into()), &judged("OFF", None)).as_deref(),
            Some("刷新")
        );
        assert_eq!(
            not_judged_reason(None, &judged("FAIL", Some("缺数据"))).as_deref(),
            Some("缺数据")
        );
        assert!(format_gate_not_updated_message("a<b").contains("a&lt;b"));
    }

    #[test]
    fn test_format_breadth_flip_message_needs_human_and_fail_escapes() {
        let cur = BreadthJudgeResult {
            asof: None,
            day: None,
            n_elig: 0,
            b_now: None,
            b_ref_7d: None,
            drop_pp: None,
            new_trigger: false,
            state: "FAIL".to_string(),
            cycle: None,
            needs_human: true,
            reason: Some("DB <error & retry>".to_string()),
        };
        let msg = format_breadth_flip_message("ON", &cur);
        assert!(msg.contains("⚠️"), "FAIL 状态图标应为 ⚠️: {}", msg);
        assert!(msg.contains("Fail-Closed 拦截开仓"), "FAIL 影响: {}", msg);
        assert!(
            msg.contains("DB &lt;error &amp; retry&gt;"),
            "HTML 特殊字符必须转义: {}",
            msg
        );
        assert!(
            msg.contains("活跃已超 7 天无恢复 — 需人工重判"),
            "needs_human 必须附带警告: {}",
            msg
        );
    }

    #[test]
    fn test_should_alert_breadth_flip() {
        // 1. 首次运行 (无历史状态) -> 不推送
        assert!(!should_alert_breadth_flip(None, "ON"));
        assert!(!should_alert_breadth_flip(None, "OFF"));
        assert!(!should_alert_breadth_flip(Some(""), "ON"));

        // 2. 状态未变 -> 不推送
        assert!(!should_alert_breadth_flip(Some("ON"), "ON"));
        assert!(!should_alert_breadth_flip(Some("OFF"), "OFF"));
        assert!(!should_alert_breadth_flip(Some("FAIL"), "FAIL"));

        // 3. 状态翻转 -> 触发推送
        assert!(should_alert_breadth_flip(Some("ON"), "OFF"));
        assert!(should_alert_breadth_flip(Some("OFF"), "ON"));
        assert!(should_alert_breadth_flip(Some("FAIL"), "OFF"));
        assert!(should_alert_breadth_flip(Some("ON"), "FAIL"));
    }
}
