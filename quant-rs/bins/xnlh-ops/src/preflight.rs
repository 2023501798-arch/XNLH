//! 盘前自检与空放冒烟 (T-OBS-4/5) —— "在出问题前找到问题"的机制。
//!
//! 动机 (2026-09-21): 实盘故障此前都是"盘中追在屁股上"发现 (拒单 / SL 挂不上 /
//! 门禁失明)。本模块把"会咬人的故障面"前移到开盘之前:
//!
//! - `xnlh-ops preflight`: 逐项验证 时钟/磁盘/服务/引擎活性/日志/门禁/信号链路/
//!   降级计数/账户可达 (纯只读, 可推 Telegram)。
//! - `xnlh-ops smoke-order`: 用与引擎**完全相同**的 HlClient 路径 (含 builder-dex
//!   asset ID / cloid / 触发单), 在**远离市价**处挂一张 post-only 限价单 + 一张远端
//!   触发单并立即撤销 —— 证明下单与 SL 挂单链路可用, 零成交风险。默认只打印计划。

use anyhow::{Context, Result};
use chrono::{DateTime, Utc};
use hl_client::client::round_px_5_sig_figs;
use hl_client::{HlClient, OrderIntent, OrderKind, OrderTif};
use quant_core::{
    round_size, AssetMeta, ClientOrderId, OrderPurpose, Price, Quantity, Symbol, TradeId,
};
use rusqlite::{Connection, OpenFlags};
use std::path::Path;
use std::process::Command;

// ============================================================
// 一、盘前自检 (preflight)
// ============================================================

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Level {
    Ok,
    Warn,
    Fail,
}

#[derive(Debug)]
pub struct Check {
    pub name: &'static str,
    pub level: Level,
    pub detail: String,
}

fn mk(name: &'static str, level: Level, detail: impl Into<String>) -> Check {
    Check {
        name,
        level,
        detail: detail.into(),
    }
}

/// `pull_backups.py` touches this after each verified pull to the local machine.
const LOCAL_PULL_MARKER: &str = "last_local_pull";
const LOCAL_BACKUP_WARN_DAYS: i64 = 3;
/// The server keeps seven daily backups, so this is the last warning before a day can be lost.
const LOCAL_BACKUP_FAIL_DAYS: i64 = 6;

/// The server cannot see the local machine. Age of the mark catches it being off or offline.
fn local_backup_check(marker: &Path, now: DateTime<Utc>) -> Check {
    let name = "本机备份";
    let Some(modified) = std::fs::metadata(marker).and_then(|m| m.modified()).ok() else {
        return mk(name, Level::Warn, "没有成功拉取的记录");
    };
    let days = (now - DateTime::<Utc>::from(modified)).num_days();
    let level = if days >= LOCAL_BACKUP_FAIL_DAYS {
        Level::Fail
    } else if days >= LOCAL_BACKUP_WARN_DAYS {
        Level::Warn
    } else {
        Level::Ok
    };
    mk(name, level, format!("{days} 天前成功拉取"))
}

/// Pool symbols with a completed signal in the same hour as `ts`.
fn completed_signal_count(conn: &Connection, ts: &str, symbols: &[String]) -> Result<usize> {
    let mut stmt = conn.prepare(
        "SELECT DISTINCT symbol FROM signals WHERE substr(ts,1,13)=substr(?1,1,13) AND direction IN ('LONG','SHORT','FLAT','HOLDING')",
    )?;
    let seen = stmt
        .query_map([ts], |row| row.get::<_, String>(0))?
        .collect::<std::result::Result<Vec<_>, _>>()?;
    Ok(symbols.iter().filter(|s| seen.contains(s)).count())
}

fn run_cmd(cmd: &str, args: &[&str]) -> Option<String> {
    let out = Command::new(cmd).args(args).output().ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

fn shadow_get(conn: &Connection, key: &str) -> Option<String> {
    conn.query_row("SELECT value FROM shadow_state WHERE key=?1", [key], |r| {
        r.get(0)
    })
    .ok()
}

/// 从 breadth_gate_state JSON 里提取 b_now (门禁状态可读性 = 解析成功)
fn parse_b_now(json: &str) -> Option<f64> {
    json.split("\"b_now\":")
        .nth(1)
        .and_then(|s| s.split([',', '}']).next())
        .and_then(|s| s.trim().parse::<f64>().ok())
}

/// 从 breadth_gate_state JSON 里提取 asof (T-OPS-24)
fn parse_asof(json: &str) -> Option<String> {
    serde_json::from_str::<serde_json::Value>(json)
        .ok()
        .and_then(|v| {
            v.get("asof")
                .and_then(|s| s.as_str())
                .map(ToString::to_string)
        })
}

/// 静态检查 (无网络): 时钟 / 磁盘 / 服务 / 引擎活性 / 日志 / 门禁 / 信号链路 / 降级计数
pub fn static_checks(
    data_dir: &Path,
    trading_db: &Path,
    alpha_db: &Path,
    symbols: &[String],
    now: DateTime<Utc>,
) -> Vec<Check> {
    let mut out: Vec<Check> = vec![local_backup_check(&data_dir.join(LOCAL_PULL_MARKER), now)];

    // 1. 时钟 (cron 与 K 线对齐的生命线)
    let offset = chrono::Local::now().offset().local_minus_utc();
    let ntp = run_cmd("timedatectl", &["show", "-p", "NTPSynchronized", "--value"]);
    out.push(mk(
        "时钟",
        match (offset, ntp.as_deref()) {
            (0, Some("yes")) => Level::Ok,
            (0, None) => Level::Warn, // 查不到同步状态, 不能算绿
            _ => Level::Fail,
        },
        format!(
            "UTC偏移={}s, NTP={}",
            offset,
            ntp.unwrap_or_else(|| "未知".into())
        ),
    ));

    // 2. 磁盘余量 (防止采集器写满盘这类"慢慢咬人"的故障)
    let disk = run_cmd("df", &["-P", &data_dir.to_string_lossy()]).and_then(|s| {
        s.lines().nth(1).and_then(|l| {
            let cols: Vec<&str> = l.split_whitespace().collect();
            let pct = cols.get(4)?.trim_end_matches('%').parse::<u32>().ok()?;
            Some((pct, cols.get(3).map(|v| v.to_string()).unwrap_or_default()))
        })
    });
    match disk {
        Some((pct, avail)) => {
            let avail_gb = avail.parse::<u64>().unwrap_or(0) as f64 / 1024.0 / 1024.0;
            let lvl = if pct >= 90 {
                Level::Fail
            } else if pct >= 80 {
                Level::Warn
            } else {
                Level::Ok
            };
            out.push(mk(
                "磁盘",
                lvl,
                format!("已用 {}% (余 {:.1}G)", pct, avail_gb),
            ));
        }
        None => out.push(mk("磁盘", Level::Warn, "df 解析失败".to_string())),
    }

    // 3. 服务
    let svc_line = run_cmd(
        "systemctl",
        &[
            "is-active",
            "xnlh-real",
            "xnlh-market-collector",
            "xnlh-dashboard",
        ],
    )
    .unwrap_or_else(|| "未知".into());
    let states: Vec<&str> = svc_line.split_whitespace().collect();
    let engine_active = states.first().map(|s| *s == "active").unwrap_or(false);
    let others_active = states.len() > 1 && states.iter().skip(1).all(|s| *s == "active");
    out.push(mk(
        "服务",
        if engine_active && others_active {
            Level::Ok
        } else if engine_active {
            Level::Warn
        } else {
            Level::Fail
        },
        format!("real/collector/dashboard = {}", svc_line.replace('\n', " ")),
    ));

    // 4. 引擎活性 + 池内数据新鲜度 (与 heartbeat 同一口径)
    let problems = crate::heartbeat::check_signals(alpha_db, trading_db, symbols, now);
    out.push(mk(
        "引擎活性/数据鲜度",
        if problems.is_empty() {
            Level::Ok
        } else {
            Level::Fail
        },
        if problems.is_empty() {
            format!("{} 标的 bar 与 equity 均在阈值内", symbols.len())
        } else {
            problems.join("; ")
        },
    ));

    // 5. 日志扫描 (CRITICAL/Traceback + 降级计数)
    let log_path = data_dir.join("logs").join("trading.log");
    let scanned = scan_log(&log_path, 300);
    let (crit, degraded) = scanned.unwrap_or((0, 0));
    out.push(match scanned {
        Some(_) => mk(
            "运行日志",
            if crit == 0 { Level::Ok } else { Level::Fail },
            format!(
                "近 300 行: CRITICAL/Traceback={}, 降级WARN={}",
                crit, degraded
            ),
        ),
        None => mk(
            "运行日志",
            Level::Warn,
            format!("读不到 {}", log_path.display()),
        ),
    });
    if degraded > 0 {
        out.push(mk(
            "持仓视图降级",
            Level::Warn,
            format!(
                "近 300 行 {} 次瞬时查询失败 —— 发生时会 fail-closed 拒绝开仓 (安全方向, 但可能错过信号)",
                degraded
            ),
        ));
    }

    // 6. 门禁与风控状态可读及新鲜度 (T-OPS-24)
    match Connection::open_with_flags(trading_db, OpenFlags::SQLITE_OPEN_READ_ONLY) {
        Ok(conn) => {
            let breadth = shadow_get(&conn, "breadth_gate_state").unwrap_or_default();
            let b_now = parse_b_now(&breadth);
            let stopped = shadow_get(&conn, "kill_switch_stopped").unwrap_or_default();
            let reason = shadow_get(&conn, "kill_switch_reason").unwrap_or_default();
            let losses = shadow_get(&conn, "consecutive_losses").unwrap_or_default();
            out.push(match b_now {
                Some(b) => {
                    let asof = parse_asof(&breadth);
                    let age_hours = asof
                        .as_deref()
                        .and_then(crate::heartbeat::parse_any_datetime)
                        .map(|dt| (now - dt).num_seconds() as f64 / 3600.0);
                    let is_stale = match age_hours {
                        Some(h) => h > 36.0,
                        None => true,
                    };

                    let level = if stopped == "1" {
                        Level::Fail
                    } else if is_stale || stopped != "0" {
                        Level::Warn
                    } else {
                        Level::Ok
                    };

                    let stale_note = match age_hours {
                        Some(h) if h > 36.0 => format!(" [STALE {:.1}h]", h),
                        None => " [asof缺失]".to_string(),
                        _ => String::new(),
                    };

                    mk(
                        "门禁/风控",
                        level,
                        format!(
                            "breadth B={:.2}%{} | 熔断={} {} | 连亏={}",
                            b * 100.0,
                            stale_note,
                            match stopped.as_str() {
                                "1" => "开(停手)",
                                "0" => "关",
                                _ => "未知",
                            },
                            reason,
                            losses
                        ),
                    )
                }
                None => mk(
                    "门禁/风控",
                    Level::Warn,
                    "breadth_gate_state 不可读 (无 b_now)".to_string(),
                ),
            });
        }
        Err(e) => out.push(mk(
            "门禁/风控",
            Level::Fail,
            format!("trading_log 打不开: {}", e),
        )),
    }

    // 7. 信号链路 (最近周期是否在写 + 是否覆盖全池)
    if let Ok(conn) = Connection::open_with_flags(trading_db, OpenFlags::SQLITE_OPEN_READ_ONLY) {
        let last: Option<String> = conn
            .query_row("SELECT MAX(ts) FROM signals", [], |r| r.get(0))
            .ok();
        match last {
            Some(ts) => {
                let age = crate::heartbeat::parse_any_datetime(&ts)
                    .map(|d| (now - d).num_minutes())
                    .unwrap_or(i64::MAX);
                let n_latest = completed_signal_count(&conn, &ts, symbols).unwrap_or(0);
                let lvl = if (0..=75).contains(&age) && n_latest >= symbols.len().max(1) {
                    Level::Ok
                } else {
                    Level::Warn
                };
                let short: String = ts.chars().take(16).collect();
                out.push(mk(
                    "信号链路",
                    lvl,
                    format!(
                        "最近周期 {} ({} 分钟前), 覆盖 {}/{} 标的",
                        short,
                        age,
                        n_latest,
                        symbols.len()
                    ),
                ));
            }
            None => out.push(mk("信号链路", Level::Warn, "signals 表无记录".to_string())),
        }
    }

    out
}

/// 日志扫描: 返回 (CRITICAL/Traceback/panic 数, 降级 WARN 数)。只读尾部最后 N 行。
fn scan_log(path: &Path, tail_lines: usize) -> Option<(usize, usize)> {
    let bytes = std::fs::read(path).ok()?;
    let content = String::from_utf8_lossy(&bytes);
    let lines: Vec<&str> = content.lines().rev().take(tail_lines).collect();
    let crit = lines
        .iter()
        .filter(|l| l.contains("CRITICAL") || l.contains("Traceback") || l.contains("panic"))
        .count();
    let degraded = lines
        .iter()
        .filter(|l| l.contains("WARN") && l.contains("clearinghouseState"))
        .count();
    Some((crit, degraded))
}

/// 账户可达性检查 (需鉴权, 只读): 证明下单会话 + 持仓视图可用
pub async fn account_check() -> Check {
    let client = match HlClient::from_env().await {
        Ok(c) => c,
        Err(e) => {
            return mk(
                "账户可达",
                Level::Warn,
                format!("凭据未配置 (仅云端有效): {:#}", e),
            )
        }
    };
    let eq = match client.get_equity().await {
        Ok(eq) => eq,
        Err(e) => return mk("账户可达", Level::Fail, format!("get_equity 失败: {:#}", e)),
    };
    let (n_pos, degraded) = match client.get_positions().await {
        Ok(ps) => (
            ps.iter().filter(|p| p.size.abs() > 1e-9).count(),
            client.positions_degraded(),
        ),
        Err(_) => (0, true),
    };
    mk(
        "账户可达",
        if degraded { Level::Warn } else { Level::Ok },
        format!(
            "equity ${:.2} | 持仓 {} | 视图{}",
            eq.account_value,
            n_pos,
            if degraded {
                "不完整(会拒开仓)"
            } else {
                "完整"
            }
        ),
    )
}

pub fn render(checks: &[Check], as_of: DateTime<Utc>) -> String {
    let fails = fail_count(checks);
    let warns = checks.iter().filter(|c| c.level == Level::Warn).count();
    // 2026-09-21: 全绿压成一行 —— 盘前自检每日推两次, 8 项全绿的明细是纯刷屏;
    // 有黄/红才展开逐项, 保证异常时的可读性不受影响。
    if fails == 0 && warns == 0 {
        return format!(
            "🛫 盘前自检 {}/{} 全绿 · 放行（{}）",
            checks.len(),
            checks.len(),
            as_of.format("%m-%d %H:%M UTC")
        );
    }
    let mut s = format!(
        "🛫 盘前自检 (as of {})\n",
        as_of.format("%Y-%m-%d %H:%M UTC")
    );
    for c in checks {
        let icon = match c.level {
            Level::Ok => "✅",
            Level::Warn => "⚠️",
            Level::Fail => "❌",
        };
        s.push_str(&format!("{} {}: {}\n", icon, c.name, c.detail));
    }
    s.push_str(&format!(
        "\n结论: {} 项检查, 红 {} / 黄 {} → {}",
        checks.len(),
        fails,
        warns,
        if fails > 0 {
            "禁止交易, 先排查"
        } else if warns > 0 {
            "可交易 (有黄项)"
        } else {
            "全绿, 放行"
        }
    ));
    s
}

pub fn fail_count(checks: &[Check]) -> usize {
    checks.iter().filter(|c| c.level == Level::Fail).count()
}

// ============================================================
// 二、主网空放冒烟 (smoke-order)
// ============================================================

/// 距市价的最小偏离 (硬护栏: 挂单价必须至少偏离 20%)
pub const SMOKE_MIN_DISTANCE: f64 = 0.20;
/// 冒烟目标名义 (微额, 且必须 ≥ min_cost 两倍)
pub const SMOKE_TARGET_NOTIONAL: f64 = 20.0;

/// 冒烟计划: 远端 post-only 限价单 + 远端触发单 (均为不可能成交的距离)
#[derive(Debug)]
pub struct SmokePlan {
    pub symbol: String,
    pub mid: f64,
    pub buy_limit_px: f64,
    pub sell_trigger_px: f64,
    pub qty: f64,
    pub notional: f64,
}

/// 纯函数: 由 mid 与资产精度生成冒烟计划 (取整用引擎同款 `round_size`)
pub fn plan_smoke(symbol: &str, mid: f64, meta: &AssetMeta) -> Result<SmokePlan> {
    anyhow::ensure!(mid.is_finite() && mid > 0.0, "非法 mid: {}", mid);
    let buy_limit_px = round_px_5_sig_figs(mid * (1.0 - SMOKE_MIN_DISTANCE));
    let sell_trigger_px = round_px_5_sig_figs(mid * (1.0 - 2.0 * SMOKE_MIN_DISTANCE));
    anyhow::ensure!(
        buy_limit_px > 0.0 && sell_trigger_px > 0.0,
        "偏离后价格非法 (mid={})",
        mid
    );
    let target = SMOKE_TARGET_NOTIONAL.max(meta.min_cost * 2.0);
    let qty = round_size(meta, target / mid).context("数量取整失败 (过小?)")?;
    let notional = qty.as_f64() * mid;
    anyhow::ensure!(
        notional >= meta.min_cost,
        "名义 ${:.2} 低于 min_cost ${:.2}",
        notional,
        meta.min_cost
    );
    Ok(SmokePlan {
        symbol: symbol.to_string(),
        mid,
        buy_limit_px,
        sell_trigger_px,
        qty: qty.as_f64(),
        notional,
    })
}

/// 执行冒烟: `execute=false` 只打印计划; `true` 时挂单→验证→撤销→验证。
/// 返回问题数 (0 = 成功)。硬护栏: 有持仓 / 有挂单 / 视图降级时一律拒绝。
pub async fn run_smoke(symbol: &str, execute: bool) -> Result<usize> {
    crate::heartbeat::load_dotenv();
    let client = HlClient::from_env()
        .await
        .context("HlClient 初始化失败 (凭据未配置?)")?;

    let positions = client.get_positions().await.context("查询持仓失败")?;
    let n_pos = positions.iter().filter(|p| p.size.abs() > 1e-9).count();
    if n_pos > 0 {
        println!("❌ 拒绝执行: 当前有 {} 笔持仓 —— 冒烟只在空仓时允许", n_pos);
        return Ok(1);
    }
    if client.positions_degraded() {
        println!("❌ 拒绝执行: 持仓视图不完整 (degraded), 无法确认空仓");
        return Ok(1);
    }
    let open_orders = client.get_open_orders().await.context("查询挂单失败")?;
    if !open_orders.is_empty() {
        println!(
            "❌ 拒绝执行: 交易所现有 {} 张挂单 (先 cancel-all 清场)",
            open_orders.len()
        );
        return Ok(1);
    }

    let mids = client.get_all_mids().await.context("查询 mids 失败")?;
    let mid = mids.get(symbol).map(|p| p.as_f64()).with_context(|| {
        format!(
            "mids 中找不到 {} (键样例: {:?})",
            symbol,
            mids.keys().take(5).collect::<Vec<_>>()
        )
    })?;
    let metas = client
        .get_asset_metas()
        .await
        .context("查询资产元数据失败")?;
    let meta = metas
        .get(symbol)
        .with_context(|| format!("资产元数据中找不到 {}", symbol))?;
    let plan = plan_smoke(symbol, mid, meta)?;

    println!(
        "[Smoke] 标的 {} | mid ${:.4} | 名义 ${:.2}",
        plan.symbol, plan.mid, plan.notional
    );
    println!(
        "  ① post-only 买单 @ ${:.4} (距市价 -20%, 不可能成交)",
        plan.buy_limit_px
    );
    println!(
        "  ② 远端触发卖单 trigger @ ${:.4} (距市价 -40%, 不可能触发)",
        plan.sell_trigger_px
    );
    println!("  数量 {} | 挂单后立即撤销 (按 cloid)", plan.qty);

    if !execute {
        println!("\n[DRY] 未执行。加 --execute 才真正下单 (零成交风险, 全程 <30 秒)。");
        return Ok(0);
    }

    let stamp = Utc::now().format("%Y%m%d_%H%M%S").to_string();
    let mut problems = 0usize;

    // ① 远端 post-only 限价单 (tif=Alo: 只做 maker)
    let limit_cloid = ClientOrderId::derive(
        &TradeId::new(&format!("SMOKE_LMT_{}_{}", symbol, stamp)),
        OrderPurpose::Entry,
        1,
    );
    let intent = OrderIntent {
        client_order_id: limit_cloid,
        symbol: Symbol::new(symbol),
        is_buy: true,
        quantity: Quantity::new(plan.qty).context("qty 非法")?,
        price: Some(Price::new(plan.buy_limit_px).context("价格非法")?),
        reduce_only: false,
        kind: OrderKind::Limit { tif: OrderTif::Alo },
    };
    match client.place_order(intent).await {
        Ok(res) => println!("  ✅ ① 限价单已被接受: {:?}", res.outcome),
        Err(e) => {
            println!("  ❌ ① 限价单被拒: {:#}", e);
            problems += 1;
        }
    }

    // ② 远端触发单 (对齐引擎 SL 语义: 卖出触发; 空仓故不加 reduce_only,
    //    否则会被"无可减仓位"规则拒绝, 反而分不清是链路问题还是语义问题)
    let trig_cloid = ClientOrderId::derive(
        &TradeId::new(&format!("SMOKE_TRG_{}_{}", symbol, stamp)),
        OrderPurpose::StopLoss,
        1,
    );
    let trig_intent = OrderIntent {
        client_order_id: trig_cloid,
        symbol: Symbol::new(symbol),
        is_buy: false,
        quantity: Quantity::new(plan.qty).context("qty 非法")?,
        price: Some(Price::new(plan.sell_trigger_px).context("触发价非法")?),
        reduce_only: false,
        kind: OrderKind::Trigger {
            trigger_px: Price::new(plan.sell_trigger_px).context("触发价非法")?,
            is_market: true,
            tpsl: "sl".to_string(),
        },
    };
    match client.place_order(trig_intent).await {
        Ok(res) => println!("  ✅ ② 触发单已被接受: {:?}", res.outcome),
        Err(e) => {
            println!("  ❌ ② 触发单被拒: {:#}", e);
            problems += 1;
        }
    }

    let after = client.get_open_orders().await.context("复查挂单失败")?;
    println!("  ℹ 交易所当前挂单数: {} (预期 2)", after.len());

    for (label, cloid) in [("①", limit_cloid), ("②", trig_cloid)] {
        match client.cancel_by_cloid(&Symbol::new(symbol), cloid).await {
            Ok(o) => println!("  ✅ {} 撤销完成: {:?}", label, o),
            Err(e) => {
                println!("  ❌ {} 撤销失败: {:#}", label, e);
                problems += 1;
            }
        }
    }

    let final_orders = client.get_open_orders().await.unwrap_or_default();
    if final_orders.is_empty() {
        println!("  ✅ 终态: 交易所 0 挂单 ✓");
    } else {
        println!(
            "  ⚠ 终态仍有 {} 张挂单 — 执行 cancel-all 清场",
            final_orders.len()
        );
        let _ = client.cancel_all_orders().await;
        let recheck = client.get_open_orders().await.unwrap_or_default();
        println!("  清场后挂单数: {}", recheck.len());
        problems += 1;
    }

    println!(
        "\n[Smoke] {}: 下单/挂触发单/撤销链路的真实交易所执行 = {}",
        symbol,
        if problems == 0 {
            "✅ 全通"
        } else {
            "❌ 有问题, 见上"
        }
    );
    Ok(problems)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unavailable_observation_is_not_completed_signal_coverage() {
        let pool = ["AMD".to_string(), "KORU".to_string(), "NBIS".to_string()];
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE signals (ts TEXT, symbol TEXT, direction TEXT);
             INSERT INTO signals VALUES ('2026-11-05 16:00:05','AMD','UNAVAILABLE');
             INSERT INTO signals VALUES ('2026-11-05 16:00:05','KORU','FLAT');
             INSERT INTO signals VALUES ('2026-11-05 15:00:05','NBIS','LONG');",
        )
        .unwrap();
        assert_eq!(
            completed_signal_count(&conn, "2026-11-05 16:00:30", &pool).unwrap(),
            1
        );
        conn.execute("UPDATE signals SET direction='LONG' WHERE symbol='AMD'", [])
            .unwrap();
        assert_eq!(
            completed_signal_count(&conn, "2026-11-05 16:00:30", &pool).unwrap(),
            2
        );
    }

    fn meta() -> AssetMeta {
        AssetMeta::new(2, 4, 10.0)
    }

    #[test]
    fn test_plan_smoke_far_from_market() {
        let p = plan_smoke("SNDK", 100.0, &meta()).unwrap();
        assert!(p.buy_limit_px <= 100.0 * 0.81, "买价需至少偏离 20%");
        assert!(p.sell_trigger_px <= 100.0 * 0.61, "触发价需至少偏离 40%");
        assert!(p.notional >= 20.0);
        // 数量精度: 两位小数截断
        assert!((p.qty * 100.0 - (p.qty * 100.0).floor()).abs() < 1e-9);
    }

    #[test]
    fn test_plan_smoke_rejects_dirty_mid() {
        assert!(plan_smoke("X", f64::NAN, &meta()).is_err());
        assert!(plan_smoke("X", 0.0, &meta()).is_err());
    }

    #[test]
    fn test_plan_smoke_tiny_qty_rejected() {
        // 高价 + 0 位小数 → 目标名义下取整后为 0 张 → 必须报错而非发单
        let m = AssetMeta::new(0, 2, 10.0);
        assert!(plan_smoke("X", 1e6, &m).is_err());
    }

    #[test]
    fn missing_evidence_is_never_green() {
        let dir = tempfile_dir("preflight_unknown");
        let trading = dir.join("trading_log.db");
        let alpha = dir.join("alpha_os.db");
        let conn = Connection::open(&trading).unwrap();
        conn.execute_batch(
            "CREATE TABLE shadow_state(key TEXT PRIMARY KEY, value TEXT);
             CREATE TABLE signals(ts TEXT, symbol TEXT, direction TEXT);",
        )
        .unwrap();
        let now = Utc::now();
        let stamp = now.format("%Y-%m-%d %H:%M:%S").to_string();
        conn.execute(
            "INSERT INTO shadow_state VALUES('breadth_gate_state', ?1)",
            [serde_json::json!({"asof": stamp, "b_now": 0.6}).to_string()],
        )
        .unwrap();
        conn.execute("INSERT INTO signals VALUES(?1,'OTHER','FLAT')", [&stamp])
            .unwrap();
        let checks = static_checks(&dir, &trading, &alpha, &["ARM".to_string()], now);
        let level = |name: &str| checks.iter().find(|c| c.name == name).unwrap().level;
        assert_eq!(level("运行日志"), Level::Warn, "unreadable log");
        assert_eq!(level("门禁/风控"), Level::Warn, "breaker key missing");
        assert_eq!(
            level("信号链路"),
            Level::Warn,
            "another symbol is not coverage"
        );

        conn.execute(
            "INSERT INTO shadow_state VALUES('kill_switch_stopped','0')",
            [],
        )
        .unwrap();
        conn.execute("INSERT INTO signals VALUES(?1,'ARM','FLAT')", [&stamp])
            .unwrap();
        std::fs::create_dir_all(dir.join("logs")).unwrap();
        std::fs::write(dir.join("logs/trading.log"), b"fine\n").unwrap();
        let checks = static_checks(&dir, &trading, &alpha, &["ARM".to_string()], now);
        let level = |name: &str| checks.iter().find(|c| c.name == name).unwrap().level;
        assert_eq!(level("运行日志"), Level::Ok);
        assert_eq!(level("门禁/风控"), Level::Ok);
        assert_eq!(level("信号链路"), Level::Ok);
        let future = now - chrono::Duration::hours(1);
        let checks = static_checks(&dir, &trading, &alpha, &["ARM".to_string()], future);
        let level = |name: &str| checks.iter().find(|c| c.name == name).unwrap().level;
        assert_eq!(
            level("信号链路"),
            Level::Warn,
            "a future signal is not fresh"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    fn tempfile_dir(tag: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "xnlh_{tag}_{}",
            Utc::now().timestamp_nanos_opt().unwrap_or(0)
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn test_plan_smoke_notional_guard() {
        // 取整后名义必须 ≥ min_cost (与引擎 min_cost 口径一致)
        let m = AssetMeta::new(2, 4, 10.0);
        let p = plan_smoke("X", 100.0, &m).unwrap();
        assert!(p.notional >= 10.0);
    }

    #[test]
    fn test_parse_b_now_and_render() {
        let json = r#"{"asof":"2026-09-20 11:00:00","b_now":0.6714,"n_elig":70}"#;
        assert_eq!(parse_b_now(json), Some(0.6714));
        let checks = vec![
            mk("a", Level::Ok, "d"),
            mk("b", Level::Warn, "d"),
            mk("c", Level::Fail, "d"),
        ];
        let text = render(&checks, Utc::now());
        assert!(text.contains("红 1"), "{}", text);
        assert!(text.contains("禁止交易"));
        assert_eq!(fail_count(&checks), 1);
    }

    // 2026-09-21: 全绿压缩为一行 (每日两次的盘前推送不刷屏), 有黄/红才展开明细
    #[test]
    fn local_backup_age_sets_the_level() {
        let dir = std::env::temp_dir().join(format!("xnlh-pull-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let marker = dir.join(LOCAL_PULL_MARKER);
        assert_eq!(local_backup_check(&marker, Utc::now()).level, Level::Warn);
        std::fs::write(&marker, "").unwrap();
        let now = Utc::now();
        for (days, level) in [
            (0, Level::Ok),
            (2, Level::Ok),
            (3, Level::Warn),
            (5, Level::Warn),
            (6, Level::Fail),
            (30, Level::Fail),
        ] {
            let later = now + chrono::Duration::days(days) + chrono::Duration::minutes(1);
            assert_eq!(
                local_backup_check(&marker, later).level,
                level,
                "{days} days"
            );
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn test_render_all_green_is_compact() {
        let checks = vec![mk("a", Level::Ok, "d"), mk("b", Level::Ok, "d")];
        let text = render(&checks, Utc::now());
        assert_eq!(text.lines().count(), 1, "全绿应压成一行: {}", text);
        assert!(text.contains("2/2 全绿"), "{}", text);
        assert!(text.contains("放行"), "{}", text);
    }

    #[test]
    fn test_parse_asof_and_freshness() {
        let json = r#"{"asof":"2026-09-20 11:00:00","b_now":0.6714,"n_elig":70}"#;
        assert_eq!(parse_asof(json), Some("2026-09-20 11:00:00".to_string()));

        let now = crate::heartbeat::parse_any_datetime("2026-09-20 12:00:00").unwrap();
        let dt = crate::heartbeat::parse_any_datetime("2026-09-20 11:00:00").unwrap();
        let age_hours = (now - dt).num_seconds() as f64 / 3600.0;
        assert!((age_hours - 1.0).abs() < 1e-6);
        assert!(age_hours <= 36.0, "1 小时数据为新鲜数据");

        let stale_now = crate::heartbeat::parse_any_datetime("2026-09-22 00:00:00").unwrap();
        let stale_age_hours = (stale_now - dt).num_seconds() as f64 / 3600.0;
        assert!(stale_age_hours > 36.0, "37 小时数据应判为陈旧");
    }
}
