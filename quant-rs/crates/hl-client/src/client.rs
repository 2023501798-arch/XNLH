use crate::config::HlConfig;
use crate::models::OrderQueryPurpose;
use crate::models::{
    CancelOutcome, HlEquity, HlFill, HlOpenOrder, HlPosition, OrderExecutionResult,
    OrderFillSummary, OrderIntent, OrderKind, OrderOutcome, OrderQueryExpectation,
    OrderStatusQuery, OrderTif,
};
use anyhow::{anyhow, Result};
use chrono::{TimeZone, Utc};
use ethers_signers::LocalWallet;
use futures_util::{SinkExt, StreamExt};
use hyperliquid_rust_sdk::{
    BaseUrl, ClientCancelRequest, ClientCancelRequestCloid, ClientLimit, ClientOrder,
    ClientOrderRequest, ClientTrigger, ExchangeClient, ExchangeDataStatus, ExchangeResponseStatus,
    InfoClient,
};
use quant_core::{AssetMeta, Bar, ClientOrderId, Price, Quantity, Symbol};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;
use tokio_tungstenite::connect_async;
use tokio_tungstenite::tungstenite::protocol::Message as WsMessage;

/// 全量扫全部 HIP-3 DEX 的最小间隔 (秒)。主循环 1s 一轮, 不节流就是 11 次/秒 = 660 次/分钟。
const FULL_DEX_SCAN_SECS: u64 = 30;
/// DEX 扫描循环内两次请求之间的最小间隔 (毫秒)。
///
/// 一次全量扫描 = [主 DEX + 10 个 HIP-3] = 11 次请求, 背靠背发出会被 CloudFront 判为突发流量
/// 直接 429; 更糟的是 `post_with_retry` 每次失败还会重试 3 回 —— 10 个 DEX 就是 30 次额外
/// 请求, 形成"失败→重试→更多请求"的雪崩。实测引擎启动瞬间正是这个形态 (30 条 backoff +
/// 10 个 DEX 全灭)。
///
/// 加 150ms 间隔把 11 次摊到约 1.7s, 峰值速率降到个位数/秒, 不再触发突发限流;
/// 而全量扫描本身 30s 才一轮, 这点时间完全在预算内。
const DEX_SCAN_GAP_MS: u64 = 150;
/// 持仓结果缓存秒数。1s 主循环下即使只查 2 个 DEX 也是 120 次/分钟, 实测触发 CloudFront 429;
/// 429 后又退避重试, 形成"失败→重试→更多请求"的雪崩。缓存后降到 ~40 次/分钟。
const POSITION_CACHE_SECS: u64 = 3;
/// 权益缓存秒数。`get_equity` 内部要发**两次**请求 (`user_state` + `user_token_balances`),
/// 主循环 1s 一次 = **120 次/分钟** — 与持仓查询叠加后再次触发 429。
/// 权益用于回撤/熔断判定, 5 秒粒度足够 (非高频交易场景)。
const EQUITY_CACHE_SECS: u64 = 5;
/// T-OBS-21 (2026-10-06): 一次全 DEX 扫描内允许的最大 429 次数, 超过即短路本轮。
///
/// 背景 (实测闭环): 2026-10-06 12:15 选股 (`run_daily` step1.5 串行拉 104 标的)
/// 打满 HL 出口额度, 引擎同分钟的 11 DEX 全扫全部吃到 429。原行为是 11 个 DEX
/// **各自**三连退避 (`delays = [200, 600, 1500]`, 同步 `sleep`) = 11 × 2.3s = 25.3s,
/// 再加 DEX 间 150ms gap, 单次全扫最坏 ≈ 26.8s; 实测 equity 节拍被拖到 62 秒。
///
/// 429 的语义是"额度已满, 别再打了"——在同一次扫描内继续打剩余 DEX 只会让限流
/// 持续更久, 且每个 DEX 拿到的仍是失败。故第 2 个 DEX 也 429 时直接放弃本轮,
/// 沿用上一次的持仓快照 (`cached_positions` 由调用方在 degraded 分支合并保护)。
/// 阈值取 2 而非 1: 偶发单点抖动不该让整轮扫描作废, 但第 2 次连续 429 已足以
/// 判定"额度耗尽"而非"偶发"。
const MAX_429_PER_FULL_SCAN: usize = 2;
/// T-OBS-21: 429 场景下的短退避序列 (毫秒)。
///
/// `post_with_retry` 的默认序列 `[200, 600, 1500]` 对**网络错误**合理, 但对
/// 429 是在错误的消息上加码 —— 限流期间多打两次只会延长限流窗口。429 时改用
/// 单次 250ms 短退避后即放弃 (由调用方决定是否重试/短路), 把最坏拖尾从
/// 2.3s 降到 0.25s。
// T-OPS-42: BACKOFF_429_MS removed (zero-sleep instant short-circuit)

#[derive(Serialize)]
struct CandleReqBody<'a> {
    #[serde(rename = "type")]
    req_type: &'static str,
    req: CandleReq<'a>,
}

#[derive(Serialize)]
struct CandleReq<'a> {
    coin: &'a str,
    interval: &'a str,
    #[serde(rename = "startTime")]
    start_time: i64,
    #[serde(rename = "endTime")]
    end_time: i64,
}

#[derive(Deserialize, Debug, Clone)]
struct HlCandleRaw {
    t: i64,
    o: String,
    c: String,
    h: String,
    l: String,
    v: String,
}

#[derive(Deserialize)]
struct HlMetaResponse {
    universe: Vec<HlAssetMetaItem>,
}

#[derive(Deserialize)]
struct HlAssetMetaItem {
    name: String,
    #[serde(rename = "szDecimals")]
    sz_decimals: u8,
}

include!("asset_identity_generated.rs");

fn asset_alias_pair(symbol: &str) -> Option<(&'static str, &'static str)> {
    ASSET_ALIAS_RULES
        .iter()
        .find_map(|(canonical, native, aliases)| {
            aliases.contains(&symbol).then_some((*canonical, *native))
        })
}

pub fn resolve_hl_api_coin(sym: &str) -> String {
    let upper = sym.trim().to_uppercase();
    for (canonical, native, _) in ASSET_ALIAS_RULES {
        if upper == *canonical
            || upper == *native
            || upper == format!("{ASSET_LEGACY_PREFIX}{native}")
        {
            return format!("{ASSET_DEFAULT_DEX}:{native}");
        }
    }
    if upper.starts_with("XYZ-") {
        let tail = upper.trim_start_matches("XYZ-");
        return format!("xyz:{}", tail);
    }
    if upper.starts_with("xyz:") || upper.starts_with("io:") || upper.contains(':') {
        return sym.to_string();
    }
    if ASSET_MAIN_ROUTES.contains(&upper.as_str()) {
        return upper;
    }
    format!("xyz:{}", upper)
}

const WS_MIDS_FRESH_MS: u64 = 5000;

fn ws_channel_fresh(last_ms: u64, now_ms: u64) -> bool {
    last_ms > 0 && now_ms.saturating_sub(last_ms) < WS_MIDS_FRESH_MS
}

/// Main and xyz are separate WS channels and one can stop while the other flows. A price from a
/// stopped channel is left out rather than served as current, so its positions fall to REST.
fn merge_fresh_mids(
    main: (&HashMap<String, Price>, u64),
    xyz: (&HashMap<String, Price>, u64),
    now_ms: u64,
) -> HashMap<String, Price> {
    let mut merged = HashMap::new();
    for (mids, last_ms) in [main, xyz] {
        if ws_channel_fresh(last_ms, now_ms) {
            merged.extend(mids.iter().map(|(k, v)| (k.clone(), *v)));
        }
    }
    merged
}

pub fn insert_mid_with_aliases(map: &mut HashMap<String, Price>, sym: &str, price: Price) {
    map.insert(sym.to_string(), price);
    let clean = sym.trim_start_matches("xyz:");
    map.insert(clean.to_string(), price);
    map.insert(format!("XYZ-{}", clean), price);
    for (canonical, native, _) in ASSET_ALIAS_RULES {
        if clean == *native {
            map.insert((*canonical).to_string(), price);
            map.insert(format!("{ASSET_LEGACY_PREFIX}{canonical}"), price);
        } else if clean == *canonical {
            map.insert((*native).to_string(), price);
            map.insert(format!("{ASSET_LEGACY_PREFIX}{native}"), price);
        }
    }
}

/// HL API coin (如 "xyz:SNDK"/"xyz:SMSN"/"BTC") → 引擎内部符号 ("SNDK"/"SAMSUNG"/"BTC")。
/// 静态别名来自共享契约；仅 xyz 支持兼容裸名，其他 DEX 保留命名空间。
/// (池内韩股用长名 SAMSUNG/SKHYNIX, xyz DEX 用 SMSN/SKHX)。
pub fn from_hl_api_coin(api_coin: &str) -> String {
    let upper = api_coin.trim().to_uppercase();
    let mut current = upper.as_str();
    let mut explicit_xyz = upper.starts_with(ASSET_LEGACY_PREFIX);
    let mut literal_native = false;
    if let Some((dex, native)) = upper.split_once(':') {
        if native == ASSET_QUOTE_SUFFIX
            && (ASSET_MAIN_ROUTES.contains(&dex) || dex.starts_with(ASSET_LEGACY_PREFIX))
        {
            return from_hl_api_coin(dex);
        }
        if dex != ASSET_DEFAULT_DEX.to_uppercase() || native.contains(':') {
            return upper;
        }
        current = native;
        explicit_xyz = true;
        literal_native = true;
    }
    if !literal_native {
        current = current.strip_prefix(ASSET_LEGACY_PREFIX).unwrap_or(current);
        current = current.strip_suffix(ASSET_QUOTE_SUFFIX).unwrap_or(current);
    }
    let canonical = asset_alias_pair(current).map_or(current, |(canonical, _)| canonical);
    if explicit_xyz
        && (ASSET_MAIN_ROUTES.contains(&canonical)
            || canonical.starts_with(ASSET_LEGACY_PREFIX)
            || canonical.ends_with(ASSET_QUOTE_SUFFIX))
    {
        return format!("{}:{canonical}", ASSET_DEFAULT_DEX.to_uppercase());
    }
    canonical.to_string()
}

/// HIP-3 builder-deployed perp 的 L1 Asset ID 官方公式 (docs: Asset IDs):
///   asset = 100000 + perp_dex_index * 10000 + index_in_meta
/// SDK ExchangeClient::new 仅按 meta.universe 的 enumerate 顺序分配 ID,
/// 对 extend 进主数组的 builder DEX 资产会错配 — 本函数注入正确映射
/// (覆盖 extend 期间产生的错误值, 主 DEX 键不受影响)。
/// 解析全部 HIP-3 DEX 名 (perpDexs 非 null 项)。失败退回 ["xyz"] 并 WARN。
async fn resolve_perp_dex_names(http: &reqwest::Client, info_url: &str) -> Vec<String> {
    #[derive(Deserialize)]
    struct PerpDexInfo {
        name: String,
    }
    let payload = serde_json::json!({ "type": "perpDexs" });
    if let Ok(resp) = http.post(info_url).json(&payload).send().await {
        if let Ok(dexs) = resp.json::<Vec<Option<PerpDexInfo>>>().await {
            let names: Vec<String> = dexs.into_iter().flatten().map(|d| d.name).collect();
            if !names.is_empty() {
                return names;
            }
        }
    }
    eprintln!("[HL Client] WARN: perpDexs 解析失败, 退回 [\"xyz\"] (仅查 xyz + 主 DEX)");
    vec!["xyz".to_string()]
}

pub fn apply_builder_dex_asset_ids(
    coin_to_asset: &mut HashMap<String, u32>,
    dex_index: u32,
    universe: &[hyperliquid_rust_sdk::AssetMeta],
) -> usize {
    let base = 100_000u32 + dex_index * 10_000;
    for (i, asset) in universe.iter().enumerate() {
        coin_to_asset.insert(asset.name.clone(), base + i as u32);
    }
    universe.len()
}

/// T-OBS-21: 全 DEX 扫描内遇 429 后是否短路的**纯判定**。
///
/// 抽成自由函数是为可测性 — `get_positions` 的 11-DEX 循环与 `reqwest::Client`
/// 直接耦合, 单测无法打桩 HTTP (无 trait 抽象)。而"连续 N 次 429 是否还继续打
/// 剩余 DEX"是纯逻辑, 值得被测试钉住: 阈值取错 (如 1) 会把偶发单点抖动放大成
/// 整轮扫描作废; 取太大 (如 11) 则等于没短路。
///
/// 返回 `true` = 短路本轮扫描, 沿用上一次的持仓快照。
#[inline]
pub(crate) fn should_short_circuit_429(limited_count: usize) -> bool {
    limited_count >= MAX_429_PER_FULL_SCAN
}

/// T-OBS-21: 遇 429 时的**纯状态转移** — 返回 `(是否短路, 新的 429 计数)`。
///
/// `degraded` 由调用方在 break/continue 两条路径**都**置位 (见 `get_positions`
/// 内的 `any_failed = true`)。这是本工单最关键的契约: 短路后若不标降级,
/// `reconcile_external_closes` 会把"没查到的仓位"当成"已被外部平仓"去撤止损 —
/// 正是 `T-FIX-18` 的 fail-closed 要防的事。
#[inline]
pub(crate) fn on_dex_429(
    limited_count: usize,
    dex_index: usize,
    dex_list_len: usize,
) -> (bool, usize) {
    let new_count = limited_count + 1;
    let brk = should_short_circuit_429(new_count);
    if brk {
        eprintln!(
            "[Positions] [T-OBS-21] short-circuiting DEX scan after {} consecutive 429s (avoiding {} more backoffs)",
            new_count,
            dex_list_len.saturating_sub(dex_index + 1)
        );
    }
    (brk, new_count)
}

/// 同步活跃 DEX 列表 (T-FIX-18):
/// 1. 扫描中有持仓的 DEX 必须加入或保留在 `act`
/// 2. 只有当 DEX 明确返回成功响应且持仓全为 0 时, 才允许从 `act` 剔除
/// 3. 若某 DEX 请求失败/超时, 既不在 hit 也不在 empty_success, 保留在 `act` 中,
///    确保后续节流轮询中持续探测该 DEX, 并维持 `positions_degraded = true`,
///    绝不误判清空导致外部平仓与止损单误撤。
pub fn sync_active_dexs(act: &mut Vec<String>, hit_dexs: &[String], empty_success_dexs: &[String]) {
    for d in hit_dexs {
        if !act.contains(d) {
            act.push(d.clone());
        }
    }
    for d in empty_success_dexs {
        act.retain(|x| x != d);
    }
}

/// 解析 DEX 持仓响应结果结构体 (T-FIX-20261017-RS-POSITION-INPUT)
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct ParsedPositions {
    pub positions: Vec<HlPosition>,
    pub has_effective_pos: bool,
    pub has_invalid_record: bool,
}

/// 解析单个 DEX 的 clearinghouseState 返回的 asset_positions (T-FIX-20261017-RS-POSITION-INPUT)。
///
/// 契约:
/// 1. szi 为空串、无法解析、NaN 或 ±Inf: 视为坏记录 (has_invalid_record = true)，
///    绝不生成该条持仓 (NaN/Inf 严禁进入 HlPosition)，且不得当成 0 仓。
/// 2. 有限有效值:
///    - sz.abs() < 1e-8: 真零仓或粉尘，过滤跳过 (不生成持仓，但不算坏记录)。
///    - sz.abs() >= 1e-8: 有效持仓 (has_effective_pos = true)，生成 HlPosition。
/// 3. 混合有效与无效记录: 允许保留有效部分进入 positions，但整体 has_invalid_record = true。
pub(crate) fn parse_clearinghouse_positions(
    asset_positions: &[hyperliquid_rust_sdk::AssetPosition],
) -> ParsedPositions {
    let mut positions = Vec::new();
    let mut has_effective_pos = false;
    let mut has_invalid_record = false;

    for asset_pos in asset_positions {
        let pos = &asset_pos.position;
        let parsed_sz = pos.szi.trim().parse::<f64>();
        let size = match parsed_sz {
            Ok(sz) if sz.is_finite() => sz,
            _ => {
                eprintln!(
                    "[Positions] WARN: invalid szi '{:?}' for coin '{}' — marking dex as incomplete",
                    pos.szi, pos.coin
                );
                has_invalid_record = true;
                continue;
            }
        };

        if size.abs() < 1e-8 {
            continue;
        }

        has_effective_pos = true;

        let entry_price = pos
            .entry_px
            .as_deref()
            .and_then(|p| p.parse::<f64>().ok())
            .and_then(Price::new);
        let unrealized_pnl: f64 = pos.unrealized_pnl.parse().unwrap_or(0.0);
        let return_on_equity: f64 = pos.return_on_equity.parse().unwrap_or(0.0);
        let liquidation_price = pos
            .liquidation_px
            .as_deref()
            .and_then(|p| p.parse::<f64>().ok())
            .and_then(Price::new);
        let margin_used: f64 = pos.margin_used.parse().unwrap_or(0.0);

        positions.push(HlPosition {
            symbol: Symbol::new(from_hl_api_coin(&pos.coin)),
            size,
            entry_price,
            unrealized_pnl,
            return_on_equity,
            liquidation_price,
            margin_used,
            max_leverage: pos.max_leverage,
        });
    }

    ParsedPositions {
        positions,
        has_effective_pos,
        has_invalid_record,
    }
}

/// 记录某 DEX 为未决状态（不存在则追加）
#[inline]
pub(crate) fn mark_dex_pending(pending: &mut Vec<String>, dex: &str) {
    if !pending.iter().any(|d| d == dex) {
        pending.push(dex.to_string());
    }
}

/// 清除某 DEX 的未决状态（明确成功且完整后移出）
#[inline]
pub(crate) fn resolve_dex_pending(pending: &mut Vec<String>, dex: &str) {
    pending.retain(|d| d != dex);
}

/// 构建本轮 DEX 扫描列表 (T-FIX-20261017-RS-POSITION-INPUT):
/// - do_full 为 true: 包含 None (主 DEX) + 全部 HIP-3 DEX (perp_dex_names);
/// - do_full 为 false: 包含 None (主 DEX) + active_dexs (有仓 DEX) + pending_dexs (未决 DEX, 去重避免重复请求)。
pub(crate) fn build_dex_scan_list<'a>(
    do_full: bool,
    perp_dex_names: &'a [String],
    active_dexs: &'a [String],
    pending_dexs: &'a [String],
) -> Vec<Option<&'a str>> {
    let mut dex_list: Vec<Option<&'a str>> = vec![None];
    if do_full {
        dex_list.extend(perp_dex_names.iter().map(|d| Some(d.as_str())));
    } else {
        for d in active_dexs {
            dex_list.push(Some(d.as_str()));
        }
        for d in pending_dexs {
            if !active_dexs.contains(d) {
                dex_list.push(Some(d.as_str()));
            }
        }
    }
    dex_list
}

fn agent_valid_until_ms(agents: &serde_json::Value, address: &str) -> Option<i64> {
    agents.as_array()?.iter().find_map(|agent| {
        agent["address"]
            .as_str()
            .is_some_and(|a| a.eq_ignore_ascii_case(address))
            .then(|| agent["validUntil"].as_i64())
            .flatten()
    })
}

/// The one named DEX whose assets the exchange client can trade.
const TRADING_DEX: &str = "xyz";
const OPTIONAL_DEX_TIMEOUT_SECS: u64 = 1;

/// A DEX we cannot trade on and hold nothing on cannot change what the engine must do, so its
/// outage must not stop entries for the whole account.
fn dex_affects_trading(dex: Option<&str>, active_dexs: &[String]) -> bool {
    dex.is_none_or(|d| d == TRADING_DEX || active_dexs.iter().any(|a| a == d))
}

fn order_scan_list<'a>(
    perp_dex_names: &'a [String],
    active_dexs: &'a [String],
    pending_dexs: &'a [String],
) -> Vec<Option<&'a str>> {
    let mut list = build_dex_scan_list(false, perp_dex_names, active_dexs, pending_dexs);
    if perp_dex_names.iter().any(|d| d == TRADING_DEX) && !list.contains(&Some(TRADING_DEX)) {
        list.insert(1, Some(TRADING_DEX));
    }
    list
}

/// 跟踪单轮 DEX 扫描的未决变更与成功事实 (T-FIX-20261017-RS-POSITION-INPUT)
#[derive(Debug, Default, Clone, PartialEq)]
pub(crate) struct DexScanBatchOutcome {
    pub hit_dexs: Vec<String>,
    pub empty_success_dexs: Vec<String>,
    pub pending_to_add: Vec<String>,
    pub pending_to_remove: Vec<String>,
    pub any_failed: bool,
}

impl DexScanBatchOutcome {
    pub(crate) fn new() -> Self {
        Self::default()
    }

    /// 标记某个命名 DEX 访问失败或数据不完整（网络/HTTP/JSON/坏数据）
    pub(crate) fn record_failure(&mut self, dex: Option<&str>) {
        self.any_failed = true;
        if let Some(d) = dex {
            mark_dex_pending(&mut self.pending_to_add, d);
        }
    }

    /// 记录某个命名 DEX 的解析结果
    pub(crate) fn record_parsed(&mut self, dex: Option<&str>, parsed: &ParsedPositions) {
        if parsed.has_invalid_record {
            // 坏记录标记失败并加入未决
            self.any_failed = true;
            if let Some(d) = dex {
                mark_dex_pending(&mut self.pending_to_add, d);
            }
        } else if let Some(d) = dex {
            // R1 修复: 收到可信完整成功响应，向 pending_to_remove 追加该 DEX，供后续解除
            mark_dex_pending(&mut self.pending_to_remove, d);
        }

        if parsed.has_effective_pos {
            if let Some(d) = dex {
                let name = d.to_string();
                if !self.hit_dexs.contains(&name) {
                    self.hit_dexs.push(name);
                }
            }
        } else if let Some(d) = dex {
            // 只有既无有效仓位又无坏记录，才算明确成功空仓
            if !parsed.has_invalid_record {
                self.empty_success_dexs.push(d.to_string());
            }
        }
    }

    /// R2 修复: 当发生 429 短路等提前中断时，将扫描列表中尚未执行的全部剩余命名 DEX 纳入未决
    pub(crate) fn record_short_circuit_skipped<'a, I>(&mut self, remaining_dexs: I)
    where
        I: IntoIterator<Item = Option<&'a str>>,
    {
        self.any_failed = true;
        for d in remaining_dexs.into_iter().flatten() {
            mark_dex_pending(&mut self.pending_to_add, d);
        }
    }

    /// 将本轮累积的状态原子提交到持久状态 (active_dexs, pending_dexs)，并计算最终降级状态
    pub(crate) fn commit(
        self,
        active_dexs: &mut Vec<String>,
        pending_dexs: &mut Vec<String>,
    ) -> bool {
        // 1. 同步 active_dexs
        sync_active_dexs(active_dexs, &self.hit_dexs, &self.empty_success_dexs);

        // 2. 更新 pending_dexs: 先添加待决项，再解除成功项
        for d in &self.pending_to_add {
            mark_dex_pending(pending_dexs, d);
        }
        for d in &self.pending_to_remove {
            resolve_dex_pending(pending_dexs, d);
        }

        // 3. 计算本轮最终降级状态 (反稀释不变量)
        let has_pending = !pending_dexs.is_empty();
        self.any_failed || has_pending
    }
}

/// Builder asset IDs require a successful current DEX-index response, never a guessed index.
async fn resolve_perp_dex_index(
    http: &reqwest::Client,
    info_url: &str,
    dex_name: &str,
) -> Result<u32> {
    #[derive(Deserialize)]
    struct PerpDexInfo {
        name: String,
    }
    let resp = http
        .post(info_url)
        .json(&serde_json::json!({"type":"perpDexs"}))
        .send()
        .await?;
    anyhow::ensure!(
        resp.status().is_success(),
        "DEX index response {}",
        resp.status()
    );
    let dexs: Vec<Option<PerpDexInfo>> = resp.json().await?;
    anyhow::ensure!(
        dexs.first().is_some_and(Option::is_none),
        "DEX registry missing main reserved slot"
    );
    anyhow::ensure!(
        dexs.iter()
            .filter(|d| d.as_ref().is_some_and(|d| d.name == dex_name))
            .count()
            == 1,
        "DEX index is missing or ambiguous for {}",
        dex_name
    );
    let index = dexs
        .iter()
        .position(|d| d.as_ref().is_some_and(|d| d.name == dex_name))
        .ok_or_else(|| anyhow!("DEX index missing for {}", dex_name))?;
    Ok(u32::try_from(index)?)
}

/// HL 限价/触发价必须 ≤5 位有效数字 (docs: exchange-endpoint "Valid prices"),
/// 否则 "Order has invalid price" 拒单。xyz DEX K 线价 (mark 价精度) 常带 6 位
/// (如 SNDK 1719.45) — round 到 5 位有效数字网格点 (网格点本身恒为合法价,
/// half 边界无论进位方向均合法, 浮点噪声只会造成 ≤1 tick 的取整方向差异)。
pub fn round_px_5_sig_figs(px: f64) -> f64 {
    if !px.is_finite() || px <= 0.0 {
        return px;
    }
    let mag = px.abs().log10().floor() as i32; // @contract-exempt:C-06 数量级探取; 本函数即 C-06 要求的唯一价格取整实现 (HL 5 位有效数字规则)
    let factor = 10f64.powi(4 - mag); // 保留 5 位有效数字的缩放因子 (-> 10)
    (px * factor).round() / factor // @contract-exempt:C-06 同上: 单一取整实现内部
}

pub struct HlClient {
    pub config: HlConfig,
    pub info: Arc<InfoClient>,
    pub exchange: Arc<tokio::sync::RwLock<ExchangeClient>>,
    pub http: reqwest::Client,
    pub ws_mids: Arc<tokio::sync::RwLock<HashMap<String, Price>>>,
    pub last_ws_ts_ms: Arc<std::sync::atomic::AtomicU64>,
    last_ws_xyz_ts_ms: Arc<std::sync::atomic::AtomicU64>,
    pub mids_watch_tx: tokio::sync::watch::Sender<Arc<HashMap<String, Price>>>,
    /// 全部 HIP-3 builder DEX 名 (init 时解析一次)。
    /// 供 `get_positions` 跨 DEX 聚合 —— 不再硬编码 `["xyz"]`。
    pub perp_dex_names: Vec<String>,
    /// 上次查到有持仓的 DEX — 稳态只查这些, 避免每轮扫全部 10 个 HIP-3 DEX 触发 429
    active_dexs: std::sync::Mutex<Vec<String>>,
    last_full_dex_scan: std::sync::Mutex<Option<std::time::Instant>>,
    /// T-OPS-36: 429 限流静默退避冷却截止时刻 (退避期内停止向 CloudFront 发送试探请求)
    pub rate_limit_cooldown_until: Arc<std::sync::Mutex<Option<std::time::Instant>>>,
    /// The ledger collector backs off on its own: its 429 must not blind stop and position checks.
    ledger_cooldown_until: Arc<std::sync::Mutex<Option<std::time::Instant>>>,
    /// 持仓缓存 (读取时刻, 结果) — 避免 1s 主循环把 API 打满
    position_cache: std::sync::Mutex<Option<(std::time::Instant, Vec<HlPosition>)>>,
    equity_cache: std::sync::Mutex<Option<(std::time::Instant, HlEquity)>>,
    /// 上次 get_positions 是否有 DEX 查询失败 — 持仓视图不完整时必须拒绝开仓
    positions_degraded: std::sync::Mutex<bool>,
    /// T-FIX-20261017-RS-POSITION-INPUT: 记录处于未决/查询失败/数据不完整的 HIP-3 DEX 名。
    /// 必须持续重查直到收到明确成功且数据完整的响应，防止非全量扫描跳过导致假恢复。
    pending_dexs: std::sync::Mutex<Vec<String>>,
}

impl HlClient {
    pub async fn new(config: HlConfig) -> Result<Self> {
        let base_url = if config.is_testnet {
            BaseUrl::Testnet
        } else {
            BaseUrl::Mainnet
        };

        let wallet: LocalWallet = config
            .agent_private_key
            .parse()
            .map_err(|e| anyhow!("Failed to parse agent private key: {}", e))?;

        // T-OPS-36: 为底层 SDK 注入带 5s 应用层超时的 HTTP 客户端，避免 /info 与 /exchange 无限挂起
        let sdk_http = reqwest::Client::builder()
            .timeout(Duration::from_secs(5))
            .build()
            .unwrap_or_default();

        let info = Arc::new(
            InfoClient::new(Some(sdk_http.clone()), Some(base_url))
                .await
                .map_err(|e| anyhow!("Failed to create InfoClient: {:?}", e))?,
        );

        let mut combined_meta = info
            .meta()
            .await
            .map_err(|e| anyhow!("Failed to fetch main meta: {:?}", e))?;

        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(10))
            .build()
            .unwrap_or_default();

        // 核心修复: 加载 'xyz' DEX (HIP-2 股票资产) 的 universe，合流进 meta 以支持杠杆与下单
        let xyz_payload = serde_json::json!({
            "type": "meta",
            "dex": "xyz"
        });
        let mut xyz_universe: Vec<hyperliquid_rust_sdk::AssetMeta> = Vec::new();
        let mut xyz_index = None;
        if let Ok(resp) = http.post(config.info_url()).json(&xyz_payload).send().await {
            if let Ok(xyz_meta) = resp.json::<hyperliquid_rust_sdk::Meta>().await {
                println!(
                    "[HL Client] Merged {} HIP-2 assets from 'xyz' DEX into ExchangeClient meta",
                    xyz_meta.universe.len()
                );
                if let Ok(index) = resolve_perp_dex_index(&http, config.info_url(), "xyz").await {
                    xyz_index = Some(index);
                    combined_meta
                        .universe
                        .extend(xyz_meta.universe.iter().cloned());
                    xyz_universe = xyz_meta.universe;
                } else {
                    eprintln!(
                        "[HL Client] xyz asset IDs unavailable; will retry metadata before entry"
                    );
                }
            }
        }

        let mut exchange = ExchangeClient::new(
            Some(sdk_http),
            wallet,
            Some(base_url),
            Some(combined_meta),
            config.vault_address,
        )
        .await
        .map_err(|e| anyhow!("Failed to create ExchangeClient: {:?}", e))?;

        // P0 修复 (信号未下单事故): SDK ExchangeClient::new 按合并数组
        // enumerate 分配 asset ID — extend 进来的 xyz 资产被错配为主 DEX 末尾延续
        // index (实测 xyz:SNDK 被分配 234+16=250, 超出主 DEX 有效范围) → L1 拒单。
        // 按官方公式注入正确映射 (docs: Asset IDs):
        //   builder-deployed perp asset = 100000 + perp_dex_index * 10000 + index_in_meta
        // 主网 xyz dex_index=1 → xyz:SNDK = 110016; 主 DEX 键 (0..233) 不受影响。
        if let Some(dex_index) = xyz_index {
            let n =
                apply_builder_dex_asset_ids(&mut exchange.coin_to_asset, dex_index, &xyz_universe);
            println!(
                "[HL Client] Corrected {} xyz asset IDs via builder-dex formula (dex_index={}, e.g. xyz:SNDK -> {})",
                n,
                dex_index,
                100_000u32 + dex_index * 10_000 + 16
            );
        }

        let exchange = Arc::new(tokio::sync::RwLock::new(exchange));

        let ws_mids = Arc::new(tokio::sync::RwLock::new(HashMap::new()));
        let last_ws_ts_ms = Arc::new(std::sync::atomic::AtomicU64::new(0));
        let last_ws_xyz_ts_ms = Arc::new(std::sync::atomic::AtomicU64::new(0));
        let (mids_watch_tx, _) = tokio::sync::watch::channel(Arc::new(HashMap::new()));

        let ws_mids_clone = Arc::clone(&ws_mids);
        let last_ws_ts_clone = Arc::clone(&last_ws_ts_ms);
        let last_ws_xyz_ts_clone = Arc::clone(&last_ws_xyz_ts_ms);
        let mids_watch_tx_clone = mids_watch_tx.clone();

        let ws_url = config.ws_url().to_string();
        tokio::spawn(async move {
            let mut main_mids: HashMap<String, Price> = HashMap::new();
            let mut xyz_mids: HashMap<String, Price> = HashMap::new();
            loop {
                match connect_async(&ws_url).await {
                    Ok((mut ws_stream, _)) => {
                        println!("[WS Feed] Connected to Hyperliquid WebSocket ({})", ws_url);
                        // 1. 订阅 main DEX (原生 Crypto)
                        let sub_main = serde_json::json!({
                            "method": "subscribe",
                            "subscription": {"type": "allMids"}
                        });
                        let _ = ws_stream
                            .send(WsMessage::Text(sub_main.to_string().into()))
                            .await;

                        // 2. 订阅 xyz DEX (HIP-2 股票与 TradFi 资产)
                        let sub_xyz = serde_json::json!({
                            "method": "subscribe",
                            "subscription": {"type": "allMids", "dex": "xyz"}
                        });
                        let _ = ws_stream
                            .send(WsMessage::Text(sub_xyz.to_string().into()))
                            .await;
                        println!("[WS Feed] Subscribed to AllMids (main + xyz DEX)");

                        let mut ping_interval = tokio::time::interval(Duration::from_secs(20));
                        ping_interval.tick().await;

                        loop {
                            tokio::select! {
                                _ = ping_interval.tick() => {
                                    let ping_msg = serde_json::json!({"method": "ping"});
                                    if let Err(e) = ws_stream.send(WsMessage::Text(ping_msg.to_string().into())).await {
                                        eprintln!("[WS Feed] Ping failed: {:?}, reconnecting...", e);
                                        break;
                                    }
                                }
                                msg_opt = ws_stream.next() => {
                                    match msg_opt {
                                        Some(Ok(WsMessage::Text(txt))) => {
                                            if let Ok(val) = serde_json::from_str::<serde_json::Value>(&txt) {
                                                if val.get("channel").and_then(|c| c.as_str()) == Some("allMids") {
                                                    if let Some(mids) = val.get("data").and_then(|d| d.get("mids")).and_then(|m| m.as_object()) {
                                                        let is_xyz = mids.keys().next().is_some_and(|k| k.starts_with("xyz:"));
                                                        let channel = if is_xyz { &mut xyz_mids } else { &mut main_mids };
                                                        for (k, v) in mids {
                                                            if let Some(s) = v.as_str() {
                                                                if let Ok(pf) = s.parse::<f64>() {
                                                                    if let Some(p) = Price::new(pf) {
                                                                        insert_mid_with_aliases(channel, k, p);
                                                                    }
                                                                }
                                                            }
                                                        }
                                                        let now_ms = Utc::now().timestamp_millis() as u64;
                                                        let clock = if is_xyz { &last_ws_xyz_ts_clone } else { &last_ws_ts_clone };
                                                        clock.store(now_ms, std::sync::atomic::Ordering::Relaxed);
                                                        let fresh = merge_fresh_mids(
                                                            (&main_mids, last_ws_ts_clone.load(std::sync::atomic::Ordering::Relaxed)),
                                                            (&xyz_mids, last_ws_xyz_ts_clone.load(std::sync::atomic::Ordering::Relaxed)),
                                                            now_ms,
                                                        );
                                                        let arc_map = Arc::new(fresh.clone());
                                                        *ws_mids_clone.write().await = fresh;
                                                        let _ = mids_watch_tx_clone.send(arc_map);
                                                    }
                                                }
                                            }
                                        }
                                        Some(Ok(WsMessage::Ping(p))) => {
                                            let _ = ws_stream.send(WsMessage::Pong(p)).await;
                                        }
                                        Some(Ok(WsMessage::Close(_))) => {
                                            eprintln!("[WS Feed] Server closed stream, reconnecting in 2s...");
                                            break;
                                        }
                                        Some(Err(e)) => {
                                            eprintln!("[WS Feed] Stream error: {:?}, reconnecting in 2s...", e);
                                            break;
                                        }
                                        None => {
                                            eprintln!("[WS Feed] Stream ended, reconnecting in 2s...");
                                            break;
                                        }
                                        _ => {}
                                    }
                                }
                            }
                        }
                    }
                    Err(e) => {
                        eprintln!("[WS Feed] Connection failed: {:?}, retrying in 3s...", e);
                        tokio::time::sleep(Duration::from_secs(3)).await;
                    }
                }
                tokio::time::sleep(Duration::from_secs(2)).await;
            }
        });

        // 动态解析全部 HIP-3 DEX 名 (替代硬编码 ["xyz"])
        let perp_dex_names = resolve_perp_dex_names(&http, config.info_url()).await;
        println!(
            "[HL Client] Resolved {} HIP-3 DEX(s) for position aggregation: {:?}",
            perp_dex_names.len(),
            perp_dex_names
        );

        Ok(Self {
            config,
            info,
            exchange,
            http,
            ws_mids,
            last_ws_ts_ms,
            last_ws_xyz_ts_ms,
            mids_watch_tx,
            perp_dex_names,
            active_dexs: std::sync::Mutex::new(Vec::new()),
            last_full_dex_scan: std::sync::Mutex::new(None),
            rate_limit_cooldown_until: Arc::new(std::sync::Mutex::new(None)),
            ledger_cooldown_until: Arc::new(std::sync::Mutex::new(None)),
            position_cache: std::sync::Mutex::new(None),
            equity_cache: std::sync::Mutex::new(None),
            positions_degraded: std::sync::Mutex::new(false),
            pending_dexs: std::sync::Mutex::new(Vec::new()),
        })
    }

    pub async fn from_env() -> Result<Self> {
        let cfg = HlConfig::from_env()?;
        Self::new(cfg).await
    }

    pub async fn get_equity(&self) -> Result<HlEquity> {
        // 缓存命中直接返回 —— 见 EQUITY_CACHE_SECS: 本函数每次发 2 个请求,
        // 主循环 1s 一次即 120 次/分钟, 是与持仓查询叠加触发 429 的主因。
        {
            let cache = self.equity_cache.lock().unwrap();
            if let Some((t, cached)) = cache.as_ref() {
                if t.elapsed() < Duration::from_secs(EQUITY_CACHE_SECS) {
                    return Ok(cached.clone());
                }
            }
        }

        let master = self.config.master_address;
        let user_state = self
            .info
            .user_state(master)
            .await
            .map_err(|e| anyhow!("Failed to get user state for {master}: {:?}", e))?;

        // 统一账户真实权益 = 现货 USDC total (已实证含全部 DEX 浮盈)。旧实现只在主
        // DEX<=0 时才用 spot, 主 DEX 一旦有仓就会漏掉 xyz 的保证金与浮亏。
        // 主 DEX 的 margin_summary (各 perp DEX 独立计, 只代表主 DEX)
        // 取数可信性: 主 DEX account_value 必须成功解析为有限值。原实现用
        // `.unwrap_or(0.0)` 把"字段缺失/非数字"静默转成 0.0, 与"账户真的没钱"
        // 无法区分 —— 而 breaker 见到 0.0 就会做 FRESH-START 时代重置
        // (清 peak/连亏/熔断闩锁), 一次取数异常即可改写风控基准。
        let main_dex_raw = user_state.margin_summary.account_value.as_str();
        let main_dex_val: f64 = main_dex_raw.parse().unwrap_or(0.0);
        let mut equity_trusted = main_dex_raw.parse::<f64>().is_ok_and(|v| v.is_finite());
        let total_margin_used: f64 = user_state
            .margin_summary
            .total_margin_used
            .parse()
            .unwrap_or(0.0);
        let total_ntl_pos: f64 = user_state
            .margin_summary
            .total_ntl_pos
            .parse()
            .unwrap_or(0.0);
        let total_raw_usd: f64 = user_state
            .margin_summary
            .total_raw_usd
            .parse()
            .unwrap_or(0.0);
        let withdrawable = user_state.withdrawable.parse().unwrap_or(0.0);
        let mut account_val = main_dex_val;

        // 现货 USDC 口径 + 取数可信性判定, 全部收在 `resolve_spot_equity` 内
        // (纯函数, 四种边界可单测)。
        let spot = self
            .info
            .user_token_balances(master)
            .await
            .ok()
            .map(|resp| resolve_spot_equity(&resp, main_dex_val));
        if let Some((usdc, trusted)) = spot {
            account_val = usdc;
            equity_trusted &= trusted;
        } else {
            // 现货查询失败 (HTTP 429/超时) → 口径不完整, 保留主 DEX 值但不可信
            equity_trusted = false;
            if main_dex_val > 0.0 {
                eprintln!(
                    "[HL Client] WARN: 现货 USDC 查询失败, equity 退回主 DEX 值 {:.4} \
                     (可能漏掉 HIP-3 DEX 的保证金与浮亏)",
                    main_dex_val
                );
            }
        }

        let equity = HlEquity {
            account_value: account_val,
            total_margin_used,
            total_ntl_pos,
            total_raw_usd,
            withdrawable,
            equity_trusted,
            updated_at: Utc::now(),
        };
        // 仅成功路径写缓存 (失败不缓存, 下轮重试)
        *self.equity_cache.lock().unwrap() = Some((std::time::Instant::now(), equity.clone()));
        Ok(equity)
    }

    pub async fn get_positions(&self) -> Result<Vec<HlPosition>> {
        // P0 修复 (): SDK 0.6.0 的 user_state 不支持 dex 参数,
        // xyz DEX 持仓完全不可见 → 引擎失明 + reconcile_external_closes 误判清键。
        // 手动聚合主 DEX + xyz 两次 clearinghouseState 查询 (与 Python broker
        // _get_user_state(dex) 多 DEX 轮询同源)。
        // 注意: type 必须为 "clearinghouseState" (小写 h — camelCase 拼写被 API 422 拒绝;
        // 官方文档与实现不一致, Rust SDK 与 Python 自研客户端均用小写 h)。
        let master = self.config.master_address;
        let mut positions = Vec::new();
        {
            let cache = self.position_cache.lock().unwrap();
            if let Some((t, cached)) = cache.as_ref() {
                if t.elapsed() < Duration::from_secs(POSITION_CACHE_SECS) {
                    return Ok(cached.clone());
                }
            }
        }

        // T-OPS-36: 429 限流静默冷却保护 — 若处于退避期，停止发起网络试探并沿用降级快照
        {
            let cooldown = self.rate_limit_cooldown_until.lock().unwrap();
            if let Some(until) = *cooldown {
                if std::time::Instant::now() < until {
                    *self.positions_degraded.lock().unwrap() = true;
                    let cache = self.position_cache.lock().unwrap();
                    if let Some((_, cached)) = cache.as_ref() {
                        return Ok(cached.clone());
                    }
                    return Err(RateLimited {
                        source: anyhow!("positions unknown during rate-limit cooldown"),
                    }
                    .into());
                }
            }
        }

        // 全量扫描按 FULL_DEX_SCAN_SECS 节流: 稳态只查主 DEX + 上次有仓的 DEX。
        // 不节流时 1s 主循环 × 11 DEX = 660 次/分钟, 启动实测直接被打到 429。
        let do_full = {
            let mut last = self.last_full_dex_scan.lock().unwrap();
            let due = match *last {
                None => true,
                Some(t) => t.elapsed() >= Duration::from_secs(FULL_DEX_SCAN_SECS),
            };
            if due {
                *last = Some(std::time::Instant::now());
            }
            due
        };
        let cached_active = self.active_dexs.lock().unwrap().clone();
        let cached_pending = self.pending_dexs.lock().unwrap().clone();
        let dex_list = build_dex_scan_list(
            do_full,
            &self.perp_dex_names,
            &cached_active,
            &cached_pending,
        );
        let mut outcome = DexScanBatchOutcome::new();
        // T-OBS-21: 本轮扫描已遇到的 429 次数。达到 MAX_429_PER_FULL_SCAN 即短路 —
        // 额度的语义是"别再打了", 继续打剩余 DEX 只会延长限流窗口且仍拿不到数据。
        let mut limited_count = 0usize;
        let dex_list_len = dex_list.len(); // into_iter 前取长度, 供短路时报告剩余数
        for (i, dex) in dex_list.iter().copied().enumerate() {
            // 请求间留间隔 — 见 DEX_SCAN_GAP_MS 注释 (防 CloudFront 突发限流)
            if i > 0 {
                tokio::time::sleep(Duration::from_millis(DEX_SCAN_GAP_MS)).await;
            }
            let mut payload = serde_json::json!({
                "type": "clearinghouseState",
                "user": master,
            });
            if let Some(d) = dex {
                payload["dex"] = serde_json::json!(d);
            }
            // 单 DEX 失败不上抛 — 避免 flx/vntl/hyna 等非主要 DEX 的偶发网络错误
            // 炸掉整条风控链路（止损评估/SL 补挂/equity 记录全部跳过）。
            // 主 DEX (dex=None) 失败同样降级：继续用其他 DEX 已收集的持仓。
            let affects_trading = dex_affects_trading(dex, &cached_active);
            let response = if affects_trading {
                self.post_with_retry(&payload).await
            } else {
                self.post_once_briefly(&payload).await
            };
            let resp = match response {
                Ok(r) => r,
                Err(e) => {
                    if affects_trading {
                        outcome.record_failure(dex);
                    }
                    if is_rate_limited(&e) {
                        // 429: 短退避已在 post_with_retry 内完成, 这里只计数并短路。
                        // 判定逻辑抽成 on_dex_429 (纯函数, 可单测) — 见其文档。
                        let (brk, new_count) = on_dex_429(limited_count, i, dex_list_len);
                        limited_count = new_count;
                        eprintln!(
                            "[Positions] WARN: clearinghouseState (dex={:?}) 429 rate limited ({}/{})",
                            dex, limited_count, MAX_429_PER_FULL_SCAN
                        );
                        if brk {
                            // R2: 429 短路时，将扫描列表中尚未执行的全部剩余命名 DEX 纳入未决
                            let skipped: Vec<_> = dex_list
                                .iter()
                                .skip(i + 1)
                                .copied()
                                .filter(|d| dex_affects_trading(*d, &cached_active))
                                .collect();
                            if !skipped.is_empty() {
                                outcome.record_short_circuit_skipped(skipped);
                            }
                            // T-OPS-36: 触发短路后设置 15 秒静默退避，避免每拍试探延长网关限流惩罚
                            *self.rate_limit_cooldown_until.lock().unwrap() =
                                Some(std::time::Instant::now() + Duration::from_secs(5));
                            break;
                        }
                        continue;
                    }
                    eprintln!("[Positions] WARN: clearinghouseState (dex={:?}) request failed, skipping: {}", dex, e);
                    continue;
                }
            };
            if !resp.status().is_success() {
                eprintln!(
                    "[Positions] WARN: clearinghouseState (dex={:?}) returned {}, skipping",
                    dex,
                    resp.status()
                );
                if affects_trading {
                    outcome.record_failure(dex);
                }
                continue;
            }
            let state: hyperliquid_rust_sdk::UserStateResponse = match resp.json().await {
                Ok(s) => s,
                Err(e) => {
                    eprintln!("[Positions] WARN: failed to parse clearinghouseState (dex={:?}): {}, skipping", dex, e);
                    if affects_trading {
                        outcome.record_failure(dex);
                    }
                    continue;
                }
            };

            let parsed = parse_clearinghouse_positions(&state.asset_positions);
            // R1: 成功响应通过 record_parsed 记录到 pending_to_remove 解除队列
            outcome.record_parsed(dex, &parsed);
            positions.extend(parsed.positions);
        }

        let degraded = {
            let mut act = self.active_dexs.lock().unwrap();
            let mut pend = self.pending_dexs.lock().unwrap();
            outcome.commit(&mut act, &mut pend)
        };

        *self.position_cache.lock().unwrap() = Some((std::time::Instant::now(), positions.clone()));
        *self.positions_degraded.lock().unwrap() = degraded;

        Ok(positions)
    }

    /// When the exchange says this agent wallet stops working, if it lists the wallet at all.
    pub async fn agent_wallet_valid_until_ms(&self) -> Result<Option<i64>> {
        use ethers_signers::Signer;
        let wallet: ethers_signers::LocalWallet = self
            .config
            .agent_private_key
            .parse()
            .map_err(|e| anyhow!("Failed to parse agent private key: {}", e))?;
        let payload = serde_json::json!({
            "type": "extraAgents",
            "user": self.config.master_address,
        });
        let agents: serde_json::Value = self.post_with_retry(&payload).await?.json().await?;
        Ok(agent_valid_until_ms(
            &agents,
            &format!("{:#x}", wallet.address()),
        ))
    }

    /// Export only public query identity + cooldown; never clone the wallet/config private key.
    pub fn readonly_ledger_context(&self) -> Result<ReadonlyLedgerContext> {
        anyhow::ensure!(
            self.config.vault_address.is_none(),
            "vault ledger scope unsupported"
        );
        ReadonlyLedgerContext::new(
            self.config.info_url(),
            if self.config.is_testnet {
                "testnet"
            } else {
                "mainnet"
            },
            &format!("{:#x}", self.config.master_address),
            self.ledger_cooldown_until.clone(),
        )
    }

    pub async fn get_account_evidence(
        &self,
        source: crate::models::LedgerSource,
        window: crate::models::LedgerWindow,
    ) -> Result<crate::models::LedgerBatch> {
        self.readonly_ledger_context()?
            .collect(
                &self.http,
                source,
                window,
                Arc::new(std::sync::atomic::AtomicBool::new(false)),
            )
            .await
    }

    /// 上次持仓查询是否有 DEX 失败 — 为 true 时持仓视图不完整, 不应开仓
    pub fn positions_degraded(&self) -> bool {
        *self.positions_degraded.lock().unwrap()
    }

    /// 全 DEX 聚合挂单 (frontendOpenOrders, 含 trigger 单), 符号归一到引擎内部名。
    /// 当前无调用方 —— SL 兜底只信 shadow_state 本地键。
    /// 成交回报 (对齐 Python broker.fetch_my_trades 的字段契约)。
    /// since_ms 为 None 时取最近 fills, 否则走 userFillsByTime (入场时间戳过滤)。
    pub async fn get_my_trades(&self, since_ms: Option<i64>) -> Result<Vec<HlFill>> {
        let master = self.config.master_address;
        let mut all_fills: Vec<HlFill> = Vec::new();
        let mut cur_since = since_ms;
        let max_pages = 5;

        for page in 0..max_pages {
            let payload = match cur_since {
                Some(t) => serde_json::json!({
                    "type": "userFillsByTime", "user": master, "startTime": t
                }),
                None => serde_json::json!({"type": "userFills", "user": master}),
            };
            let resp = self.post_with_retry(&payload).await?;
            if !resp.status().is_success() {
                anyhow::bail!("userFills HTTP {}", resp.status());
            }
            let raw: serde_json::Value = resp.json().await?;
            let items = match raw.as_array() {
                Some(a) => a,
                None => anyhow::bail!("userFills 返回非数组: {}", raw),
            };

            if items.is_empty() {
                break;
            }

            let mut page_fills = Vec::new();
            let mut page_max_time = 0i64;

            for f in items {
                let coin = f.get("coin").and_then(|c| c.as_str()).unwrap_or("");
                if coin.is_empty() {
                    anyhow::bail!("corrupted fill record in userFills: missing coin in {}", f);
                }
                let raw_side = match f.get("side").and_then(|v| v.as_str()) {
                    Some(s) if !s.trim().is_empty() => s.trim().to_uppercase(),
                    _ => anyhow::bail!("corrupted fill record in userFills: missing side in {}", f),
                };
                let side = if raw_side.starts_with('B') {
                    "buy".to_string()
                } else if raw_side.starts_with('A') || raw_side.starts_with('S') {
                    "sell".to_string()
                } else {
                    anyhow::bail!(
                        "corrupted fill record in userFills: unrecognized side in {}",
                        f
                    );
                };

                let parse_positive_num = |k: &str| -> Result<f64> {
                    let val_opt = match f.get(k) {
                        None | Some(serde_json::Value::Null) => {
                            anyhow::bail!("missing field {}", k)
                        }
                        Some(serde_json::Value::String(s)) => {
                            let trimmed = s.trim();
                            match trimmed.parse::<f64>() {
                                Ok(v) if v.is_finite() && v > 0.0 => v,
                                Ok(v) => anyhow::bail!(
                                    "field {} is non-positive or non-finite: {}",
                                    k,
                                    v
                                ),
                                Err(_) => {
                                    anyhow::bail!("field {} is not a valid number: '{}'", k, s)
                                }
                            }
                        }
                        Some(serde_json::Value::Number(n)) => match n.as_f64() {
                            Some(v) if v.is_finite() && v > 0.0 => v,
                            Some(v) => {
                                anyhow::bail!("field {} is non-positive or non-finite: {}", k, v)
                            }
                            None => {
                                anyhow::bail!("field {} could not be converted to f64: {}", k, n)
                            }
                        },
                        Some(_) => anyhow::bail!("field {} has unexpected JSON type in {}", k, f),
                    };
                    Ok(val_opt)
                };

                let parse_signed_num = |k: &str| -> Result<f64> {
                    match f.get(k) {
                        None | Some(serde_json::Value::Null) => Ok(0.0),
                        Some(serde_json::Value::String(s)) => {
                            let trimmed = s.trim();
                            if trimmed.is_empty() {
                                Ok(0.0)
                            } else {
                                match trimmed.parse::<f64>() {
                                    Ok(v) if v.is_finite() => Ok(v),
                                    Ok(v) => anyhow::bail!("field {} is non-finite: {}", k, v),
                                    Err(_) => {
                                        anyhow::bail!("field {} is not a valid number: '{}'", k, s)
                                    }
                                }
                            }
                        }
                        Some(serde_json::Value::Number(n)) => match n.as_f64() {
                            Some(v) if v.is_finite() => Ok(v),
                            Some(v) => anyhow::bail!("field {} is non-finite: {}", k, v),
                            None => {
                                anyhow::bail!("field {} could not be converted to f64: {}", k, n)
                            }
                        },
                        Some(_) => anyhow::bail!("field {} has unexpected JSON type in {}", k, f),
                    }
                };

                let px = match parse_positive_num("px") {
                    Ok(v) => v,
                    Err(e) => anyhow::bail!("corrupted fill record in userFills: {} in {}", e, f),
                };
                let sz = match parse_positive_num("sz") {
                    Ok(v) => v,
                    Err(e) => anyhow::bail!("corrupted fill record in userFills: {} in {}", e, f),
                };
                let fee = match parse_signed_num("fee") {
                    Ok(v) => v,
                    Err(e) => anyhow::bail!("corrupted fill record in userFills: {} in {}", e, f),
                };
                let closed_pnl = match parse_signed_num("closedPnl") {
                    Ok(v) => v,
                    Err(e) => anyhow::bail!("corrupted fill record in userFills: {} in {}", e, f),
                };

                let time_ms = match f.get("time").and_then(|v| v.as_i64()) {
                    Some(t) if t > 0 => t,
                    _ => anyhow::bail!("corrupted fill record in userFills: invalid time in {}", f),
                };
                if time_ms > page_max_time {
                    page_max_time = time_ms;
                }

                let oid = match f.get("oid").and_then(|v| v.as_u64()) {
                    Some(id) if id > 0 => id,
                    _ => anyhow::bail!("corrupted fill record in userFills: invalid oid in {}", f),
                };
                let tid = f.get("tid").and_then(|v| v.as_u64()).unwrap_or(0);
                let cloid = f
                    .get("cloid")
                    .and_then(|v| v.as_str())
                    .map(|s| s.to_string());

                page_fills.push(HlFill {
                    symbol: Symbol::new(from_hl_api_coin(coin)),
                    side,
                    px,
                    sz,
                    time_ms,
                    fee,
                    closed_pnl,
                    dir: f
                        .get("dir")
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_string(),
                    oid,
                    tid,
                    cloid,
                });
            }

            // 跨页稳定去重合并
            let mut added_count = 0;
            for f in page_fills {
                let is_dup = all_fills.iter().any(|u| {
                    if f.tid > 0 && u.tid > 0 {
                        f.tid == u.tid
                    } else {
                        f.oid == u.oid
                            && f.time_ms == u.time_ms
                            && f.px.to_bits() == u.px.to_bits()
                            && f.sz.to_bits() == u.sz.to_bits()
                            && f.fee.to_bits() == u.fee.to_bits()
                    }
                });
                if !is_dup {
                    all_fills.push(f);
                    added_count += 1;
                }
            }

            // 单页未达 2000 或未设置按时间过滤，说明无后续分页，正常结束
            if since_ms.is_none() || items.len() < 2000 {
                break;
            }

            // D3: 同毫秒饱和无进展检测
            if page > 0 && added_count == 0 {
                anyhow::bail!(
                    "userFills pagination saturated on timestamp {} ms without forward progress",
                    page_max_time
                );
            }

            // D3: 页数预算耗尽检测 (最后一页依然满额，数据被截断)
            if page + 1 == max_pages {
                anyhow::bail!(
                    "userFills pagination exhausted max pages ({}) but more records remain (window truncated)",
                    max_pages
                );
            }

            // D3: 带重叠推进时间戳，防止同毫秒截断漏条目
            cur_since = Some(page_max_time);
        }

        all_fills.sort_by_key(|a| std::cmp::Reverse(a.time_ms));
        Ok(all_fills)
    }

    /// 撤掉全部 DEX 上的所有挂单 (紧急清场)。返回 (成功数, 失败数)。
    pub async fn cancel_all_orders(&self) -> Result<(usize, usize)> {
        // @contract-exempt:C-03 紧急清场命令的设计本意 (全撤); SL 换防流用的是 cancel_by_cloid/by_oid 精确撤
        let orders = self.get_open_orders_all_dexs().await?;
        let mut ok = 0usize;
        let mut failed = 0usize;
        for o in orders {
            match self.cancel_by_oid(&o.symbol, o.oid).await {
                Ok(_) => ok += 1,
                Err(e) => {
                    failed += 1;
                    eprintln!(
                        "[CancelAll] failed to cancel {} oid {}: {}",
                        o.symbol.as_str(),
                        o.oid,
                        e
                    );
                }
            }
        }
        Ok((ok, failed))
    }

    /// Orders on the DEXs this account can trade or holds a position on. The exchange client can
    /// only place orders on main and xyz, so no engine order can rest anywhere else. Each DEX costs
    /// 20 weight; scanning all 11 every 5s while holding is more than twice the 1200/min limit.
    pub async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> {
        let active = self.active_dexs.lock().unwrap().clone();
        let pending = self.pending_dexs.lock().unwrap().clone();
        self.scan_open_orders(order_scan_list(&self.perp_dex_names, &active, &pending))
            .await
    }

    /// Every DEX, for the emergency cancel-all command.
    pub async fn get_open_orders_all_dexs(&self) -> Result<Vec<HlOpenOrder>> {
        self.scan_open_orders(build_dex_scan_list(true, &self.perp_dex_names, &[], &[]))
            .await
    }

    async fn scan_open_orders(&self, dex_list: Vec<Option<&str>>) -> Result<Vec<HlOpenOrder>> {
        if self
            .rate_limit_cooldown_until
            .lock()
            .unwrap()
            .is_some_and(|until| std::time::Instant::now() < until)
        {
            return Err(RateLimited {
                source: anyhow!("frontendOpenOrders shared rate-limit cooldown active"),
            }
            .into());
        }
        let master = self.config.master_address;
        let mut res = Vec::new();
        let mut errors = Vec::new();

        for (i, dex) in dex_list.into_iter().enumerate() {
            // 请求间留间隔 — 见 DEX_SCAN_GAP_MS 注释 (防 CloudFront 突发限流)
            if i > 0 {
                tokio::time::sleep(Duration::from_millis(DEX_SCAN_GAP_MS)).await;
            }
            let mut payload = serde_json::json!({
                "type": "frontendOpenOrders",
                "user": master,
            });
            if let Some(d) = dex {
                payload["dex"] = serde_json::json!(d);
            }
            let resp = match self.post_with_retry(&payload).await {
                Ok(r) => r,
                Err(e) => {
                    if is_rate_limited(&e) {
                        // A shared account/API limit applies to the remaining DEXs too.
                        // Never return the partial list as complete protection evidence.
                        *self.rate_limit_cooldown_until.lock().unwrap() =
                            Some(std::time::Instant::now() + Duration::from_secs(5));
                        return Err(e.context("frontendOpenOrders scan stopped on rate limit"));
                    }
                    errors.push(format!("dex={:?}: {}", dex, e));
                    continue;
                }
            };
            if !resp.status().is_success() {
                errors.push(format!("dex={:?}: HTTP {}", dex, resp.status()));
                continue;
            }
            let raw: serde_json::Value = match resp.json().await {
                Ok(v) => v,
                Err(e) => {
                    errors.push(format!("dex={:?}: parse {}", dex, e));
                    continue;
                }
            };
            let items = match raw.as_array() {
                Some(a) => a,
                None => {
                    errors.push(format!(
                        "dex={:?}: frontendOpenOrders expected an array",
                        dex
                    ));
                    continue;
                }
            };
            for o in items {
                let coin = o.get("coin").and_then(|c| c.as_str()).unwrap_or("");
                if coin.is_empty() {
                    continue;
                }
                let px_f = o
                    .get("limitPx")
                    .and_then(|v| v.as_str())
                    .and_then(|s| s.parse::<f64>().ok())
                    .unwrap_or(0.0);
                let sz_f = o
                    .get("sz")
                    .and_then(|v| v.as_str())
                    .and_then(|s| s.parse::<f64>().ok())
                    .unwrap_or(0.0);
                let (limit_px, quantity) = (Price::new(px_f), Quantity::new(sz_f));
                if let (Some(limit_px), Some(quantity)) = (limit_px, quantity) {
                    res.push(HlOpenOrder {
                        // 归一: "xyz:NBIS" → "NBIS"(与引擎内部符号一致)
                        symbol: Symbol::new(from_hl_api_coin(coin)),
                        oid: o.get("oid").and_then(|v| v.as_u64()).unwrap_or(0),
                        limit_px,
                        quantity,
                        side: o
                            .get("side")
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string(),
                        timestamp_ms: o.get("timestamp").and_then(|v| v.as_u64()).unwrap_or(0),
                        is_trigger: o
                            .get("isTrigger")
                            .and_then(|v| v.as_bool())
                            .unwrap_or(false),
                        trigger_condition: o
                            .get("triggerCondition")
                            .and_then(|v| v.as_str())
                            .map(|s| s.to_string()),
                        cloid: o
                            .get("cloid")
                            .and_then(|v| v.as_str())
                            .map(|s| s.to_string()),
                        reduce_only: o
                            .get("reduceOnly")
                            .and_then(|v| v.as_bool())
                            .unwrap_or(false),
                    });
                }
            }
        }

        if !errors.is_empty() {
            anyhow::bail!(
                "frontendOpenOrders 查询不完整，不能确认止损覆盖: {}",
                errors.join("; ")
            );
        }
        Ok(res)
    }

    pub async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
        let now_ms = Utc::now().timestamp_millis() as u64;
        let main_ts = self
            .last_ws_ts_ms
            .load(std::sync::atomic::Ordering::Relaxed);
        let xyz_ts = self
            .last_ws_xyz_ts_ms
            .load(std::sync::atomic::Ordering::Relaxed);
        if ws_channel_fresh(main_ts, now_ms) && ws_channel_fresh(xyz_ts, now_ms) {
            let guard = self.ws_mids.read().await;
            if !guard.is_empty() {
                return Ok(guard.clone());
            }
        }
        self.get_all_mids_rest().await
    }

    pub async fn get_all_mids_rest(&self) -> Result<HashMap<String, Price>> {
        let mut res = HashMap::new();

        // 1. main DEX
        let body_main = serde_json::json!({"type": "allMids"});
        if let Ok(resp) = self.post_with_retry(&body_main).await {
            if let Ok(mids) = resp.json::<HashMap<String, String>>().await {
                for (k, v) in mids {
                    if let Ok(price_f) = v.parse::<f64>() {
                        if let Some(price) = Price::new(price_f) {
                            insert_mid_with_aliases(&mut res, &k, price);
                        }
                    }
                }
            }
        }

        // 2. xyz DEX (HIP-2 股票与 TradFi 资产)
        let body_xyz = serde_json::json!({"type": "allMids", "dex": "xyz"});
        if let Ok(resp) = self.post_with_retry(&body_xyz).await {
            if let Ok(mids) = resp.json::<HashMap<String, String>>().await {
                for (k, v) in mids {
                    if let Ok(price_f) = v.parse::<f64>() {
                        if let Some(price) = Price::new(price_f) {
                            insert_mid_with_aliases(&mut res, &k, price);
                        }
                    }
                }
            }
        }

        Ok(res)
    }

    pub fn subscribe_mids_watch(
        &self,
    ) -> tokio::sync::watch::Receiver<Arc<HashMap<String, Price>>> {
        self.mids_watch_tx.subscribe()
    }

    /// C-03: 提交订单，cloid 强制由调用方传入且必须带上
    pub async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
        let symbol = intent.symbol.clone();
        let client_order_id = intent.client_order_id;
        let cloid = client_order_id.to_uuid();

        // P0 修复 (): xyz DEX K 线价可达 6+ 位有效数字 (如 SNDK 1719.45),
        // HL 要求限价/触发价 ≤5 位有效数字否则拒单 ("Order has invalid price")。
        // 统一在订单出口做 5-sig-figs 归一化 (round 到网格点本身恒为合法价)。
        let limit_px = round_px_5_sig_figs(intent.price.map(|p| p.as_f64()).unwrap_or_else(|| {
            match &intent.kind {
                OrderKind::Trigger { trigger_px, .. } => trigger_px.as_f64(),
                _ => 0.0,
            }
        }));

        let client_order = match intent.kind {
            OrderKind::Limit { tif } => {
                let tif_str = match tif {
                    OrderTif::Gtc => "Gtc",
                    OrderTif::Ioc => "Ioc",
                    OrderTif::Alo => "Alo",
                };
                ClientOrder::Limit(ClientLimit {
                    tif: tif_str.to_string(),
                })
            }
            OrderKind::Trigger {
                trigger_px,
                is_market,
                tpsl,
            } => ClientOrder::Trigger(ClientTrigger {
                is_market,
                trigger_px: round_px_5_sig_figs(trigger_px.as_f64()),
                tpsl,
            }),
        };

        let api_name = resolve_hl_api_coin(symbol.as_str());
        let mapped = self
            .exchange
            .read()
            .await
            .coin_to_asset
            .contains_key(&api_name);
        if !mapped {
            self.get_asset_metas().await.map_err(|_| {
                crate::models::OrderNotSent(format!("metadata unavailable for {}", symbol))
            })?;
            if !self
                .exchange
                .read()
                .await
                .coin_to_asset
                .contains_key(&api_name)
            {
                return Err(crate::models::OrderNotSent(format!(
                    "asset mapping missing for {}",
                    symbol
                ))
                .into());
            }
        }
        let req = ClientOrderRequest {
            asset: api_name,
            is_buy: intent.is_buy,
            reduce_only: intent.reduce_only,
            limit_px,
            sz: intent.quantity.as_f64(),
            cloid: Some(cloid),
            order_type: client_order,
        };

        let resp_status =
            self.exchange
                .read()
                .await
                .order(req, None)
                .await
                .map_err(|e| match e {
                    hyperliquid_rust_sdk::Error::AssetNotFound
                    | hyperliquid_rust_sdk::Error::NonceExhausted => anyhow::Error::from(
                        crate::models::OrderNotSent(format!("local SDK preflight: {e}")),
                    ),
                    other => anyhow!("Hyperliquid order call failed: {:?}", other),
                })?;

        match resp_status {
            ExchangeResponseStatus::Ok(resp) => {
                let mut outcome = OrderOutcome::Success;

                if let Some(data) = resp.data {
                    for status in data.statuses {
                        match status {
                            ExchangeDataStatus::Resting(r) => {
                                outcome = OrderOutcome::Resting { oid: r.oid };
                            }
                            ExchangeDataStatus::Filled(f) => {
                                outcome = OrderOutcome::Filled {
                                    oid: f.oid,
                                    avg_px: f.avg_px,
                                    total_sz: f.total_sz,
                                };
                            }
                            ExchangeDataStatus::WaitingForTrigger => {
                                outcome = OrderOutcome::WaitingForTrigger;
                            }
                            ExchangeDataStatus::WaitingForFill => {
                                outcome = OrderOutcome::WaitingForFill;
                            }
                            ExchangeDataStatus::Success => {
                                outcome = OrderOutcome::Success;
                            }
                            ExchangeDataStatus::Error(err) => {
                                return Err(crate::models::OrderRejected(format!(
                                    "Order error on {}: {}",
                                    symbol, err
                                ))
                                .into());
                            }
                        }
                    }
                }

                if matches!(outcome, OrderOutcome::Filled { .. }) {
                    // A pre-entry cached view must not erase a newly acknowledged fill.
                    *self.position_cache.lock().unwrap() = None;
                    *self.equity_cache.lock().unwrap() = None;
                    let api_coin = resolve_hl_api_coin(symbol.as_str());
                    if let Some((dex, _)) = api_coin.split_once(':') {
                        let mut active = self.active_dexs.lock().unwrap();
                        if !active.iter().any(|known| known == dex) {
                            active.push(dex.to_string());
                        }
                    }
                }
                Ok(OrderExecutionResult {
                    symbol,
                    client_order_id,
                    outcome,
                })
            }
            ExchangeResponseStatus::Err(err) => Err(crate::models::OrderRejected(format!(
                "Hyperliquid rejected order for {}: {}",
                symbol, err
            ))
            .into()),
        }
    }

    /// C-03: 按 cloid 精确撤单，返回三态 CancelOutcome
    pub async fn cancel_by_cloid(
        &self,
        symbol: &Symbol,
        cloid: ClientOrderId,
    ) -> Result<CancelOutcome> {
        let api_name = resolve_hl_api_coin(symbol.as_str());
        let req = ClientCancelRequestCloid {
            asset: api_name,
            cloid: cloid.to_uuid(),
        };
        let resp = self
            .exchange
            .read()
            .await
            .cancel_by_cloid(req, None)
            .await
            .map_err(|e| anyhow!("Hyperliquid cancel_by_cloid failed for {}: {:?}", symbol, e))?;

        match resp {
            ExchangeResponseStatus::Ok(r) => {
                if let Some(data) = r.data {
                    for s in data.statuses {
                        if let ExchangeDataStatus::Error(err) = s {
                            let lower = err.to_lowercase();
                            if lower.contains("not found")
                                || lower.contains("already")
                                || lower.contains("filled")
                            {
                                return Ok(CancelOutcome::AlreadyGone);
                            }
                            return Ok(CancelOutcome::Failed(err));
                        }
                    }
                }
                Ok(CancelOutcome::Cancelled)
            }
            ExchangeResponseStatus::Err(err) => {
                let lower = err.to_lowercase();
                if lower.contains("not found")
                    || lower.contains("already")
                    || lower.contains("filled")
                {
                    Ok(CancelOutcome::AlreadyGone)
                } else {
                    Ok(CancelOutcome::Failed(err))
                }
            }
        }
    }

    /// C-03: 按 oid 撤单，返回三态 CancelOutcome
    pub async fn cancel_by_oid(&self, symbol: &Symbol, oid: u64) -> Result<CancelOutcome> {
        let api_name = resolve_hl_api_coin(symbol.as_str());
        let req = ClientCancelRequest {
            asset: api_name,
            oid,
        };
        let resp = self
            .exchange
            .read()
            .await
            .cancel(req, None)
            .await
            .map_err(|e| anyhow!("Hyperliquid cancel failed for {}: {:?}", symbol, e))?;

        match resp {
            ExchangeResponseStatus::Ok(r) => {
                if let Some(data) = r.data {
                    for s in data.statuses {
                        if let ExchangeDataStatus::Error(err) = s {
                            let lower = err.to_lowercase();
                            if lower.contains("not found")
                                || lower.contains("already")
                                || lower.contains("filled")
                            {
                                return Ok(CancelOutcome::AlreadyGone);
                            }
                            return Ok(CancelOutcome::Failed(err));
                        }
                    }
                }
                Ok(CancelOutcome::Cancelled)
            }
            ExchangeResponseStatus::Err(err) => {
                let lower = err.to_lowercase();
                if lower.contains("not found")
                    || lower.contains("already")
                    || lower.contains("filled")
                {
                    Ok(CancelOutcome::AlreadyGone)
                } else {
                    Ok(CancelOutcome::Failed(err))
                }
            }
        }
    }

    /// 按 cloid 核查订单终态与成交事实
    pub async fn query_order_by_cloid(
        &self,
        symbol: &Symbol,
        cloid: ClientOrderId,
        expected: Option<OrderQueryExpectation>,
    ) -> Result<OrderStatusQuery> {
        let master = self.config.master_address;
        let cloid_hex = cloid.to_hex();
        let payload = serde_json::json!({
            "type": "orderStatus",
            "user": master,
            "oid": cloid_hex,
        });
        let resp = self.post_with_retry(&payload).await?;
        if !resp.status().is_success() {
            anyhow::bail!("orderStatus HTTP {}", resp.status());
        }
        let raw: serde_json::Value = resp.json().await?;

        let since_ms = expected.as_ref().and_then(|e| e.since_ms);
        let fills = match self.get_my_trades(since_ms).await {
            Ok(f) => f,
            Err(e) => {
                eprintln!(
                    "[HlClient] Failed to fetch userFills during query_order_by_cloid for {}: {}",
                    symbol, e
                );
                return Ok(OrderStatusQuery::Unknown {
                    reason: format!("failed to fetch userFills: {}", e),
                    fills: None,
                });
            }
        };

        parse_order_status_and_fills(&raw, &fills, symbol, &cloid_hex, expected.as_ref())
    }

    pub async fn update_leverage(
        &self,
        symbol: &Symbol,
        leverage: u32,
        is_cross: bool,
    ) -> Result<()> {
        let api_name = resolve_hl_api_coin(symbol.as_str());
        let resp = self
            .exchange
            .read()
            .await
            .update_leverage(leverage, &api_name, is_cross, None)
            .await;

        match resp {
            Ok(ExchangeResponseStatus::Ok(_)) => Ok(()),
            Ok(ExchangeResponseStatus::Err(err)) => {
                let lower = err.to_lowercase();
                if lower.contains("out of range") || lower.contains("unknown asset") {
                    Ok(())
                } else {
                    Err(anyhow!(
                        "Hyperliquid rejected update_leverage for {}: {}",
                        symbol,
                        err
                    ))
                }
            }
            Err(e) => {
                let err_str = format!("{:?}", e).to_lowercase();
                if err_str.contains("out of range") || err_str.contains("unknown asset") {
                    Ok(())
                } else {
                    Err(anyhow!("Update leverage failed for {}: {:?}", symbol, e))
                }
            }
        }
    }

    pub async fn get_candles(
        &self,
        symbol: &Symbol,
        interval: &str,
        start_time_ms: i64,
        end_time_ms: i64,
    ) -> Result<Vec<Bar>> {
        let interval_ms = candle_interval_ms(interval)?;
        anyhow::ensure!(
            start_time_ms >= 0 && end_time_ms >= start_time_ms,
            "invalid candle query window"
        );
        let api_coin = resolve_hl_api_coin(symbol.as_str());
        let body = CandleReqBody {
            req_type: "candleSnapshot",
            req: CandleReq {
                coin: &api_coin,
                interval,
                start_time: start_time_ms,
                end_time: end_time_ms,
            },
        };

        let resp = self.post_with_retry(&body).await?;

        if !resp.status().is_success() {
            return Err(anyhow!("candleSnapshot returned status: {}", resp.status()));
        }

        let raw_candles: Vec<HlCandleRaw> = resp
            .json()
            .await
            .map_err(|e| anyhow!("Failed to deserialize candles: {}", e))?;

        Ok(parse_closed_candles(
            symbol,
            interval_ms,
            start_time_ms,
            end_time_ms,
            raw_candles,
        ))
    }

    pub async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
        let mut metas = HashMap::new();
        // Install the same successful response into both sizing and SDK addressing.
        // Network I/O completes before taking the short metadata write lock.
        for dex in [None, Some("xyz")] {
            let mut payload = serde_json::json!({"type":"meta"});
            if let Some(name) = dex {
                payload["dex"] = name.into();
            }
            let response = async {
                let resp = self.post_with_retry(&payload).await?;
                anyhow::ensure!(
                    resp.status().is_success(),
                    "metadata response {}",
                    resp.status()
                );
                let parsed: HlMetaResponse = resp.json().await?;
                let mut names = std::collections::HashSet::new();
                anyhow::ensure!(
                    parsed
                        .universe
                        .iter()
                        .all(|item| !item.name.is_empty() && names.insert(&item.name)),
                    "duplicate or empty asset name in metadata"
                );
                let base = if let Some(name) = dex {
                    resolve_perp_dex_index(&self.http, self.config.info_url(), name)
                        .await?
                        .checked_mul(10_000)
                        .and_then(|n| n.checked_add(100_000))
                        .ok_or_else(|| anyhow!("DEX asset index overflow"))?
                } else {
                    0
                };
                Ok::<_, anyhow::Error>((parsed, base))
            }
            .await;
            let (parsed, base) = match response {
                Ok(v) => v,
                Err(_) => {
                    eprintln!("[HL Client] metadata unavailable for {:?}; affected symbols remain unready", dex);
                    continue;
                }
            };
            let mut exchange = self.exchange.write().await;
            for (index, item) in parsed.universe.into_iter().enumerate() {
                let asset_id = base
                    .checked_add(u32::try_from(index)?)
                    .ok_or_else(|| anyhow!("asset index overflow"))?;
                let meta = AssetMeta::new(
                    item.sz_decimals,
                    5u8.saturating_sub(item.sz_decimals).max(1),
                    10.0,
                );
                if dex.is_none() {
                    exchange.coin_to_asset.insert(item.name.clone(), asset_id);
                    metas.insert(item.name, meta);
                } else {
                    let clean = item.name.strip_prefix("xyz:").unwrap_or(&item.name);
                    if clean.is_empty() || clean.contains(':') {
                        continue;
                    }
                    exchange
                        .coin_to_asset
                        .insert(format!("xyz:{clean}"), asset_id);
                    for name in [format!("xyz:{clean}"), format!("XYZ-{clean}")] {
                        metas.insert(name, meta);
                    }
                    if resolve_hl_api_coin(clean) == format!("xyz:{clean}") {
                        metas.insert(clean.to_string(), meta);
                    }
                    if clean == "SMSN" {
                        metas.insert("SAMSUNG".into(), meta);
                    }
                    if clean == "SKHX" {
                        metas.insert("SKHYNIX".into(), meta);
                    }
                }
            }
        }
        Ok(metas)
    }

    /// T-64: HTTP 请求带 429 退避与重试机制 (指数退避)
    /// T-OBS-21 (2026-10-06): 429 与网络错误必须可区分。
    ///
    /// 原实现两者都走 `delays = [200, 600, 1500]` 指数退避后重试三次 —— 对网络
    /// 错误合理 (瞬时丢包重试能救回), 但对 429 是在错误的消息上加码: 限流期间
    /// 多打两次只会延长限流窗口, 且 11 个 DEX 各自三连退避让单次全扫描的最坏拖尾
    /// 达到 11 × 2.3s ≈ 25s (实测 equity 节拍被拖到 62 秒)。
    ///
    /// 现在 429 走**单次 250ms 短退避后即放弃**, 网络错误沿用原指数序列。
    /// 调用方 (`get_positions`) 据 `is_rate_limited` 短路本轮全 DEX 扫描。
    /// For a DEX that cannot change what the engine does: this runs inside the main loop, where
    /// retries (up to about 32s) would hold up exits for a venue we do not use.
    async fn post_once_briefly<T: Serialize + ?Sized>(
        &self,
        body: &T,
    ) -> Result<reqwest::Response> {
        let resp = self
            .http
            .post(self.config.info_url())
            .json(body)
            .timeout(Duration::from_secs(OPTIONAL_DEX_TIMEOUT_SECS))
            .send()
            .await
            .map_err(|e| anyhow!("HTTP send error: {}", e))?;
        if resp.status().as_u16() == 429 {
            return Err(RateLimited {
                source: anyhow!("optional DEX scan rate limited"),
            }
            .into());
        }
        Ok(resp)
    }

    async fn post_with_retry<T: Serialize + ?Sized>(&self, body: &T) -> Result<reqwest::Response> {
        let net_delays = [200u64, 600, 1500];
        let mut last_err = anyhow!("Unknown HTTP error");
        let mut rate_limited = false;
        for (i, _) in net_delays.iter().enumerate() {
            match self
                .http
                .post(self.config.info_url())
                .json(body)
                .send()
                .await
            {
                Ok(resp) => {
                    if resp.status().as_u16() == 429 {
                        let status = resp.status();
                        let text_sample = resp.text().await.unwrap_or_else(|_| "N/A".to_string());
                        last_err = anyhow!(
                            "Hyperliquid/CloudFront 429 Rate Limited (attempt {}/{}): status={}, body={}",
                            i + 1,
                            net_delays.len(),
                            status,
                            text_sample
                        );
                        rate_limited = true;
                        // 429: 单次短退避后即放弃 — 限流期间继续打只会延长窗口
                        println!(
                            "[HL Client] [T-OBS-21] 429 rate limited — short-circuit immediately without sleep"
                        );
                        break;
                    }
                    return Ok(resp);
                }
                Err(e) => {
                    last_err = anyhow!("HTTP send error: {}", e);
                    if i + 1 < net_delays.len() {
                        tokio::time::sleep(Duration::from_millis(net_delays[i])).await;
                    }
                }
            }
        }
        // 让调用方能区分"额度耗尽"与"网络抖动" — 前者应短路本轮扫描, 后者可降级继续
        if rate_limited {
            Err(RateLimited { source: last_err }.into())
        } else {
            Err(last_err)
        }
    }
}

/// No signing client, agent key or SDK mutable trading state is owned by this context.
#[derive(Clone)]
pub struct ReadonlyLedgerContext {
    info_url: String,
    scope: crate::models::LedgerScope,
    cooldown: Arc<std::sync::Mutex<Option<std::time::Instant>>>,
}
impl ReadonlyLedgerContext {
    pub fn new(
        info_url: &str,
        network: &str,
        account: &str,
        cooldown: Arc<std::sync::Mutex<Option<std::time::Instant>>>,
    ) -> Result<Self> {
        let url = reqwest::Url::parse(info_url)?;
        anyhow::ensure!(
            url.username().is_empty()
                && url.password().is_none()
                && url.query().is_none()
                && url.fragment().is_none()
                && url.path() == "/info",
            "invalid readonly ledger URL"
        );
        let scope = crate::models::LedgerScope {
            network: network.into(),
            origin: url.origin().ascii_serialization(),
            account: account.to_ascii_lowercase(),
            abstraction: serde_json::json!("unifiedAccount"),
        };
        scope.validate()?;
        Ok(Self {
            info_url: info_url.into(),
            scope,
            cooldown,
        })
    }
    /// Expected supported valuation scope; every response is checked separately and may be unsupported.
    pub fn scope(&self) -> crate::models::LedgerScope {
        self.scope.clone()
    }
    pub async fn collect(
        &self,
        http: &reqwest::Client,
        source: crate::models::LedgerSource,
        window: crate::models::LedgerWindow,
        cancel: Arc<std::sync::atomic::AtomicBool>,
    ) -> Result<crate::models::LedgerBatch> {
        self.collect_with_limit(http, source, window, cancel, 8 * 1024 * 1024)
            .await
    }

    /// Background shares process memory with the protection engine: at most 5 x 1MiB raw pages.
    pub async fn collect_background(
        &self,
        http: &reqwest::Client,
        source: crate::models::LedgerSource,
        window: crate::models::LedgerWindow,
        cancel: Arc<std::sync::atomic::AtomicBool>,
    ) -> Result<crate::models::LedgerBatch> {
        self.collect_with_limit(http, source, window, cancel, 1024 * 1024)
            .await
    }

    async fn collect_with_limit(
        &self,
        http: &reqwest::Client,
        source: crate::models::LedgerSource,
        window: crate::models::LedgerWindow,
        cancel: Arc<std::sync::atomic::AtomicBool>,
        response_limit_bytes: usize,
    ) -> Result<crate::models::LedgerBatch> {
        let mut control = LedgerReadControl {
            cooldown: self.cooldown.clone(),
            cancel,
            deadline: std::time::Instant::now() + Duration::from_secs(50),
            remaining: 6,
            response_limit_bytes,
        };
        read_account_evidence_controlled(
            http,
            &self.info_url,
            &self.scope.network,
            &self.scope.account,
            source,
            window,
            Some(&mut control),
        )
        .await
    }
}

struct LedgerReadControl {
    cooldown: Arc<std::sync::Mutex<Option<std::time::Instant>>>,
    cancel: Arc<std::sync::atomic::AtomicBool>,
    deadline: std::time::Instant,
    remaining: usize,
    response_limit_bytes: usize,
}
impl LedgerReadControl {
    fn before_request(&mut self) -> Result<()> {
        anyhow::ensure!(
            !self.cancel.load(std::sync::atomic::Ordering::Acquire),
            "ledger collection cancelled"
        );
        anyhow::ensure!(
            std::time::Instant::now() < self.deadline && self.remaining > 0,
            "ledger task budget exceeded"
        );
        let until = self
            .cooldown
            .lock()
            .map_err(|_| anyhow!("ledger shared cooldown poisoned"))?;
        anyhow::ensure!(
            until.is_none_or(|t| t <= std::time::Instant::now()),
            "ledger shared rate-limit cooldown active"
        );
        self.remaining -= 1;
        Ok(())
    }
}
async fn request_controlled_ledger_page(
    http: &reqwest::Client,
    url: &str,
    payload: &serde_json::Value,
    control: Option<&mut LedgerReadControl>,
) -> Result<(u16, String)> {
    let Some(control) = control else {
        return request_ledger_page(http, url, payload).await;
    };
    control.before_request()?;
    let result = tokio::select! {
        result=request_ledger_page_with_limit(http,url,payload,control.response_limit_bytes)=>result,
        _=tokio::time::sleep_until(tokio::time::Instant::from_std(control.deadline))=>Err(anyhow!("ledger task budget exceeded")),
        _=async { loop {
            if control.cancel.load(std::sync::atomic::Ordering::Acquire) { break; }
            tokio::time::sleep(Duration::from_millis(25)).await;
        }}=>Err(anyhow!("ledger collection cancelled")),
    };
    if matches!(&result, Ok((429, _))) {
        let mut until = control
            .cooldown
            .lock()
            .map_err(|_| anyhow!("ledger shared cooldown poisoned"))?;
        let deadline = std::time::Instant::now() + Duration::from_secs(60);
        *until = Some(until.map_or(deadline, |old| old.max(deadline)));
    }
    result
}

/// Read-only ledger transport: no wallet/signing material, bounded pages/body/time, no auto retry.
/// Shared by HlClient and offline HTTP-to-SQLite acceptance tests.
pub async fn read_account_evidence(
    http: &reqwest::Client,
    info_url: &str,
    network: &str,
    account: &str,
    source: crate::models::LedgerSource,
    window: crate::models::LedgerWindow,
) -> Result<crate::models::LedgerBatch> {
    read_account_evidence_controlled(http, info_url, network, account, source, window, None).await
}

async fn read_account_evidence_controlled(
    http: &reqwest::Client,
    info_url: &str,
    network: &str,
    account: &str,
    source: crate::models::LedgerSource,
    window: crate::models::LedgerWindow,
    mut control: Option<&mut LedgerReadControl>,
) -> Result<crate::models::LedgerBatch> {
    use crate::models::{LedgerBatch, LedgerFetchFailure, LedgerPage, LedgerScope};
    window.validate(Utc::now().timestamp_millis())?;
    let url = reqwest::Url::parse(info_url)?;
    anyhow::ensure!(
        url.username().is_empty()
            && url.password().is_none()
            && url.query().is_none()
            && url.fragment().is_none()
            && url.path() == "/info",
        "credential-bearing ledger URL rejected"
    );
    let mut scope = LedgerScope {
        network: network.into(),
        origin: url.origin().ascii_serialization(),
        account: account.to_lowercase(),
        abstraction: serde_json::Value::Null,
    };
    scope.validate()?;
    let (status, body) = request_controlled_ledger_page(
        http,
        info_url,
        &serde_json::json!({"type":"userAbstraction", "user":scope.account}),
        control.as_deref_mut(),
    )
    .await?;
    if status == 429 {
        return Err(RateLimited {
            source: anyhow!("ledger mode HTTP 429"),
        }
        .into());
    }
    anyhow::ensure!((200..300).contains(&status), "ledger mode HTTP {status}");
    scope.abstraction = serde_json::from_str(&body)?;
    let mut batch = LedgerBatch::from_pages(
        scope.clone(),
        source,
        window.clone(),
        Utc::now().timestamp_millis(),
        vec![],
        None,
    )?;
    if !scope.supported() {
        return Ok(batch);
    }
    let mut start_ms = window.start_ms;
    let mut pages = Vec::new();
    for _ in 0..LedgerBatch::MAX_PAGES {
        let mut payload = serde_json::json!({"type": source.endpoint_type(), "user": scope.account,
            "startTime": start_ms, "endTime": window.end_ms});
        if source == crate::models::LedgerSource::FillFees {
            payload["aggregateByTime"] = serde_json::json!(false);
        }
        let failure =
            match request_controlled_ledger_page(http, info_url, &payload, control.as_deref_mut())
                .await
            {
                Ok((status, body)) if (200..300).contains(&status) => {
                    pages.push(LedgerPage { start_ms, body });
                    None
                }
                Ok((status, _)) => Some(LedgerFetchFailure::Http(status)),
                Err(e) => Some(LedgerFetchFailure::Request(format!("{e:#}"))),
            };
        batch = LedgerBatch::from_pages(
            scope.clone(),
            source,
            window.clone(),
            Utc::now().timestamp_millis(),
            pages.clone(),
            failure,
        )?;
        match batch.next_page_start_ms {
            Some(next) => start_ms = next,
            None => break,
        }
    }
    Ok(batch)
}

async fn request_ledger_page(
    http: &reqwest::Client,
    url: &str,
    payload: &serde_json::Value,
) -> Result<(u16, String)> {
    request_ledger_page_with_limit(http, url, payload, 8 * 1024 * 1024).await
}

async fn request_ledger_page_with_limit(
    http: &reqwest::Client,
    url: &str,
    payload: &serde_json::Value,
    limit: usize,
) -> Result<(u16, String)> {
    tokio::time::timeout(Duration::from_secs(8), async {
        let mut response = http.post(url).json(payload).send().await?;
        let status = response.status().as_u16();
        let mut bytes = Vec::new();
        while let Some(chunk) = response.chunk().await? {
            anyhow::ensure!(
                bytes.len() + chunk.len() <= limit,
                "ledger response exceeds {limit} bytes"
            );
            bytes.extend_from_slice(&chunk);
        }
        Ok((status, String::from_utf8(bytes)?))
    })
    .await
    .map_err(|_| anyhow!("ledger request exceeded 8s"))?
}

/// T-OBS-21 (2026-10-06): HL 限流 (HTTP 429) 错误。
///
/// 与普通网络错误区分的原因: 429 的语义是"额度已满, 别再打了"。11 个 DEX 的
/// 全扫描若每个都三连指数退避 (`[200,600,1500]`), 最坏拖尾 11 × 2.3s ≈ 25s,
/// 实测 2026-10-06 12:15 把 equity 节拍拖到 62 秒。调用方 (`get_positions`)
/// 见此错误即短路本轮全 DEX 扫描, 沿用上一次的持仓快照。
#[derive(Debug)]
pub struct RateLimited {
    /// 原始的 anyhow 错误 (保留上下文与 HTTP 响应体样本)。
    pub source: anyhow::Error,
}

impl std::fmt::Display for RateLimited {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "rate limited: {}", self.source)
    }
}

impl std::error::Error for RateLimited {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        Some(self.source.as_ref())
    }
}

/// 判断一个 `anyhow::Error` 是否由 429 限流引起。
///
/// 用 `downcast_ref` 而非字符串匹配: 类型安全, 不受错误文案改动影响。
pub fn is_rate_limited(err: &anyhow::Error) -> bool {
    err.downcast_ref::<RateLimited>().is_some()
}

/// 从现货 USDC 响应解析统一账户权益, 并判定该数据是否足以支撑风控判定。
///
/// 返回 `(account_value, usdc_data_ok)`:
/// - `account_value` —— 现货口径的账户权益 (唯一权威口径, 已实证含全部 DEX 浮盈);
/// - `usdc_data_ok` —— 是否拿到了**有效的 USDC 数据**。false 表示响应里 USDC
///   条目存在但 `total` 是非法/非有限值, 此时调用方必须把权益判为不可信
///   (fail-closed), 否则静默 0.0 会被断路器当成"可信零余额"从而启动时代重置。
///
/// 四种边界的语义 (2026-09-30 reviewer 复核后明确):
/// | 响应形态 | account_value | usdc_data_ok |
/// |---|---|---|
/// | USDC 正数          | `total`         | `true` |
/// | USDC = 0 (合法零)  | `0.0`           | 主 DEX 无钱才 `true` |
/// | 空列表 / 无 USDC    | `0.0` (零余额)  | 主 DEX 无钱才 `true` |
/// | USDC total 非法    | `0.0` (占位)    | **`false`** |
///
/// 「空列表 / 无 USDC 条目」判为合法零余额的依据: USD 计价账户只有 USDC 一个
/// 稳定币, 响应里没有它就是没钱; 真实清仓正是这个形态, 必须让它能进入 breaker
/// 的归零确认窗口, 否则旧 peak 与熔断闩锁会永久残留。
pub fn resolve_spot_equity(
    resp: &hyperliquid_rust_sdk::UserTokenBalanceResponse,
    main_dex_val: f64,
) -> (f64, bool) {
    let usdc = resp.balances.iter().find(|b| b.coin == "USDC");
    let Some(usdc) = usdc else {
        // 空列表或无 USDC 条目 = 合法零余额, 除非主 DEX 还有钱
        if main_dex_val > 0.0 {
            eprintln!(
                "[HL Client] WARN: 现货响应无 USDC 余额但主 DEX account_value={:.4} — \
                 证据矛盾, 权益不可信 (fail-closed)",
                main_dex_val
            );
            return (0.0, false);
        }
        return (0.0, true);
    };
    match usdc.total.parse::<f64>() {
        Ok(v) if v.is_finite() => {
            if v > 0.0 {
                (v, true)
            } else {
                // 合法零余额: 现货口径确认为 0。主 DEX 报正值说明证据矛盾, 不能据此清风控基准。
                if main_dex_val > 0.0 {
                    eprintln!(
                        "[HL Client] WARN: USDC total=0 但主 DEX account_value={:.4} — \
                         证据矛盾, 权益不可信 (fail-closed)",
                        main_dex_val
                    );
                    return (0.0, false);
                }
                (0.0, true)
            }
        }
        _ => {
            eprintln!(
                "[HL Client] WARN: USDC total 字段非法: {:?} — 权益不可信 (fail-closed)",
                usdc.total
            );
            (0.0, false)
        }
    }
}

/// 解析 Hyperliquid orderStatus 响应并结合真实成交回报映射为结构化 OrderStatusQuery (判断与操作分离)
/// 契约 (R2 & R3):
/// 1. 严格校验标的 coin 必须存在且匹配，校验 cloid (若存在) 必须匹配，校验 side 必须匹配；
/// 2. 严格校验限价、origSz、sz 必须是有限正数，且 orig_sz >= sz (否则报错 Unknown)；
/// 3. Filled 或部分成交必须按真实 fills 聚合成交数量与加权均价，严禁使用委托限价冒充；
/// 4. 若订单状态为 Filled 或部分成交，但无对应真实成交记录，必须返回 Unknown("missing fills for filled/partial order")；
// D2: 统一的成交身份核验、去重、方向核验与聚合函数
// 保证所有订单状态（包含 unknownOid、Open、Filled、Cancelled）100% 走同一定律，绝不产生宽松或重复累加。
fn aggregate_matched_fills(
    fills: &[HlFill],
    expected_symbol: &Symbol,
    expected_cloid_hex: &str,
    expected_oid: Option<u64>,
    order_side_is_buy: Option<bool>,
    expected: Option<&OrderQueryExpectation>,
) -> Result<Option<OrderFillSummary>, String> {
    if fills.is_empty() {
        return Ok(None);
    }

    let mut matched_fills: Vec<&HlFill> = Vec::new();
    let mut cloid_matched_oid: Option<u64> = None;

    for f in fills {
        if f.symbol != *expected_symbol {
            continue;
        }

        // 严格解析成交方向
        let raw_fill_side = f.side.trim().to_uppercase();
        let fill_is_buy = if raw_fill_side.starts_with('B') {
            true
        } else if raw_fill_side.starts_with('A') || raw_fill_side.starts_with('S') {
            false
        } else {
            return Err(format!("unrecognized fill side: {}", f.side));
        };

        let oid_matches = expected_oid == Some(f.oid);
        let cloid_matches =
            !expected_cloid_hex.is_empty() && f.cloid.as_deref() == Some(expected_cloid_hex);

        // 如果与当前意图既不匹配 oid 也不匹配 cloid，则跳过
        if !oid_matches && !cloid_matches {
            continue;
        }

        // 校验成交方向与意图方向一致性
        if let Some(exp) = expected {
            if let Some(exp_dir) = exp.direction {
                let intent_is_buy = exp_dir == 1;
                if fill_is_buy != intent_is_buy {
                    return Err(format!(
                        "conflicting fill direction: intent expected dir {}, fill side is {}",
                        exp_dir, f.side
                    ));
                }
            }
        }

        // 校验成交方向与订单方向一致性
        if let Some(ord_buy) = order_side_is_buy {
            if fill_is_buy != ord_buy {
                return Err(format!(
                    "conflicting direction between order and fill: order buy={}, fill buy={}",
                    ord_buy, fill_is_buy
                ));
            }
        }

        // 身份匹配核对
        if let Some(target_oid) = expected_oid {
            if oid_matches {
                if let Some(fc) = &f.cloid {
                    if !fc.is_empty() && !expected_cloid_hex.is_empty() && fc != expected_cloid_hex
                    {
                        return Err(format!(
                            "conflicting identity: fill oid {} has cloid {}, expected {}",
                            f.oid, fc, expected_cloid_hex
                        ));
                    }
                }
                matched_fills.push(f);
            } else if cloid_matches {
                // cloid 相同但 oid 不同
                return Err(format!(
                    "conflicting identity: fill cloid {} has oid {}, expected {}",
                    expected_cloid_hex, f.oid, target_oid
                ));
            }
        } else {
            // unknownOid 场景：仅按 cloid 匹配
            if cloid_matches {
                if let Some(prev_oid) = cloid_matched_oid {
                    if prev_oid != f.oid {
                        return Err(format!(
                            "conflicting multiple oids ({} vs {}) for cloid {}",
                            prev_oid, f.oid, expected_cloid_hex
                        ));
                    }
                } else {
                    cloid_matched_oid = Some(f.oid);
                }
                matched_fills.push(f);
            }
        }
    }

    if matched_fills.is_empty() {
        return Ok(None);
    }

    // 严格去重: 若 tid > 0 则按 tid 去重；若 tid == 0 则按 (oid, time_ms, px, sz, fee) 联合去重
    let mut unique_fills: Vec<&HlFill> = Vec::new();
    for f in matched_fills {
        let is_dup = unique_fills.iter().any(|u| {
            if f.tid > 0 && u.tid > 0 {
                f.tid == u.tid
            } else {
                f.oid == u.oid
                    && f.time_ms == u.time_ms
                    && f.px.to_bits() == u.px.to_bits()
                    && f.sz.to_bits() == u.sz.to_bits()
                    && f.fee.to_bits() == u.fee.to_bits()
            }
        });
        if !is_dup {
            unique_fills.push(f);
        }
    }

    let mut total_sz = 0.0;
    let mut cost = 0.0;
    let mut min_time = None;
    let mut max_time = None;

    for f in &unique_fills {
        if !f.sz.is_finite() || f.sz <= 0.0 || !f.px.is_finite() || f.px <= 0.0 {
            return Err("invalid non-finite fill sz/px".to_string());
        }
        total_sz += f.sz;
        cost += f.px * f.sz;
        min_time = Some(min_time.map_or(f.time_ms, |m: i64| m.min(f.time_ms)));
        max_time = Some(max_time.map_or(f.time_ms, |m: i64| m.max(f.time_ms)));
    }

    if total_sz <= 0.0 || !total_sz.is_finite() || !cost.is_finite() {
        return Err("aggregated fill size/cost invalid".to_string());
    }

    // 校验累计量是否超出意图目标
    if let Some(exp) = expected {
        if let Some(exp_qty) = exp.target_qty {
            if total_sz > exp_qty + 1e-5 {
                return Err(format!(
                    "aggregated fill total_sz {} exceeds target_qty {}",
                    total_sz, exp_qty
                ));
            }
        }
    }

    let avg_px = cost / total_sz;
    Ok(Some(OrderFillSummary {
        total_sz,
        avg_px,
        first_fill_time_ms: min_time,
        last_fill_time_ms: max_time,
        fill_count: unique_fills.len(),
    }))
}

// Explicit exchange terminal statuses; never treat an arbitrary *Canceled label as known.
fn is_terminal_cancellation(status: &str) -> bool {
    matches!(
        status,
        "canceled"
            | "marginCanceled"
            | "vaultWithdrawalCanceled"
            | "openInterestCapCanceled"
            | "selfTradeCanceled"
            | "reduceOnlyCanceled"
            | "siblingFilledCanceled"
            | "delistedCanceled"
            | "liquidatedCanceled"
            | "scheduledCancel"
    )
}

/// Documented placement rejections: the order never rested, so it executed nothing.
fn is_terminal_rejection(status: &str) -> bool {
    matches!(
        status,
        "rejected"
            | "tickRejected"
            | "minTradeNtlRejected"
            | "perpMarginRejected"
            | "reduceOnlyRejected"
            | "badAloPxRejected"
            | "iocCancelRejected"
            | "badTriggerPxRejected"
            | "marketOrderNoLiquidityRejected"
            | "positionIncreaseAtOpenInterestCapRejected"
            | "positionFlipAtOpenInterestCapRejected"
            | "tooAggressiveAtOpenInterestCapRejected"
            | "openInterestIncreaseRejected"
            | "insufficientSpotBalanceRejected"
            | "oracleRejected"
            | "perpMaxPositionRejected"
    )
}

/// 订单状态与真实成交合并解析器 (满足全部 R1–R6, B1–B4, D1–D2 契约)
pub fn parse_order_status_and_fills(
    raw: &serde_json::Value,
    fills: &[HlFill],
    expected_symbol: &Symbol,
    expected_cloid_hex: &str,
    expected: Option<&OrderQueryExpectation>,
) -> Result<OrderStatusQuery> {
    let status_str = raw.get("status").and_then(|v| v.as_str()).unwrap_or("");
    if status_str == "unknownOid" {
        // D2: 复用统一的严格成交身份核验、去重与聚合逻辑，绝不单独手写宽松代码
        match aggregate_matched_fills(
            fills,
            expected_symbol,
            expected_cloid_hex,
            None,
            None,
            expected,
        ) {
            Ok(Some(summary)) => {
                return Ok(OrderStatusQuery::Unknown {
                    reason: format!(
                        "orderStatus unknownOid but reliable fills exist for cloid {}",
                        expected_cloid_hex
                    ),
                    fills: Some(summary),
                });
            }
            Ok(None) => return Ok(OrderStatusQuery::NotFound),
            Err(reason) => {
                return Ok(OrderStatusQuery::Unknown {
                    reason,
                    fills: None,
                })
            }
        }
    }
    if status_str != "order" {
        return Ok(OrderStatusQuery::Unknown {
            reason: format!("unexpected response root status: {}", raw),
            fills: None,
        });
    }

    let order_wrapper = match raw.get("order") {
        Some(w) => w,
        None => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "missing order field".to_string(),
                fills: None,
            })
        }
    };

    let inner_status = order_wrapper
        .get("status")
        .and_then(|v| v.as_str())
        .unwrap_or("");

    let order_obj = match order_wrapper.get("order") {
        Some(o) => o,
        None => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "missing inner order object".to_string(),
                fills: None,
            })
        }
    };

    // 1. 标的核对 (缺失 coin 或符号不符严格拒绝)
    let coin = match order_obj.get("coin").and_then(|c| c.as_str()) {
        Some(c) if !c.is_empty() => c,
        _ => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "missing or empty coin".to_string(),
                fills: None,
            })
        }
    };
    let parsed_sym = from_hl_api_coin(coin);
    if parsed_sym != expected_symbol.as_str() {
        return Ok(OrderStatusQuery::Unknown {
            reason: format!(
                "symbol mismatch: expected {}, got {}",
                expected_symbol.as_str(),
                parsed_sym
            ),
            fills: None,
        });
    }

    // 2. cloid 核对 (若响应包含 cloid 则必须严格与意图 cloid_hex 一致)
    if !expected_cloid_hex.is_empty() {
        if let Some(resp_cloid) = order_obj.get("cloid").and_then(|v| v.as_str()) {
            if !resp_cloid.is_empty() && resp_cloid != expected_cloid_hex {
                return Ok(OrderStatusQuery::Unknown {
                    reason: format!(
                        "cloid mismatch: expected {}, got {}",
                        expected_cloid_hex, resp_cloid
                    ),
                    fills: None,
                });
            }
        }
    }

    // An entry must not reduce; an owned close must explicitly reduce.
    // Filled stops legitimately report isTrigger=false and triggerPx=0 after triggering.
    let purpose = expected.map(|e| e.purpose).unwrap_or_default();
    let reduce_only = match order_obj.get("reduceOnly") {
        Some(serde_json::Value::Bool(value)) => Some(*value),
        None => None,
        Some(_) => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "invalid reduceOnly flag".into(),
                fills: None,
            });
        }
    };
    if matches!(inner_status, "reduceOnlyCanceled" | "reduceOnlyRejected")
        && purpose != OrderQueryPurpose::ReduceOnly
    {
        return Ok(OrderStatusQuery::Unknown {
            reason: "reduce-only cancellation cannot describe an entry".into(),
            fills: None,
        });
    }
    let valid_purpose = match purpose {
        OrderQueryPurpose::Entry => reduce_only != Some(true),
        OrderQueryPurpose::ReduceOnly => reduce_only == Some(true),
    };
    if !valid_purpose {
        return Ok(OrderStatusQuery::Unknown {
            reason: match purpose {
                OrderQueryPurpose::Entry => "entry order cannot be reduceOnly",
                OrderQueryPurpose::ReduceOnly => "owned close order must be reduceOnly",
            }
            .into(),
            fills: None,
        });
    }

    let oid = match order_obj.get("oid").and_then(|v| v.as_u64()) {
        Some(id) if id > 0 => id,
        _ => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "invalid or missing oid".to_string(),
                fills: None,
            })
        }
    };

    let raw_order_side = match order_obj.get("side").and_then(|v| v.as_str()) {
        Some(s) if !s.trim().is_empty() => s.trim().to_uppercase(),
        _ => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "missing order side".to_string(),
                fills: None,
            })
        }
    };
    let order_is_buy = if raw_order_side.starts_with('B') {
        true
    } else if raw_order_side.starts_with('A') || raw_order_side.starts_with('S') {
        false
    } else {
        return Ok(OrderStatusQuery::Unknown {
            reason: format!("unrecognized order side: {}", raw_order_side),
            fills: None,
        });
    };

    if let Some(exp) = expected {
        if let Some(exp_dir) = exp.direction {
            let intent_is_buy = exp_dir == 1;
            if order_is_buy != intent_is_buy {
                return Ok(OrderStatusQuery::Unknown {
                    reason: format!(
                        "conflicting order side: intent expected dir {}, exchange order side is {}",
                        exp_dir, raw_order_side
                    ),
                    fills: None,
                });
            }
        }
    }

    // 4. 解析数值并校验非负且有限
    let parse_finite_num = |k: &str| -> Result<f64, String> {
        let val_opt = order_obj
            .get(k)
            .and_then(|v| v.as_str())
            .and_then(|s| s.parse::<f64>().ok())
            .or_else(|| order_obj.get(k).and_then(|v| v.as_f64()));
        match val_opt {
            Some(v) if v.is_finite() && v >= 0.0 => Ok(v),
            Some(v) => Err(format!(
                "field {} is invalid non-finite or negative: {}",
                k, v
            )),
            None => Err(format!("missing or unparseable field {}", k)),
        }
    };

    let limit_px = match parse_finite_num("limitPx") {
        Ok(v) if v > 0.0 => v,
        Ok(_) => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "limitPx must be > 0".to_string(),
                fills: None,
            })
        }
        Err(e) => {
            return Ok(OrderStatusQuery::Unknown {
                reason: e,
                fills: None,
            })
        }
    };

    let orig_sz = match parse_finite_num("origSz") {
        Ok(v) if v > 0.0 => v,
        Ok(_) => {
            return Ok(OrderStatusQuery::Unknown {
                reason: "origSz must be > 0".to_string(),
                fills: None,
            })
        }
        Err(e) => {
            return Ok(OrderStatusQuery::Unknown {
                reason: e,
                fills: None,
            })
        }
    };

    if let Some(exp) = expected {
        if let Some(exp_qty) = exp.target_qty {
            if (orig_sz - exp_qty).abs() > 1e-5 {
                return Ok(OrderStatusQuery::Unknown {
                    reason: format!(
                        "order size mismatch: intent expected target_qty {}, exchange origSz is {}",
                        exp_qty, orig_sz
                    ),
                    fills: None,
                });
            }
        }
    }

    let sz = match parse_finite_num("sz") {
        Ok(v) => v,
        Err(e) => {
            return Ok(OrderStatusQuery::Unknown {
                reason: e,
                fills: None,
            })
        }
    };

    if sz > orig_sz {
        return Ok(OrderStatusQuery::Unknown {
            reason: format!(
                "numerical discrepancy: remaining sz {} > origSz {}",
                sz, orig_sz
            ),
            fills: None,
        });
    }

    // 5. 聚合与此订单匹配的真实成交事实 (D2: 复用统一严格聚合逻辑)
    let fill_summary_opt = match aggregate_matched_fills(
        fills,
        expected_symbol,
        expected_cloid_hex,
        Some(oid),
        Some(order_is_buy),
        expected,
    ) {
        Ok(opt) => opt,
        Err(reason) => {
            return Ok(OrderStatusQuery::Unknown {
                reason,
                fills: None,
            })
        }
    };

    let expected_fill_sz = orig_sz - sz;
    if expected_fill_sz < -1e-6 {
        return Ok(OrderStatusQuery::Unknown {
            reason: format!("numerical discrepancy: sz {} > origSz {}", sz, orig_sz),
            fills: None,
        });
    }

    match inner_status {
        "filled" => {
            // 成交必须具有完整成交事实！累计成交量必须与 orig_sz 严格吻合
            match fill_summary_opt {
                Some(summary) => {
                    if (summary.total_sz - orig_sz).abs() > 1e-5 {
                        return Ok(OrderStatusQuery::Unknown {
                            reason: format!(
                                "incomplete fill set: order reported filled for origSz {}, but aggregated fills total only {}",
                                orig_sz, summary.total_sz
                            ),
                            fills: Some(summary),
                        });
                    }
                    Ok(OrderStatusQuery::Filled {
                        oid,
                        fills: summary,
                    })
                }
                None => Ok(OrderStatusQuery::Unknown {
                    reason: "order reported filled but no matching userFills records found"
                        .to_string(),
                    fills: None,
                }),
            }
        }
        status if is_terminal_cancellation(status) || is_terminal_rejection(status) => {
            if purpose == OrderQueryPurpose::ReduceOnly {
                // Cancellation proves no further execution, not a filled quantity.
                // Keep received size and independently verified userFills separate;
                // the engine must still prove the real position lifecycle before booking.
                return Ok(OrderStatusQuery::Cancelled {
                    oid,
                    orig_sz,
                    remaining_sz: sz,
                    fills: fill_summary_opt,
                });
            }
            // D1: 所有状态统一校验订单数量与真实成交是否矛盾！
            if let Some(summary) = fill_summary_opt {
                if (summary.total_sz - expected_fill_sz).abs() > 1e-5 {
                    return Ok(OrderStatusQuery::Unknown {
                        reason: format!(
                            "fill quantity discrepancy for cancelled order: expected fill sz {}, but aggregated fills total {}",
                            expected_fill_sz, summary.total_sz
                        ),
                        fills: Some(summary),
                    });
                }
                if expected_fill_sz > 1e-9 {
                    Ok(OrderStatusQuery::Cancelled {
                        oid,
                        orig_sz,
                        remaining_sz: sz,
                        fills: Some(summary),
                    })
                } else {
                    Ok(OrderStatusQuery::Cancelled {
                        oid,
                        orig_sz,
                        remaining_sz: sz,
                        fills: None,
                    })
                }
            } else if expected_fill_sz > 1e-9 {
                Ok(OrderStatusQuery::Unknown {
                    reason: "order partially filled and cancelled but no matching userFills found"
                        .to_string(),
                    fills: None,
                })
            } else {
                // 确认 0 成交取消
                Ok(OrderStatusQuery::Cancelled {
                    oid,
                    orig_sz,
                    remaining_sz: sz,
                    fills: None,
                })
            }
        }
        "open" => {
            // D1: 所有状态统一校验订单数量与真实成交是否矛盾！
            if let Some(summary) = fill_summary_opt {
                if (summary.total_sz - expected_fill_sz).abs() > 1e-5 {
                    return Ok(OrderStatusQuery::Unknown {
                        reason: format!(
                            "fill quantity discrepancy for open order: expected cum_sz {}, but aggregated fills total {}",
                            expected_fill_sz, summary.total_sz
                        ),
                        fills: Some(summary),
                    });
                }
                if expected_fill_sz > 1e-9 {
                    Ok(OrderStatusQuery::Open {
                        oid,
                        limit_px,
                        orig_sz,
                        remaining_sz: sz,
                        fills: Some(summary),
                    })
                } else {
                    Ok(OrderStatusQuery::Open {
                        oid,
                        limit_px,
                        orig_sz,
                        remaining_sz: sz,
                        fills: None,
                    })
                }
            } else if expected_fill_sz > 1e-9 {
                Ok(OrderStatusQuery::Unknown {
                    reason: "order open with partial fill but no matching userFills found"
                        .to_string(),
                    fills: None,
                })
            } else {
                Ok(OrderStatusQuery::Open {
                    oid,
                    limit_px,
                    orig_sz,
                    remaining_sz: sz,
                    fills: None,
                })
            }
        }
        other => Ok(OrderStatusQuery::Unknown {
            reason: format!("unrecognized order status: {}", other),
            fills: None,
        }),
    }
}

pub fn parse_order_status_response(
    raw: &serde_json::Value,
    expected_symbol: &Symbol,
) -> Result<OrderStatusQuery> {
    parse_order_status_and_fills(raw, &[], expected_symbol, "", None)
}

/// These are the intervals supported by this adapter, not a fallback for unknown units.
fn candle_interval_ms(interval: &str) -> Result<i64> {
    match interval {
        "1m" => Ok(60_000),
        "5m" => Ok(300_000),
        "15m" => Ok(900_000),
        "1h" => Ok(3_600_000),
        "4h" => Ok(14_400_000),
        "1d" => Ok(86_400_000),
        _ => anyhow::bail!("unsupported candle interval: {}", interval),
    }
}

/// Normalize only valid rows, then keep the final valid occurrence for a timestamp.
/// Query start is inclusive; query end is the latest allowed close instant.
fn parse_closed_candles(
    symbol: &Symbol,
    interval_ms: i64,
    start_ms: i64,
    end_ms: i64,
    raw: Vec<HlCandleRaw>,
) -> Vec<Bar> {
    let mut bars = Vec::with_capacity(raw.len());
    for c in raw {
        if c.t < start_ms || c.t.checked_add(interval_ms).is_none_or(|end| end > end_ms) {
            continue;
        }
        let Some(timestamp) = Utc.timestamp_millis_opt(c.t).single() else {
            continue;
        };
        let (Ok(open), Ok(high), Ok(low), Ok(close), Ok(volume)) = (
            c.o.parse::<f64>(),
            c.h.parse::<f64>(),
            c.l.parse::<f64>(),
            c.c.parse::<f64>(),
            c.v.parse::<f64>(),
        ) else {
            continue;
        };
        if ![open, high, low, close, volume]
            .iter()
            .all(|v| v.is_finite())
            || open <= 0.
            || high <= 0.
            || low <= 0.
            || close <= 0.
            || volume < 0.
            || low > open.min(close)
            || high < open.max(close)
            || high < low
        {
            continue;
        }
        bars.push(Bar {
            symbol: symbol.as_str().to_string(),
            timestamp,
            open,
            high,
            low,
            close,
            volume,
        });
    }
    bars.sort_by_key(|bar| bar.timestamp);
    let mut clean: Vec<Bar> = Vec::with_capacity(bars.len());
    for bar in bars {
        if let Some(last) = clean.last_mut() {
            if last.timestamp == bar.timestamp {
                *last = bar;
                continue;
            }
        }
        clean.push(bar);
    }
    clean
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn data_clock_http_candles_are_bounded_sorted_and_last_valid_duplicate_wins() {
        let start = 1_800_000_000_000_i64;
        let raw = serde_json::json!([
            {"t":start+3_600_000,"o":"100","h":"110","l":"90","c":"102","v":"1"},
            {"t":start-3_600_000,"o":"100","h":"110","l":"90","c":"101","v":"1"},
            {"t":start,"o":"100","h":"110","l":"90","c":"103","v":"1"},
            {"t":start+3_600_000,"o":"100","h":"110","l":"90","c":"104","v":"1"},
            {"t":start+3_600_000,"o":"100","h":"110","l":"90","c":"105","v":"bad"},
            {"t":start+7_200_000,"o":"100","h":"110","l":"90","c":"106","v":"1"}
        ]);
        let (url, server) = run_mock_info_server(move |body| {
            assert_eq!(body["type"], "candleSnapshot");
            assert_eq!(body["req"]["coin"], "xyz:AMD");
            (200, raw.clone())
        })
        .await;
        let client = create_mock_client(&url).await;
        let bars = client
            .get_candles(&Symbol::new("AMD"), "1h", start, start + 7_200_000)
            .await
            .unwrap();
        assert_eq!(
            bars.len(),
            2,
            "reject out-of-range, forming and malformed rows"
        );
        assert_eq!(bars[0].timestamp.timestamp_millis(), start);
        assert_eq!(bars[0].close, 103.);
        assert_eq!(bars[1].timestamp.timestamp_millis(), start + 3_600_000);
        assert_eq!(bars[1].close, 104.);
        server.abort();
    }
    #[tokio::test]
    async fn data_clock_invalid_query_is_rejected_before_http_and_http_errors_stay_errors() {
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let seen = calls.clone();
        let (url, server) = run_mock_info_server(move |_| {
            seen.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            (400, serde_json::json!({"error":"bad request"}))
        })
        .await;
        let client = create_mock_client(&url).await;
        for (interval, start, end) in [("unknown", 0, 3600000), ("1h", 10, 1), ("1h", -1, 100)] {
            assert!(client
                .get_candles(&Symbol::new("AMD"), interval, start, end)
                .await
                .is_err());
        }
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 0);
        assert!(client
            .get_candles(&Symbol::new("AMD"), "1h", 0, 3600000)
            .await
            .is_err());
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 1);
        server.abort();
    }

    #[tokio::test]
    async fn data_clock_http_extreme_timestamp_never_panics_or_becomes_now() {
        let (url, server) = run_mock_info_server(move |_| {
            (
                200,
                serde_json::json!([
                    {"t":i64::MAX,"o":"100","h":"110","l":"90","c":"101","v":"1"}
                ]),
            )
        })
        .await;
        let client = create_mock_client(&url).await;
        let out = tokio::spawn(async move {
            client
                .get_candles(&Symbol::new("AMD"), "1h", 0, i64::MAX)
                .await
        })
        .await;
        server.abort();
        assert!(
            out.is_ok(),
            "untrusted timestamp overflow must not panic the HTTP task"
        );
        assert!(out.unwrap().unwrap().is_empty());
    }

    /// T-OBS-21 (2026-10-06 复核补充): 短路阈值的不变量 — 对应验收 ①。
    ///
    /// `get_positions` 的 11-DEX 循环与 reqwest 直接耦合, 无法打桩 HTTP,
    /// 故把短路判定抽成 `on_dex_429` (纯函数) 后在此钉住。
    #[test]
    fn test_tobs21_short_circuit_threshold_invariants() {
        // 第 1 次 429: 计数 0 -> 1, 未达阈值 (2) → 不短路, 继续探剩余 DEX
        let (brk, n) = on_dex_429(0, 0, 11);
        assert!(!brk, "首次 429 不得短路 — 偶发单点抖动不该作废整轮扫描");
        assert_eq!(n, 1);

        // 第 2 次 429: 计数 1 -> 2, 达阈值 → 短路
        let (brk, n) = on_dex_429(1, 1, 11);
        assert!(brk, "连续 2 次 429 必须短路 (MAX_429_PER_FULL_SCAN=2)");
        assert_eq!(n, 2);

        // should_short_circuit_429 的完整真值表 (阈值两侧)
        assert!(!should_short_circuit_429(0));
        assert!(!should_short_circuit_429(1));
        assert!(should_short_circuit_429(2));
        assert!(
            should_short_circuit_429(3),
            "计数只增不减, 达阈值后必须持续为真"
        );
    }

    /// T-OBS-21: 短路的**效果** — 剩余 DEX 不再被打。
    /// 阈值 2 + 主 DEX 起手 = 最多 3 次 HTTP; 原实现是 11 次各三连退避。
    #[test]
    fn test_tobs21_short_circuit_avoids_remaining_dexes() {
        let dex_list_len = 11usize; // 主 DEX + 10 HIP-3
        let mut limited_count = 0usize;
        let mut requests = 0usize;
        for i in 0..dex_list_len {
            requests += 1; // 每个 DEX 一次 post_with_retry 调用
            let (brk, new_count) = on_dex_429(limited_count, i, dex_list_len);
            limited_count = new_count;
            if brk {
                break;
            }
        }
        assert_eq!(limited_count, 2, "短路时应累计 2 次 429");
        assert!(
            requests <= 3,
            "短路后请求数应 <=3 (主 DEX + 2 个 HIP-3), 实得 {} — 未短路",
            requests
        );
        // 原实现的请求/退避量: 11 DEX × 3 次尝试 = 33 次 HTTP + 25.3s 退避
        assert!(
            requests < 33 / 2,
            "请求数应远低于原实现的 33 次, 实得 {}",
            requests
        );
    }

    /// T-OBS-21: 短路后 degraded 必须被标 — 对应验收 ②。
    ///
    /// 这是本工单最关键的契约: `get_positions` 内的 `any_failed = true` 在
    /// break 与 continue 两条路径**都**执行, 且函数末尾无条件写入
    /// `*self.positions_degraded = any_failed`。这里用 `sync_active_dexs`
    /// (T-FIX-18) 的既有契约一起断言: 429 的 DEX 既不在 hit 也不在
    /// empty_success → 必须**保留**在 act 中, 绝不误判清空。
    #[test]
    fn test_tobs21_degraded_keeps_failing_dex_in_active() {
        let mut act = vec!["xyz".to_string()];
        // 429 场景: 既没拿到持仓 (hit 空), 也没拿到"明确 0 仓"的成功响应
        // (empty_success 空) — 因为请求根本没成功。
        sync_active_dexs(&mut act, &[], &[]);
        assert_eq!(
            act,
            vec!["xyz".to_string()],
            "429/查询失败的 DEX 必须保留在 active_dexs — 否则后续轮次不再探它, \
             且 positions_degraded 可能被误判为 false"
        );

        // 对照: 明确 0 仓才允许移出 (T-FIX-18 原语义不被破坏)
        let mut act2 = vec!["xyz".to_string()];
        sync_active_dexs(&mut act2, &[], &["xyz".to_string()]);
        assert!(act2.is_empty(), "明确 0 仓的成功响应才允许移出");
    }

    /// T-OBS-21: `is_rate_limited` 必须能从 anyhow 错误链中识别 429 标记,
    /// 且不受外层 context 包裹影响。这是 `get_positions` 短路全 DEX 扫描的判据。
    #[test]
    fn test_is_rate_limited_detection() {
        // 1. 直接构造的 RateLimited 应被识别
        let inner = anyhow!("HTTP 429: Too Many Requests");
        let rl = RateLimited { source: inner };
        let err: anyhow::Error = rl.into();
        assert!(is_rate_limited(&err), "RateLimited 必须被识别");

        // 2. 被 context 层层包裹后仍应识别 (anyhow 的错误链向下查找)
        let inner = anyhow!("HTTP 429: Too Many Requests");
        let rl = RateLimited { source: inner };
        let wrapped: anyhow::Error = anyhow::Error::new(rl).context("get_positions failed");
        assert!(
            is_rate_limited(&wrapped),
            "context 包裹后 RateLimited 仍须被识别"
        );

        // 3. 普通网络错误不应误判 (否则会误短路扫描)
        let net_err = anyhow!("HTTP send error: connection reset");
        assert!(!is_rate_limited(&net_err), "普通网络错误不得判为限流");
    }

    /// T-OBS-21: RateLimited 的 Display/source 必须保留原始错误上下文,
    /// 否则日志里只剩 "rate limited" 而无 HTTP 响应体样本, 排障要重新加日志。
    #[test]
    fn test_rate_limited_preserves_context() {
        let inner = anyhow!("Hyperliquid/CloudFront 429 (attempt 1/3): body=null");
        let rl = RateLimited { source: inner };
        let disp = format!("{}", rl);
        assert!(
            disp.contains("429") && disp.contains("attempt 1/3"),
            "Display 必须保留原始上下文, 实得: {}",
            disp
        );
        assert!(
            std::error::Error::source(&rl).is_some(),
            "source() 应返回原始错误"
        );
    }

    fn bal(coin: &str, total: &str) -> hyperliquid_rust_sdk::UserTokenBalance {
        hyperliquid_rust_sdk::UserTokenBalance {
            coin: coin.to_string(),
            hold: "0".to_string(),
            total: total.to_string(),
            entry_ntl: "0".to_string(),
        }
    }

    fn resp(
        balances: Vec<hyperliquid_rust_sdk::UserTokenBalance>,
    ) -> hyperliquid_rust_sdk::UserTokenBalanceResponse {
        hyperliquid_rust_sdk::UserTokenBalanceResponse { balances }
    }

    /// 2026-09-30 reviewer 复核 (P1-1): 四种响应形态的权益/可信性语义。
    ///
    /// 事故背景: `spot_query_ok` 原先在检查余额内容前就置 true, 于是 USDC
    /// `total` 非法时仍判可信, 静默 0.0 被当成"可信零余额"→ breaker 启动时代
    /// 重置 → peak 基准被永久改写。
    #[test]
    fn test_resolve_spot_equity_boundaries() {
        // ① 正数 USDC → 取其值, 可信
        let (v, ok) = resolve_spot_equity(&resp(vec![bal("USDC", "785.76")]), 500.0);
        assert_eq!(v, 785.76);
        assert!(ok, "正数 USDC 是有效数据");

        // ② 合法零余额 → 0, 可信 (真实清仓必须能进确认窗口)
        let (v, ok) = resolve_spot_equity(&resp(vec![bal("USDC", "0")]), 0.0);
        assert_eq!(v, 0.0);
        assert!(ok, "USDC=0 且主 DEX 也没钱才是合法零余额");

        // ③ 空列表 → 零余额, 可信
        let (v, ok) = resolve_spot_equity(&resp(vec![]), 0.0);
        assert_eq!(v, 0.0);
        assert!(ok, "空 balances 且主 DEX 也没钱 = 零余额");

        // ④ 无 USDC 条目 (只有其他币) → 零余额, 可信
        let (v, ok) = resolve_spot_equity(&resp(vec![bal("HYPE", "1000")]), 0.0);
        assert_eq!(v, 0.0);
        assert!(ok, "USD 计价账户无 USDC 条目即零余额");

        // 主 DEX 还有钱时, 三种“零”互相矛盾, 不能拿去清风控基准
        for balances in [vec![bal("USDC", "0")], vec![], vec![bal("HYPE", "1000")]] {
            let (v, ok) = resolve_spot_equity(&resp(balances), 805.65);
            assert_eq!(v, 0.0);
            assert!(!ok, "主 DEX 有钱而现货是零, 证据矛盾, 必须不可信");
        }

        // ⑤ 坏 total (非数字) → 占位 0, **不可信** (fail-closed)
        let (v, ok) = resolve_spot_equity(&resp(vec![bal("USDC", "N/A")]), 805.65);
        assert_eq!(v, 0.0);
        assert!(
            !ok,
            "USDC total 非法必须判不可信 —— 否则静默 0.0 会被当成可信零余额引发时代重置"
        );

        // ⑥ 坏 total (空串) → 不可信
        let (_v, ok) = resolve_spot_equity(&resp(vec![bal("USDC", "")]), 805.65);
        assert!(!ok, "空串 total 同样必须不可信");

        // ⑦ 非有限 (inf / NaN) → 不可信
        let (_v, ok) = resolve_spot_equity(&resp(vec![bal("USDC", "inf")]), 805.65);
        assert!(!ok, "inf 必须不可信");
        let (_v, ok) = resolve_spot_equity(&resp(vec![bal("USDC", "NaN")]), 805.65);
        assert!(!ok, "NaN 必须不可信");
    }

    fn meta(name: &str) -> hyperliquid_rust_sdk::AssetMeta {
        hyperliquid_rust_sdk::AssetMeta {
            name: name.to_string(),
            sz_decimals: 3,
        }
    }

    // P0 回归 (信号未下单事故): builder-dex 资产 ID 公式
    // SDK enumerate 分配把 extend 进来的 xyz:SNDK 错配为 234+16=250 → L1 拒单;
    // 注入后必须命中官方公式 100000 + dex_index*10000 + index_in_meta。
    #[test]
    fn test_builder_dex_asset_id_formula() {
        let mut map = HashMap::new();
        map.insert("BTC".to_string(), 0u32); // 主 DEX (SDK 正确分配)
        map.insert("xyz:SNDK".to_string(), 250u32); // extend 造成的错误值

        // 构造 17 个 xyz 资产, SNDK 在 index 16 (实测主网序)
        let universe: Vec<_> = (0..16)
            .map(|i| meta(&format!("xyz:A{}", i)))
            .chain(std::iter::once(meta("xyz:SNDK")))
            .collect();

        let n = apply_builder_dex_asset_ids(&mut map, 1, &universe);

        assert_eq!(n, 17);
        assert_eq!(map["xyz:SNDK"], 110_016, "官方公式: 100000+1*10000+16");
        assert_eq!(map["xyz:A0"], 110_000);
        assert_eq!(map["BTC"], 0, "主 DEX 键严禁被注入覆盖");
    }

    // dex_index 通用性: 第二个 builder DEX (index 2) 基数应为 120000
    #[test]
    fn test_builder_dex_formula_second_dex() {
        let mut map = HashMap::new();
        let universe = vec![meta("other:AAA"), meta("other:BBB")];
        apply_builder_dex_asset_ids(&mut map, 2, &universe);
        assert_eq!(map["other:AAA"], 120_000);
        assert_eq!(map["other:BBB"], 120_001);
    }

    // P0 回归 (invalid price 拒单): 价格 5 位有效数字归一化
    #[test]
    fn test_round_px_5_sig_figs() {
        // 实盘事故价: xyz:SNDK 6 位有效数字 → 必须 round 到网格点
        assert!(
            (round_px_5_sig_figs(1719.45) - 1719.4).abs() < 1e-9
                || (round_px_5_sig_figs(1719.45) - 1719.5).abs() < 1e-9,
            "1719.45 必须归一化到 1719.4 或 1719.5"
        );
        assert!(
            (round_px_5_sig_figs(1716.85) - 1716.8).abs() < 1e-9
                || (round_px_5_sig_figs(1716.85) - 1716.9).abs() < 1e-9
        );
        // 已是 5 位有效数字的价格保持不变
        assert!((round_px_5_sig_figs(1719.4) - 1719.4).abs() < 1e-9);
        assert!((round_px_5_sig_figs(97.0) - 97.0).abs() < 1e-9);
        assert!((round_px_5_sig_figs(0.12345) - 0.12345).abs() < 1e-12);
        // 大价格量级: 60604.5 (6位) -> 60605 (5位); 123456 (6位) -> 123460
        assert!(
            (round_px_5_sig_figs(60604.5) - 60605.0).abs() < 1e-9
                || (round_px_5_sig_figs(60604.5) - 60604.0).abs() < 1e-9
        );
        assert!((round_px_5_sig_figs(123456.0) - 123460.0).abs() < 1e-6);
        // 边界防御: 非法输入原样返回
        assert_eq!(round_px_5_sig_figs(0.0), 0.0);
        assert_eq!(round_px_5_sig_figs(-5.0), -5.0);
        assert!(round_px_5_sig_figs(f64::NAN).is_nan());
        // SL 派生价: 1719.45 * 0.97 = 1667.8665 (8位) -> 1667.9
        assert!((round_px_5_sig_figs(1719.45 * 0.97) - 1667.9).abs() < 1e-9);
    }

    // P0 回归 (引擎失明事故): xyz 持仓符号归一化
    #[test]
    fn test_from_hl_api_coin() {
        assert_eq!(from_hl_api_coin("xyz:SNDK"), "SNDK");
        assert_eq!(from_hl_api_coin("xyz:SMSN"), "SAMSUNG", "池内韩股长名归一");
        assert_eq!(from_hl_api_coin("xyz:SKHX"), "SKHYNIX");
        assert_eq!(from_hl_api_coin("BTC"), "BTC", "主 DEX 裸名原样");
        assert_eq!(from_hl_api_coin("xyz:AAPL"), "AAPL");
    }

    // T-FIX-18: DEX 掉线不得从 active_dexs 剔除 (防 positions_degraded 误清零导致误平仓与撤止损)
    #[test]
    fn test_sync_active_dexs_preserves_failing_dex() {
        let mut act = vec!["xyz".to_string(), "flx".to_string()];

        // 场景 1: xyz 请求失败 (既不在 hit 也不在 empty_success), flx 成功且为 0 仓
        let hit = vec![];
        let empty_success = vec!["flx".to_string()];
        sync_active_dexs(&mut act, &hit, &empty_success);

        // 验证: xyz 依然必须保留在 act 中! 只有明确 0 仓的 flx 被移出
        assert_eq!(act, vec!["xyz".to_string()]);

        // 场景 2: xyz 再次失败, 新增 vntl 发现有仓位
        let hit = vec!["vntl".to_string()];
        let empty_success = vec![];
        sync_active_dexs(&mut act, &hit, &empty_success);

        // 验证: xyz 依然保留, vntl 加入
        assert_eq!(act, vec!["xyz".to_string(), "vntl".to_string()]);

        // 场景 3: xyz 最终恢复并明确 0 仓
        let hit = vec![];
        let empty_success = vec!["xyz".to_string()];
        sync_active_dexs(&mut act, &hit, &empty_success);

        // 验证: xyz 安全移出, vntl 仍有仓保留
        assert_eq!(act, vec!["vntl".to_string()]);
    }

    fn make_asset_pos(coin: &str, szi: &str) -> hyperliquid_rust_sdk::AssetPosition {
        serde_json::from_value(serde_json::json!({
            "type": "oneWay",
            "position": {
                "coin": coin,
                "szi": szi,
                "entryPx": "100.0",
                "leverage": { "type": "cross", "value": 10 },
                "liquidationPx": "50.0",
                "marginUsed": "10.0",
                "positionValue": "100.0",
                "returnOnEquity": "0.1",
                "unrealizedPnl": "5.0",
                "maxLeverage": 20,
                "cumFunding": { "allTime": "0.0", "sinceOpen": "0.0", "sinceChange": "0.0" }
            }
        }))
        .expect("failed to deserialize test AssetPosition")
    }

    /// T-FIX-20261017-RS-POSITION-INPUT: 输入解析全边界与鉴别力测试
    /// 覆盖：正常多/空、真零仓、正负粉尘、空串、纯空白、非法文本、NaN/Inf 变体及混合记录。
    #[test]
    fn test_parse_clearinghouse_positions_all_boundaries() {
        // 1. 正常多空仓
        let normal_long = make_asset_pos("xyz:SNDK", "15.0");
        let res_long = parse_clearinghouse_positions(&[normal_long]);
        assert_eq!(res_long.positions.len(), 1);
        assert_eq!(res_long.positions[0].symbol.as_str(), "SNDK");
        assert_eq!(res_long.positions[0].size, 15.0);
        assert!(res_long.has_effective_pos);
        assert!(!res_long.has_invalid_record);

        let normal_short = make_asset_pos("BTC", "-0.75");
        let res_short = parse_clearinghouse_positions(&[normal_short]);
        assert_eq!(res_short.positions.len(), 1);
        assert_eq!(res_short.positions[0].symbol.as_str(), "BTC");
        assert_eq!(res_short.positions[0].size, -0.75);
        assert!(res_short.has_effective_pos);
        assert!(!res_short.has_invalid_record);

        // 2. 真零仓与粉尘过滤 (sz.abs() < 1e-8) -> 正常过滤, 不是坏记录
        let zero_pos = make_asset_pos("ETH", "0.0");
        let res_zero = parse_clearinghouse_positions(&[zero_pos]);
        assert!(res_zero.positions.is_empty());
        assert!(!res_zero.has_effective_pos);
        assert!(!res_zero.has_invalid_record);

        let dust_pos = make_asset_pos("SOL", "1e-9");
        let dust_neg = make_asset_pos("SOL", "-5e-9");
        let res_dust = parse_clearinghouse_positions(&[dust_pos, dust_neg]);
        assert!(res_dust.positions.is_empty());
        assert!(!res_dust.has_effective_pos);
        assert!(!res_dust.has_invalid_record);

        // 3. 空串与纯空白 -> 坏记录, 不生成持仓
        let empty_pos = make_asset_pos("AVAX", "");
        let res_empty = parse_clearinghouse_positions(&[empty_pos]);
        assert!(res_empty.positions.is_empty());
        assert!(!res_empty.has_effective_pos);
        assert!(res_empty.has_invalid_record);

        let blank_pos = make_asset_pos("AVAX", "   ");
        let res_blank = parse_clearinghouse_positions(&[blank_pos]);
        assert!(res_blank.positions.is_empty());
        assert!(res_blank.has_invalid_record);

        // 4. 非法非数字文本 -> 坏记录, 不生成持仓
        let invalid_pos = make_asset_pos("DOGE", "not_a_number");
        let res_invalid = parse_clearinghouse_positions(&[invalid_pos]);
        assert!(res_invalid.positions.is_empty());
        assert!(res_invalid.has_invalid_record);

        // 5. NaN 变体 -> 坏记录, NaN 严禁进入 HlPosition
        let nan_pos1 = make_asset_pos("LINK", "NaN");
        let nan_pos2 = make_asset_pos("LINK", "nan");
        let res_nan = parse_clearinghouse_positions(&[nan_pos1, nan_pos2]);
        assert!(res_nan.positions.is_empty());
        assert!(res_nan.has_invalid_record);

        // 6. ±Inf 变体 -> 坏记录, Inf 严禁进入 HlPosition
        let inf_pos1 = make_asset_pos("UNI", "inf");
        let inf_pos2 = make_asset_pos("UNI", "+Infinity");
        let inf_pos3 = make_asset_pos("UNI", "-inf");
        let res_inf = parse_clearinghouse_positions(&[inf_pos1, inf_pos2, inf_pos3]);
        assert!(res_inf.positions.is_empty());
        assert!(res_inf.has_invalid_record);

        // 7. 混合好坏记录: 同一响应中有合法持仓、粉尘与坏记录
        let mixed = vec![
            make_asset_pos("BTC", "1.5"),       // 正常多仓
            make_asset_pos("ETH", "NaN"),       // 坏记录
            make_asset_pos("SOL", "1e-9"),      // 粉尘
            make_asset_pos("xyz:SNDK", "-2.0"), // 正常空仓
            make_asset_pos("xyz:SMSN", "   "),  // 空白坏记录
        ];
        let res_mixed = parse_clearinghouse_positions(&mixed);
        // 有效部分保留: BTC 1.5 和 SAMSUNG -2.0
        assert_eq!(res_mixed.positions.len(), 2);
        assert_eq!(res_mixed.positions[0].symbol.as_str(), "BTC");
        assert_eq!(res_mixed.positions[0].size, 1.5);
        assert_eq!(res_mixed.positions[1].symbol.as_str(), "SNDK");
        assert_eq!(res_mixed.positions[1].size, -2.0);
        // 存在坏记录标记事实不完整
        assert!(res_mixed.has_effective_pos);
        assert!(res_mixed.has_invalid_record);
        // 断言所有生成的持仓数量全部为有限数
        for p in &res_mixed.positions {
            assert!(p.size.is_finite());
            assert_ne!(p.size, 0.0);
        }
    }

    /// T-FIX-20261017-RS-POSITION-INPUT: 跨轮扫描列表构建的三类场景与全量扫描
    #[test]
    fn test_build_dex_scan_list_scenarios() {
        let perps = vec!["xyz".to_string(), "flx".to_string(), "vntl".to_string()];

        // 场景 1: 首轮 active_dexs 为空，但 xyz 发生未决 (在 pending_dexs 中)
        let active1 = vec![];
        let pending1 = vec!["xyz".to_string()];
        let list1 = build_dex_scan_list(false, &perps, &active1, &pending1);
        assert_eq!(list1, vec![None, Some("xyz")]);

        // 场景 2: xyz 曾被移出活跃列表 (active_dexs 为空)，新一轮又进 pending_dexs
        let active2 = vec![];
        let pending2 = vec!["xyz".to_string()];
        let list2 = build_dex_scan_list(false, &perps, &active2, &pending2);
        assert_eq!(list2, vec![None, Some("xyz")]);

        // 场景 3: 已有活跃 DEX (active_dexs 包含 xyz)，同时因失败进 pending_dexs
        let active3 = vec!["xyz".to_string()];
        let pending3 = vec!["xyz".to_string()];
        let list3 = build_dex_scan_list(false, &perps, &active3, &pending3);
        // 去重后只查一次，避免重复请求
        assert_eq!(list3, vec![None, Some("xyz")]);

        // 场景 4: 既有活跃 DEX (xyz) 又有其他未决 DEX (flx)
        let active4 = vec!["xyz".to_string()];
        let pending4 = vec!["flx".to_string()];
        let list4 = build_dex_scan_list(false, &perps, &active4, &pending4);
        assert_eq!(list4, vec![None, Some("xyz"), Some("flx")]);

        // 场景 5: 全量扫描 (do_full = true) 必须包含全部 DEX，无论 active/pending 为何
        let list5 = build_dex_scan_list(true, &perps, &active4, &pending4);
        assert_eq!(list5, vec![None, Some("xyz"), Some("flx"), Some("vntl")]);
    }

    /// T-FIX-20261017-RS-POSITION-INPUT (R1 修复验证):
    /// 首轮失败 → 局部重查 → 持续失败 → 明确可信成功后真实 pending 解除并恢复正常
    #[test]
    fn test_pending_dexs_lifecycle_full_recovery_via_outcome() {
        let perps = vec!["xyz".to_string(), "flx".to_string()];
        let mut active_dexs = Vec::new();
        let mut pending_dexs = Vec::new();

        // --- 第 1 轮: 全量扫描 (初始 active/pending 均为空) ---
        let list1 = build_dex_scan_list(true, &perps, &active_dexs, &pending_dexs);
        assert_eq!(list1, vec![None, Some("xyz"), Some("flx")]);

        let mut outcome1 = DexScanBatchOutcome::new();
        // 主 DEX (None) 成功，无仓位
        let parsed_main = parse_clearinghouse_positions(&[]);
        outcome1.record_parsed(None, &parsed_main);
        // xyz 查询失败
        outcome1.record_failure(Some("xyz"));
        // flx 成功空仓
        let parsed_flx = parse_clearinghouse_positions(&[]);
        outcome1.record_parsed(Some("flx"), &parsed_flx);

        let degraded1 = outcome1.commit(&mut active_dexs, &mut pending_dexs);
        assert!(degraded1, "第 1 轮 xyz 失败，必须降级");
        assert_eq!(
            pending_dexs,
            vec!["xyz".to_string()],
            "xyz 必须处于未决队列中"
        );
        assert!(active_dexs.is_empty(), "flx 空仓移出，xyz 失败不进 active");

        // --- 第 2 轮: 局部扫描 (非全量) 重查 xyz ---
        let list2 = build_dex_scan_list(false, &perps, &active_dexs, &pending_dexs);
        assert_eq!(
            list2,
            vec![None, Some("xyz")],
            "非全量扫描必须包含未决的 xyz"
        );

        let mut outcome2 = DexScanBatchOutcome::new();
        outcome2.record_parsed(None, &parsed_main);
        // xyz 再次失败 (例如返回坏记录)
        let bad_pos = make_asset_pos("xyz:SNDK", "NaN");
        let parsed_bad = parse_clearinghouse_positions(&[bad_pos]);
        outcome2.record_parsed(Some("xyz"), &parsed_bad);

        let degraded2 = outcome2.commit(&mut active_dexs, &mut pending_dexs);
        assert!(degraded2, "第 2 轮 xyz 依然失败，必须保持降级");
        assert_eq!(
            pending_dexs,
            vec!["xyz".to_string()],
            "xyz 必须依然在 pending 中"
        );

        // --- 第 3 轮: 局部扫描，xyz 明确可信成功 (无坏记录) ---
        let list3 = build_dex_scan_list(false, &perps, &active_dexs, &pending_dexs);
        assert_eq!(list3, vec![None, Some("xyz")]);

        let mut outcome3 = DexScanBatchOutcome::new();
        outcome3.record_parsed(None, &parsed_main);
        // xyz 成功返回有效持仓
        let good_pos = make_asset_pos("xyz:SNDK", "10.0");
        let parsed_good = parse_clearinghouse_positions(&[good_pos]);
        outcome3.record_parsed(Some("xyz"), &parsed_good);

        // 验证 R1 核心修复: outcome3.pending_to_remove 必须正确收集到 "xyz"
        assert_eq!(outcome3.pending_to_remove, vec!["xyz".to_string()]);

        let degraded3 = outcome3.commit(&mut active_dexs, &mut pending_dexs);
        // 核心断言: xyz 成功解除，pending 清空，系统完全恢复！
        assert!(!degraded3, "第 3 轮 xyz 明确成功后，降级必须彻底解除！");
        assert!(pending_dexs.is_empty(), "pending_dexs 必须被清空");
        assert_eq!(
            active_dexs,
            vec!["xyz".to_string()],
            "xyz 有仓位，必须进入 active_dexs"
        );
    }

    /// T-FIX-20261017-RS-POSITION-INPUT (R2 修复验证):
    /// 全量扫描 429 短路遗漏新 DEX → 已尝试项恢复后仍降级 → 新 DEX 自身核查后才恢复
    #[test]
    fn test_short_circuit_unscanned_dex_tracking_and_recovery() {
        let perps = vec!["xyz".to_string(), "flx".to_string(), "vntl".to_string()];
        let mut active_dexs = Vec::new();
        let mut pending_dexs = Vec::new();

        // --- 第 1 轮: 全量扫描，在 xyz 处发生 429 短路 ---
        let list1 = build_dex_scan_list(true, &perps, &active_dexs, &pending_dexs);
        assert_eq!(list1, vec![None, Some("xyz"), Some("flx"), Some("vntl")]);

        let mut outcome1 = DexScanBatchOutcome::new();
        // 主 DEX 成功
        let parsed_main = parse_clearinghouse_positions(&[]);
        outcome1.record_parsed(None, &parsed_main);

        // xyz (index 1) 遭遇 429 触发短路 break
        outcome1.record_failure(Some("xyz"));
        // R2: 短路时将后续未执行的全部剩余项 [flx, vntl] 纳入未决
        outcome1.record_short_circuit_skipped(list1.iter().skip(2).copied());

        let degraded1 = outcome1.commit(&mut active_dexs, &mut pending_dexs);
        assert!(degraded1, "发生 429 短路必须降级");
        // 核心断言 (R2): 未执行的 flx 与 vntl 必须全部被安全纳入 pending_dexs！
        assert_eq!(
            pending_dexs,
            vec!["xyz".to_string(), "flx".to_string(), "vntl".to_string()],
            "短路跳过的所有后续必要 DEX 必须被登记入 pending"
        );

        // --- 第 2 轮: 局部扫描，已尝试项 xyz 恢复，但 flx/vntl 尚未成功 ---
        let list2 = build_dex_scan_list(false, &perps, &active_dexs, &pending_dexs);
        // 断言: 局部扫描必须覆盖所有未决的 DEX！
        assert_eq!(
            list2,
            vec![None, Some("xyz"), Some("flx"), Some("vntl")],
            "非全量扫描必须包含此前短路跳过的全部 DEX"
        );

        let mut outcome2 = DexScanBatchOutcome::new();
        outcome2.record_parsed(None, &parsed_main);
        // xyz 本轮恢复成功 (明确 0 仓)
        outcome2.record_parsed(Some("xyz"), &parsed_main);
        // flx 本轮依然请求失败
        outcome2.record_failure(Some("flx"));
        // vntl 本轮依然请求失败
        outcome2.record_failure(Some("vntl"));

        let degraded2 = outcome2.commit(&mut active_dexs, &mut pending_dexs);
        // 核心断言 (反稀释): xyz 虽然恢复，但未核查的 flx/vntl 仍失败，系统绝不得误报正常！
        assert!(degraded2, "已尝试项恢复不能代替未核查项，系统必须维持降级");
        assert!(
            !pending_dexs.contains(&"xyz".to_string()),
            "xyz 应已成功解除"
        );
        assert_eq!(
            pending_dexs,
            vec!["flx".to_string(), "vntl".to_string()],
            "尚未核查成功的 flx 和 vntl 必须牢固留在 pending"
        );

        // --- 第 3 轮: flx 与 vntl 自身明确可信成功 ---
        let mut outcome3 = DexScanBatchOutcome::new();
        outcome3.record_parsed(None, &parsed_main);
        outcome3.record_parsed(Some("flx"), &parsed_main);
        outcome3.record_parsed(Some("vntl"), &parsed_main);

        let degraded3 = outcome3.commit(&mut active_dexs, &mut pending_dexs);
        // 核心断言: 全部 DEX 自身明确核查成功后，才完全解除降级！
        assert!(!degraded3, "全部 DEX 自身成功后方可解除降级");
        assert!(pending_dexs.is_empty(), "pending_dexs 必须彻底清空");
    }

    /// T-FIX-20261017-RS-POSITION-INPUT: 混合好坏记录与反稀释不变量测试
    #[test]
    fn test_mixed_bad_records_and_anti_dilution_invariants() {
        let mut active_dexs = Vec::new();
        let mut pending_dexs = Vec::new();

        // 1. 同一 DEX 内部好坏混合
        let mixed = vec![
            make_asset_pos("xyz:SNDK", "10.0"), // 有效多仓
            make_asset_pos("xyz:SMSN", "NaN"),  // 坏记录
        ];
        let parsed_mixed = parse_clearinghouse_positions(&mixed);
        assert!(parsed_mixed.has_effective_pos);
        assert!(parsed_mixed.has_invalid_record);

        let mut outcome = DexScanBatchOutcome::new();
        outcome.record_parsed(Some("xyz"), &parsed_mixed);

        // 断言: 有效持仓被保留在 hit_dexs，但因坏记录必须加入 pending_to_add，绝不进 pending_to_remove
        assert_eq!(outcome.hit_dexs, vec!["xyz".to_string()]);
        assert_eq!(outcome.pending_to_add, vec!["xyz".to_string()]);
        assert!(
            outcome.pending_to_remove.is_empty(),
            "有坏记录时绝不能加入解除队列"
        );
        assert!(
            outcome.empty_success_dexs.is_empty(),
            "有坏记录时绝不能认定为明确空仓"
        );

        let degraded = outcome.commit(&mut active_dexs, &mut pending_dexs);
        assert!(degraded, "混合坏记录必须触发降级");
        assert!(
            pending_dexs.contains(&"xyz".to_string()),
            "xyz 必须处于未决队列中"
        );

        // 2. 多 DEX 间反稀释: 主 DEX 与 flx 成功，不能稀释 xyz 的未决降级
        let mut outcome2 = DexScanBatchOutcome::new();
        let parsed_empty = parse_clearinghouse_positions(&[]);
        outcome2.record_parsed(None, &parsed_empty);
        outcome2.record_parsed(Some("flx"), &parsed_empty);

        let degraded2 = outcome2.commit(&mut active_dexs, &mut pending_dexs);
        assert!(degraded2, "其他 DEX 成功绝不能冲刷已有的未决降级状态！");
        assert!(pending_dexs.contains(&"xyz".to_string()));
    }

    #[test]
    fn test_parse_order_status_response_scenarios() {
        let sym = Symbol::new("SNDK");
        let cloid = "0x11111111111111111111111111111111";

        // 1. unknownOid -> NotFound
        let raw_not_found = serde_json::json!({
            "status": "unknownOid"
        });
        assert_eq!(
            parse_order_status_and_fills(&raw_not_found, &[], &sym, cloid, None).unwrap(),
            OrderStatusQuery::NotFound
        );

        // 2. filled 但提供了真实 fills (R2: 限价 202.0 但真实成交 199.0 与 200.0, 均价必须为 199.6)
        let raw_filled = serde_json::json!({
            "status": "order",
            "order": {
                "order": {
                    "coin": "xyz:SNDK",
                    "side": "B",
                    "limitPx": "202.0",
                    "sz": "1.0",
                    "origSz": "1.0",
                    "oid": 12345,
                    "cloid": cloid
                },
                "status": "filled"
            }
        });
        let fills = vec![
            HlFill {
                symbol: sym.clone(),
                side: "buy".to_string(),
                px: 199.0,
                sz: 0.4,
                time_ms: 1000,
                fee: 0.1,
                closed_pnl: 0.0,
                dir: "Open Long".to_string(),
                oid: 12345,
                tid: 1,
                cloid: Some(cloid.to_string()),
            },
            HlFill {
                symbol: sym.clone(),
                side: "buy".to_string(),
                px: 200.0,
                sz: 0.6,
                time_ms: 2000,
                fee: 0.1,
                closed_pnl: 0.0,
                dir: "Open Long".to_string(),
                oid: 12345,
                tid: 2,
                cloid: Some(cloid.to_string()),
            },
        ];
        let res = parse_order_status_and_fills(&raw_filled, &fills, &sym, cloid, None).unwrap();
        match res {
            OrderStatusQuery::Filled { oid, fills } => {
                assert_eq!(oid, 12345);
                assert!((fills.total_sz - 1.0).abs() < 1e-6);
                assert!(
                    (fills.avg_px - 199.6).abs() < 1e-6,
                    "真实均价必须为 199.6，绝不能使用委托限价 202.0"
                );
                assert_eq!(fills.last_fill_time_ms, Some(2000));
            }
            other => panic!("expected Filled, got {:?}", other),
        }

        // 3. filled 但缺少真实 fills (R2: 事实不足保持未知，绝不拿限价冒充)
        let res_no_fills =
            parse_order_status_and_fills(&raw_filled, &[], &sym, cloid, None).unwrap();
        match res_no_fills {
            OrderStatusQuery::Unknown { reason, .. } => {
                assert!(reason.contains("no matching userFills records found"));
            }
            other => panic!("expected Unknown when fills missing, got {:?}", other),
        }

        // 4. canceled 确认 0 成交 (origSz == sz 且无成交记录)
        let raw_cancelled_zero = serde_json::json!({
            "status": "order",
            "order": {
                "order": {
                    "coin": "xyz:SNDK",
                    "side": "B",
                    "limitPx": "100.5",
                    "sz": "10.0",
                    "origSz": "10.0",
                    "oid": 12346,
                    "cloid": cloid
                },
                "status": "canceled"
            }
        });
        assert_eq!(
            parse_order_status_and_fills(&raw_cancelled_zero, &[], &sym, cloid, None).unwrap(),
            OrderStatusQuery::Cancelled {
                oid: 12346,
                orig_sz: 10.0,
                remaining_sz: 10.0,
                fills: None
            }
        );

        // 5. canceled 部分成交但缺少 fills -> Unknown
        let raw_cancelled_partial = serde_json::json!({
            "status": "order",
            "order": {
                "order": {
                    "coin": "xyz:SNDK",
                    "side": "B",
                    "limitPx": "100.5",
                    "sz": "4.0",
                    "origSz": "10.0",
                    "oid": 12347,
                    "cloid": cloid
                },
                "status": "canceled"
            }
        });
        let res_partial_no_fills =
            parse_order_status_and_fills(&raw_cancelled_partial, &[], &sym, cloid, None).unwrap();
        assert!(matches!(
            res_partial_no_fills,
            OrderStatusQuery::Unknown { .. }
        ));

        // 6. 异常非法数值 (NaN/Inf/sz > origSz/负数) -> 严格返回 Unknown
        let raw_bad_num = serde_json::json!({
            "status": "order",
            "order": {
                "order": {
                    "coin": "xyz:SNDK",
                    "side": "B",
                    "limitPx": "NaN",
                    "sz": "10.0",
                    "origSz": "10.0",
                    "oid": 12348
                },
                "status": "open"
            }
        });
        assert!(matches!(
            parse_order_status_and_fills(&raw_bad_num, &[], &sym, cloid, None).unwrap(),
            OrderStatusQuery::Unknown { .. }
        ));

        // 7. cloid 不匹配防混淆
        let raw_cloid_mismatch = serde_json::json!({
            "status": "order",
            "order": {
                "order": {
                    "coin": "xyz:SNDK",
                    "side": "B",
                    "limitPx": "100.5",
                    "sz": "10.0",
                    "origSz": "10.0",
                    "oid": 12349,
                    "cloid": "0x99999999999999999999999999999999"
                },
                "status": "open"
            }
        });
        assert!(matches!(
            parse_order_status_and_fills(&raw_cloid_mismatch, &[], &sym, cloid, None).unwrap(),
            OrderStatusQuery::Unknown { .. }
        ));
    }

    fn probe_order() -> serde_json::Value {
        serde_json::json!({"status":"order","order":{"status":"filled","order":{
            "coin":"xyz:SNDK","side":"B","limitPx":"120","origSz":"10","sz":"0",
            "oid":123,"cloid":"0x11111111111111111111111111111111","reduceOnly":false
        }}})
    }

    fn probe_fill(oid: u64, cloid: &str, sz: f64) -> HlFill {
        HlFill {
            symbol: Symbol::new("SNDK"),
            side: "B".into(),
            px: 110.0,
            sz,
            time_ms: 1792320000000,
            fee: 0.0,
            closed_pnl: 0.0,
            dir: "Open Long".into(),
            oid,
            tid: 5,
            cloid: Some(cloid.into()),
        }
    }

    #[test]
    fn test_codex_open01_incomplete_fills_must_stay_unknown() {
        let cloid = "0x11111111111111111111111111111111";
        let actual = parse_order_status_and_fills(
            &probe_order(),
            &[probe_fill(123, cloid, 6.0)],
            &Symbol::new("SNDK"),
            cloid,
            None,
        )
        .unwrap();
        assert!(
            matches!(actual, OrderStatusQuery::Unknown { .. }),
            "incomplete fill set accepted: {actual:?}"
        );
    }

    #[test]
    fn test_codex_open01_conflicting_identity_must_stay_unknown() {
        let cloid = "0x11111111111111111111111111111111";
        let actual = parse_order_status_and_fills(
            &probe_order(),
            &[probe_fill(123, "0x22222222222222222222222222222222", 10.0)],
            &Symbol::new("SNDK"),
            cloid,
            None,
        )
        .unwrap();
        assert!(
            matches!(actual, OrderStatusQuery::Unknown { .. }),
            "contradictory cloid accepted: {actual:?}"
        );
    }

    #[test]
    fn test_codex_open01_conflicting_direction_must_stay_unknown() {
        let cloid = "0x11111111111111111111111111111111";
        let mut fill = probe_fill(123, cloid, 10.0);
        fill.side = "A".into();
        fill.dir = "Open Short".into();
        let actual = parse_order_status_and_fills(
            &probe_order(),
            &[fill],
            &Symbol::new("SNDK"),
            cloid,
            None,
        )
        .unwrap();
        assert!(
            matches!(actual, OrderStatusQuery::Unknown { .. }),
            "sell fill accepted for buy order: {actual:?}"
        );
    }

    #[test]
    fn test_codex_open01_conflicting_oid_must_stay_unknown() {
        let cloid = "0x11111111111111111111111111111111";
        let actual = parse_order_status_and_fills(
            &probe_order(),
            &[probe_fill(999, cloid, 10.0)],
            &Symbol::new("SNDK"),
            cloid,
            None,
        )
        .unwrap();
        assert!(
            matches!(actual, OrderStatusQuery::Unknown { .. }),
            "conflicting oid accepted: {actual:?}"
        );
    }

    #[test]
    fn test_codex_open01_unknown_oid_with_cloid_fills_stays_unknown() {
        let cloid = "0x11111111111111111111111111111111";
        let raw_unknown_oid = serde_json::json!({
            "status": "unknownOid"
        });
        // 当返回 unknownOid 但 userFills 中已存在该 cloid 的有效成交时，绝不能返回 NotFound 丢弃证据！
        let actual = parse_order_status_and_fills(
            &raw_unknown_oid,
            &[probe_fill(123, cloid, 10.0)],
            &Symbol::new("SNDK"),
            cloid,
            None,
        )
        .unwrap();
        match actual {
            OrderStatusQuery::Unknown { fills, .. } => {
                assert!(fills.is_some(), "unknownOid with fills must carry fills");
            }
            other => panic!("expected Unknown with fills, got {:?}", other),
        }

        // 若无匹配 cloid 的 fills，正常返回 NotFound
        let actual_clean =
            parse_order_status_and_fills(&raw_unknown_oid, &[], &Symbol::new("SNDK"), cloid, None)
                .unwrap();
        assert!(
            matches!(actual_clean, OrderStatusQuery::NotFound),
            "unknownOid with no fills must be NotFound: {actual_clean:?}"
        );
    }

    #[test]
    fn test_codex_open01_missing_tid_does_not_false_dedup() {
        let cloid = "0x11111111111111111111111111111111";
        let mut fill1 = probe_fill(123, cloid, 4.0);
        fill1.tid = 0;
        fill1.time_ms = 1792320001000;
        fill1.px = 100.0;

        let mut fill2 = probe_fill(123, cloid, 6.0);
        fill2.tid = 0;
        fill2.time_ms = 1792320002000;
        fill2.px = 110.0;

        let actual = parse_order_status_and_fills(
            &probe_order(),
            &[fill1, fill2],
            &Symbol::new("SNDK"),
            cloid,
            None,
        )
        .unwrap();

        match actual {
            OrderStatusQuery::Filled { fills, .. } => {
                assert_eq!(
                    fills.fill_count, 2,
                    "两笔无 tid 的真实成交绝不能被误去重为 1 笔"
                );
                assert_eq!(fills.total_sz, 10.0);
                assert_eq!(fills.first_fill_time_ms, Some(1792320001000));
                assert_eq!(fills.last_fill_time_ms, Some(1792320002000));
                assert!((fills.avg_px - 106.0).abs() < 1e-6);
            }
            other => panic!("expected Filled, got {other:?}"),
        }
    }

    #[test]
    fn test_c3_intent_direction_and_qty_verification() {
        let cloid = "0x11111111111111111111111111111111";
        let sym = Symbol::new("SNDK");

        // 1. 本地意图多 (+1), 但交易所订单为卖 (A) -> Unknown
        let sell_order = serde_json::json!({"status":"order","order":{"status":"open","order":{
            "coin":"xyz:SNDK","side":"A","limitPx":"120","origSz":"10","sz":"10",
            "oid":123,"cloid":cloid,"reduceOnly":false
        }}});
        let exp_long = OrderQueryExpectation {
            purpose: OrderQueryPurpose::Entry,
            direction: Some(1),
            target_qty: Some(10.0),
            since_ms: None,
        };
        let res =
            parse_order_status_and_fills(&sell_order, &[], &sym, cloid, Some(&exp_long)).unwrap();
        assert!(matches!(res, OrderStatusQuery::Unknown { .. }));

        // 2. 本地意图数量 10.0, 但交易所订单数量为 5.0 -> Unknown
        let diff_qty_order = serde_json::json!({"status":"order","order":{"status":"open","order":{
            "coin":"xyz:SNDK","side":"B","limitPx":"120","origSz":"5.0","sz":"5.0",
            "oid":123,"cloid":cloid,"reduceOnly":false
        }}});
        let res2 = parse_order_status_and_fills(&diff_qty_order, &[], &sym, cloid, Some(&exp_long))
            .unwrap();
        assert!(matches!(res2, OrderStatusQuery::Unknown { .. }));
    }

    #[test]
    fn test_c3_small_legal_fill_not_zeroed() {
        let cloid = "0x11111111111111111111111111111111";
        let sym = Symbol::new("SNDK");
        // 订单部分成交，成交数量为 1e-6 (小于 1e-5)
        let open_partial = serde_json::json!({"status":"order","order":{"status":"open","order":{
            "coin":"xyz:SNDK","side":"B","limitPx":"100","origSz":"1.0","sz":"0.999999",
            "oid":123,"cloid":cloid,"reduceOnly":false
        }}});
        let fill = HlFill {
            symbol: sym.clone(),
            side: "buy".into(),
            px: 100.0,
            sz: 1e-6,
            time_ms: 1000,
            fee: 0.0,
            closed_pnl: 0.0,
            dir: "Open Long".into(),
            oid: 123,
            tid: 1,
            cloid: Some(cloid.into()),
        };
        let res = parse_order_status_and_fills(&open_partial, &[fill], &sym, cloid, None).unwrap();
        match res {
            OrderStatusQuery::Open { fills: Some(f), .. } => {
                assert!(
                    (f.total_sz - 1e-6).abs() < 1e-12,
                    "合法小额成交必须保留，不能被置为 None"
                );
            }
            other => panic!("expected Open with fills, got {:?}", other),
        }
    }

    fn probe_fill_recheck4() -> HlFill {
        HlFill {
            symbol: Symbol::new("SNDK"),
            side: "buy".into(),
            px: 100.0,
            sz: 6.0,
            time_ms: 1792320000000,
            fee: 0.0,
            closed_pnl: 0.0,
            dir: "Open Long".into(),
            oid: 123,
            tid: 5,
            cloid: Some("0x11111111111111111111111111111111".into()),
        }
    }

    #[test]
    fn codex_recheck4_cancel_contradiction_must_not_be_terminal() {
        let cloid = "0x11111111111111111111111111111111";
        let raw = serde_json::json!({
            "status": "order",
            "order": {
                "status": "canceled",
                "order": {
                    "coin": "xyz:SNDK",
                    "side": "B",
                    "origSz": "10",
                    "sz": "10",
                    "limitPx": "110",
                    "oid": 123,
                    "cloid": cloid,
                    "reduceOnly": false
                }
            }
        });
        let exp = OrderQueryExpectation {
            purpose: OrderQueryPurpose::Entry,
            direction: Some(1),
            target_qty: Some(10.0),
            since_ms: None,
        };
        let actual = parse_order_status_and_fills(
            &raw,
            &[probe_fill_recheck4()],
            &Symbol::new("SNDK"),
            cloid,
            Some(&exp),
        )
        .unwrap();
        assert!(
            matches!(actual, OrderStatusQuery::Unknown { .. }),
            "zero order cumulative quantity contradicted by fills but settled: {actual:?}"
        );
    }

    #[test]
    fn codex_recheck4_unknown_oid_fills_must_deduplicate() {
        let cloid = "0x11111111111111111111111111111111";
        let exp = OrderQueryExpectation {
            purpose: OrderQueryPurpose::Entry,
            direction: Some(1),
            target_qty: Some(10.0),
            since_ms: None,
        };
        let actual = parse_order_status_and_fills(
            &serde_json::json!({"status": "unknownOid"}),
            &[probe_fill_recheck4(), probe_fill_recheck4()],
            &Symbol::new("SNDK"),
            cloid,
            Some(&exp),
        )
        .unwrap();
        match actual {
            OrderStatusQuery::Unknown {
                fills: Some(summary),
                ..
            } => assert_eq!(summary.total_sz, 6.0, "same tid counted twice: {summary:?}"),
            other => panic!("known matched fill was discarded: {other:?}"),
        }
    }

    async fn run_mock_info_server<F>(handler: F) -> (String, tokio::task::JoinHandle<()>)
    where
        F: Fn(serde_json::Value) -> (u16, serde_json::Value) + Send + Sync + 'static,
    {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let url = format!("http://{}/info", addr);

        let handler = Arc::new(handler);
        let handle = tokio::spawn(async move {
            loop {
                let (mut socket, _) = match listener.accept().await {
                    Ok(s) => s,
                    Err(_) => break,
                };
                let handler = handler.clone();
                tokio::spawn(async move {
                    use tokio::io::{AsyncReadExt, AsyncWriteExt};
                    let mut request = Vec::new();
                    let (body_start, length) = loop {
                        let mut chunk = [0u8; 4096];
                        let n = socket.read(&mut chunk).await.unwrap();
                        assert!(n > 0, "incomplete HTTP headers");
                        request.extend_from_slice(&chunk[..n]);
                        if let Some(end) = request.windows(4).position(|w| w == b"\r\n\r\n") {
                            let headers = String::from_utf8_lossy(&request[..end]);
                            let length = headers
                                .lines()
                                .find_map(|line| {
                                    let (key, value) = line.split_once(':')?;
                                    key.eq_ignore_ascii_case("content-length")
                                        .then(|| value.trim().parse::<usize>().unwrap())
                                })
                                .expect("mock request content length");
                            break (end + 4, length);
                        }
                        assert!(request.len() < 131072);
                    };
                    while request.len() < body_start + length {
                        let mut chunk = [0u8; 4096];
                        let n = socket.read(&mut chunk).await.unwrap();
                        assert!(n > 0, "incomplete HTTP body");
                        request.extend_from_slice(&chunk[..n]);
                    }
                    let body_json: serde_json::Value =
                        serde_json::from_slice(&request[body_start..body_start + length]).unwrap();
                    let (status_code, resp_json) = handler(body_json);
                    let resp_body = resp_json.to_string();
                    let status_line = match status_code {
                        200 => "HTTP/1.1 200 OK",
                        429 => "HTTP/1.1 429 Too Many Requests",
                        500 => "HTTP/1.1 500 Internal Server Error",
                        _ => "HTTP/1.1 400 Bad Request",
                    };
                    let response = format!(
                        "{}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        status_line,
                        resp_body.len(),
                        resp_body
                    );
                    let _ = socket.write_all(response.as_bytes()).await;
                    let _ = socket.flush().await;
                });
            }
        });

        (url, handle)
    }

    #[tokio::test]
    async fn entry_recovery_http_metadata_installs_sdk_ids_and_preserves_dex_identity() {
        let ready = Arc::new(std::sync::atomic::AtomicBool::new(false));
        let seen = ready.clone();
        let (url,server)=run_mock_info_server(move |body| {
            match body["type"].as_str() {
                Some("meta") if body.get("dex").is_none() => (200,serde_json::json!({"universe":[{"name":"BTC","szDecimals":5}]})),
                Some("meta") if !seen.load(std::sync::atomic::Ordering::SeqCst) => (500,serde_json::json!({"error":"temporary"})),
                Some("meta") => (200,serde_json::json!({"universe":[{"name":"xyz:AMD","szDecimals":6},{"name":"xyz:SMSN","szDecimals":3},{"name":"xyz:BTC","szDecimals":1}]})),
                Some("perpDexs") => (200,serde_json::json!([null,{"name":"xyz"}])),
                _=>panic!("unexpected fixture request")
            }
        }).await;
        let client = create_mock_client(&url).await;
        assert!(!client.get_asset_metas().await.unwrap().contains_key("AMD"));
        assert!(!client
            .exchange
            .read()
            .await
            .coin_to_asset
            .contains_key("xyz:AMD"));
        ready.store(true, std::sync::atomic::Ordering::SeqCst);
        let metas = client.get_asset_metas().await.unwrap();
        assert_eq!(metas["AMD"].sz_decimals, 6);
        assert_eq!(metas["SAMSUNG"].sz_decimals, 3);
        assert_eq!(metas["BTC"].sz_decimals, 5);
        assert_eq!(metas["XYZ-BTC"].sz_decimals, 1);
        let exchange = client.exchange.read().await;
        assert_eq!(exchange.coin_to_asset["xyz:AMD"], 110000);
        assert_eq!(exchange.coin_to_asset["xyz:SMSN"], 110001);
        assert_eq!(exchange.coin_to_asset["BTC"], 0);
        drop(exchange);
        server.abort();
    }
    #[tokio::test]
    async fn entry_recovery_http_unknown_dex_index_never_advertises_ready_metadata() {
        let (url, server) = run_mock_info_server(|body| match body["type"].as_str() {
            Some("meta") if body.get("dex").is_none() => (200, serde_json::json!({"universe":[]})),
            Some("meta") => (
                200,
                serde_json::json!({"universe":[{"name":"xyz:AMD","szDecimals":6}]}),
            ),
            Some("perpDexs") => (500, serde_json::json!({"error":"unavailable"})),
            _ => panic!("unexpected fixture request"),
        })
        .await;
        let client = create_mock_client(&url).await;
        assert!(!client.get_asset_metas().await.unwrap().contains_key("AMD"));
        assert!(!client
            .exchange
            .read()
            .await
            .coin_to_asset
            .contains_key("xyz:AMD"));
        server.abort();
    }
    fn recovery_order() -> OrderIntent {
        OrderIntent {
            symbol: Symbol::new("AMD"),
            client_order_id: ClientOrderId::from_raw(23),
            is_buy: true,
            quantity: Quantity::new(1.0).unwrap(),
            price: Price::new(103.0),
            reduce_only: false,
            kind: OrderKind::Limit { tif: OrderTif::Ioc },
        }
    }
    #[tokio::test]
    async fn entry_recovery_http_presend_failure_sends_no_exchange_request() {
        let sent = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let seen = sent.clone();
        let (url, server) = run_mock_info_server(move |body| {
            if body.get("action").is_some() {
                seen.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            }
            (200, serde_json::json!({"universe":[]}))
        })
        .await;
        let client = create_mock_client(&url).await;
        let error = client.place_order(recovery_order()).await.unwrap_err();
        assert!(error.downcast_ref::<crate::OrderNotSent>().is_some());
        assert_eq!(sent.load(std::sync::atomic::Ordering::SeqCst), 0);
        server.abort();
    }
    #[tokio::test]
    async fn entry_recovery_http_response_failure_retains_unknown_send_classification() {
        let sent = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let seen = sent.clone();
        let (url, server) = run_mock_info_server(move |body| {
            assert!(body.get("action").is_some());
            seen.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            (
                500,
                serde_json::json!({"error":"after possible acceptance"}),
            )
        })
        .await;
        let client = create_mock_client(&url).await;
        client
            .exchange
            .write()
            .await
            .coin_to_asset
            .insert("xyz:AMD".into(), 110000);
        let error = client.place_order(recovery_order()).await.unwrap_err();
        assert!(error.downcast_ref::<crate::OrderNotSent>().is_none());
        assert_eq!(sent.load(std::sync::atomic::Ordering::SeqCst), 1);
        server.abort();
    }

    #[tokio::test]
    async fn entry_recovery_http_ambiguous_metadata_never_installs_an_asset_id() {
        for registry in [
            serde_json::json!([]),
            serde_json::json!([{"name":"xyz"}]),
            serde_json::json!([null,{"name":"xyz"},{"name":"xyz"}]),
        ] {
            let (url, server) = run_mock_info_server(move |body| match body["type"].as_str() {
                Some("meta") if body.get("dex").is_none() => {
                    (200, serde_json::json!({"universe":[]}))
                }
                Some("meta") => (
                    200,
                    serde_json::json!({"universe":[{"name":"xyz:AMD","szDecimals":6}]}),
                ),
                Some("perpDexs") => (200, registry.clone()),
                _ => panic!("unexpected request"),
            })
            .await;
            let client = create_mock_client(&url).await;
            assert!(!client.get_asset_metas().await.unwrap().contains_key("AMD"));
            assert!(!client
                .exchange
                .read()
                .await
                .coin_to_asset
                .contains_key("xyz:AMD"));
            server.abort();
        }
    }

    #[tokio::test]
    async fn test_mock_client_initialization_is_local_and_request_free() {
        let requests = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let seen = requests.clone();
        let (url, server) = run_mock_info_server(move |body| {
            assert_eq!(body["type"], "allMids");
            seen.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            (200, serde_json::json!({"BTC": "123.5"}))
        })
        .await;
        let client = create_mock_client(&url).await;
        assert_eq!(requests.load(std::sync::atomic::Ordering::SeqCst), 0);
        assert_eq!(client.config.custom_info_url.as_deref(), Some(url.as_str()));
        let base_url = url.strip_suffix("/info").unwrap();
        assert_eq!(client.info.http_client.base_url, base_url);
        assert_eq!(client.exchange.read().await.http_client.base_url, base_url);
        assert!(client.exchange.read().await.meta.universe.is_empty());
        assert!(client.exchange.read().await.coin_to_asset.is_empty());

        let mids = client.info.all_mids().await.unwrap();
        assert_eq!(mids.get("BTC").map(String::as_str), Some("123.5"));
        assert_eq!(requests.load(std::sync::atomic::Ordering::SeqCst), 1);
        server.abort();
    }

    async fn create_mock_client(url: &str) -> HlClient {
        let dummy_wallet: ethers_signers::LocalWallet =
            "0000000000000000000000000000000000000000000000000000000000000001"
                .parse()
                .unwrap();
        let config = HlConfig {
            agent_private_key: "0000000000000000000000000000000000000000000000000000000000000001"
                .to_string(),
            master_address: ethers_core::types::H160::from_low_u64_be(123456),
            is_testnet: true,
            vault_address: None,
            custom_info_url: Some(url.to_string()),
        };
        let (tx, _) = tokio::sync::watch::channel(Arc::new(HashMap::new()));
        let base_url = url.strip_suffix("/info").expect("mock info endpoint");
        // The SDK constructor fetches spot metadata even when perp metadata is supplied.
        // These HTTP fixtures need empty metadata and must never bootstrap against testnet.
        let mut exchange_info = hyperliquid_rust_sdk::InfoClient::new(
            None,
            Some(hyperliquid_rust_sdk::BaseUrl::Localhost),
        )
        .await
        .unwrap();
        exchange_info.http_client.base_url = base_url.to_string();
        let exchange = hyperliquid_rust_sdk::ExchangeClient {
            http_client: exchange_info.http_client,
            wallet: dummy_wallet,
            meta: hyperliquid_rust_sdk::Meta { universe: vec![] },
            vault_address: None,
            coin_to_asset: HashMap::new(),
        };

        let mut info = hyperliquid_rust_sdk::InfoClient::new(
            None,
            Some(hyperliquid_rust_sdk::BaseUrl::Localhost),
        )
        .await
        .unwrap();
        info.http_client.base_url = base_url.to_string();
        let info = Arc::new(info);

        HlClient {
            config,
            info,
            exchange: Arc::new(tokio::sync::RwLock::new(exchange)),
            http: reqwest::Client::builder()
                // Each fixture response closes its socket. Never involve a host
                // proxy or recycle an idle connection across these local requests.
                .no_proxy()
                .pool_max_idle_per_host(0)
                .timeout(Duration::from_secs(2))
                .build()
                .unwrap(),
            ws_mids: Arc::new(tokio::sync::RwLock::new(HashMap::new())),
            last_ws_ts_ms: Arc::new(std::sync::atomic::AtomicU64::new(0)),
            last_ws_xyz_ts_ms: Arc::new(std::sync::atomic::AtomicU64::new(0)),
            mids_watch_tx: tx,
            perp_dex_names: vec![],
            active_dexs: std::sync::Mutex::new(vec![]),
            last_full_dex_scan: std::sync::Mutex::new(None),
            rate_limit_cooldown_until: Arc::new(std::sync::Mutex::new(None)),
            ledger_cooldown_until: Arc::new(std::sync::Mutex::new(None)),
            position_cache: std::sync::Mutex::new(None),
            equity_cache: std::sync::Mutex::new(None),
            positions_degraded: std::sync::Mutex::new(false),
            pending_dexs: std::sync::Mutex::new(vec![]),
        }
    }

    #[tokio::test]
    async fn order_scan_stays_on_tradable_and_held_dexs_and_cancel_all_covers_every_dex() {
        let requests = Arc::new(std::sync::Mutex::new(Vec::new()));
        let captured = requests.clone();
        let (url, handle) = run_mock_info_server(move |body| {
            captured.lock().unwrap().push(body["dex"].clone());
            (200, serde_json::json!([]))
        })
        .await;
        let mut client = create_mock_client(&url).await;
        client.perp_dex_names = vec!["para".into(), "xyz".into(), "mkts".into(), "io".into()];
        client.get_open_orders().await.unwrap();
        assert_eq!(
            *requests.lock().unwrap(),
            vec![serde_json::Value::Null, serde_json::json!("xyz")],
            "flat: xyz is still scanned"
        );
        requests.lock().unwrap().clear();
        *client.active_dexs.lock().unwrap() = vec!["xyz".into(), "para".into()];
        *client.pending_dexs.lock().unwrap() = vec!["mkts".into()];
        client.get_open_orders().await.unwrap();
        assert_eq!(
            *requests.lock().unwrap(),
            vec![
                serde_json::Value::Null,
                serde_json::json!("xyz"),
                serde_json::json!("para"),
                serde_json::json!("mkts")
            ]
        );
        requests.lock().unwrap().clear();
        client.get_open_orders_all_dexs().await.unwrap();
        assert_eq!(requests.lock().unwrap().len(), 5);
        handle.abort();
    }

    #[tokio::test]
    async fn emergency_cancel_all_looks_at_every_dex() {
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let count = calls.clone();
        let (url, handle) = run_mock_info_server(move |_| {
            count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            (200, serde_json::json!([]))
        })
        .await;
        let mut client = create_mock_client(&url).await;
        client.perp_dex_names = vec!["xyz".into(), "para".into(), "mkts".into()];
        assert_eq!(client.cancel_all_orders().await.unwrap(), (0, 0));
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 4);
        handle.abort();
    }

    #[tokio::test(flavor = "multi_thread")]
    async fn a_hung_optional_dex_is_not_retried_inside_the_main_loop() {
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let count = calls.clone();
        let empty = serde_json::json!({"assetPositions":[],"crossMarginSummary":{"accountValue":"0","totalNtlPos":"0","totalRawUsd":"0","totalMarginUsed":"0"},"marginSummary":{"accountValue":"0","totalNtlPos":"0","totalRawUsd":"0","totalMarginUsed":"0"},"withdrawable":"0","crossMaintenanceMarginUsed":"0"});
        let (url, handle) = run_mock_info_server(move |body| {
            if body["dex"] == "para" {
                count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                std::thread::sleep(Duration::from_millis(2500));
            }
            (200, empty.clone())
        })
        .await;
        let mut client = create_mock_client(&url).await;
        client.perp_dex_names = vec!["xyz".into(), "para".into()];
        client.get_positions().await.unwrap();
        assert_eq!(
            calls.load(std::sync::atomic::Ordering::SeqCst),
            1,
            "one try only"
        );
        assert!(!client.positions_degraded());
        handle.abort();
    }

    #[tokio::test]
    async fn outage_on_a_dex_we_neither_trade_nor_hold_does_not_stop_entries() {
        let (url, handle) = run_mock_info_server(move |body| {
            if body["dex"] == "para" {
                (500, serde_json::json!({"error":"down"}))
            } else {
                (200, serde_json::json!({"assetPositions":[],"crossMarginSummary":{"accountValue":"0","totalNtlPos":"0","totalRawUsd":"0","totalMarginUsed":"0"},"marginSummary":{"accountValue":"0","totalNtlPos":"0","totalRawUsd":"0","totalMarginUsed":"0"},"withdrawable":"0","crossMaintenanceMarginUsed":"0"}))
            }
        })
        .await;
        let mut client = create_mock_client(&url).await;
        client.perp_dex_names = vec!["xyz".into(), "para".into()];
        client.get_positions().await.unwrap();
        assert!(!client.positions_degraded(), "para holds nothing of ours");
        assert!(client.pending_dexs.lock().unwrap().is_empty());
        handle.abort();
    }

    #[tokio::test]
    async fn outage_on_the_trading_dex_or_a_held_dex_still_degrades() {
        for (down, active) in [("xyz", vec![]), ("para", vec!["para".to_string()])] {
            let (url, handle) = run_mock_info_server(move |body| {
                if body["dex"] == down {
                    (500, serde_json::json!({"error":"down"}))
                } else {
                    (200, serde_json::json!({"assetPositions":[],"crossMarginSummary":{"accountValue":"0","totalNtlPos":"0","totalRawUsd":"0","totalMarginUsed":"0"},"marginSummary":{"accountValue":"0","totalNtlPos":"0","totalRawUsd":"0","totalMarginUsed":"0"},"withdrawable":"0","crossMaintenanceMarginUsed":"0"}))
                }
            })
            .await;
            let mut client = create_mock_client(&url).await;
            client.perp_dex_names = vec!["xyz".into(), "para".into()];
            *client.active_dexs.lock().unwrap() = active;
            client.get_positions().await.unwrap();
            assert!(client.positions_degraded(), "{down} must degrade");
            handle.abort();
        }
    }

    #[test]
    fn agent_expiry_is_read_for_this_wallet_only() {
        let agents = serde_json::json!([
            {"name": "old", "address": "0xAAA", "validUntil": 1},
            {"name": "new xnlh", "address": "0xBbB", "validUntil": 1805000000000i64},
            {"name": "broken", "address": "0xCCC"},
        ]);
        assert_eq!(agent_valid_until_ms(&agents, "0xbbb"), Some(1805000000000));
        assert_eq!(agent_valid_until_ms(&agents, "0xddd"), None);
        assert_eq!(agent_valid_until_ms(&agents, "0xccc"), None);
        assert_eq!(
            agent_valid_until_ms(&serde_json::json!({"error": 1}), "0xbbb"),
            None
        );
    }

    #[test]
    fn stopped_ws_channel_is_left_out_of_current_prices() {
        let price = |v| Price::new(v).unwrap();
        let main = HashMap::from([("BTC".to_string(), price(1.0))]);
        let xyz = HashMap::from([("ARM".to_string(), price(2.0))]);
        let now = 100_000;
        let both = merge_fresh_mids((&main, now - 4_999), (&xyz, now), now);
        assert_eq!(both.len(), 2);
        let main_only = merge_fresh_mids((&main, now), (&xyz, now - 5_000), now);
        assert!(main_only.contains_key("BTC") && !main_only.contains_key("ARM"));
        let xyz_only = merge_fresh_mids((&main, 0), (&xyz, now), now);
        assert!(xyz_only.contains_key("ARM") && !xyz_only.contains_key("BTC"));
    }

    #[tokio::test]
    async fn one_stale_ws_channel_sends_mid_lookup_to_rest() {
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let count = calls.clone();
        let (url, handle) = run_mock_info_server(move |body| {
            count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            if body["dex"] == "xyz" {
                (200, serde_json::json!({"xyz:ARM": "90"}))
            } else {
                (200, serde_json::json!({"BTC": "1"}))
            }
        })
        .await;
        let client = create_mock_client(&url).await;
        let now = Utc::now().timestamp_millis() as u64;
        client
            .ws_mids
            .write()
            .await
            .insert("ARM".to_string(), Price::new(100.0).unwrap());
        let order = std::sync::atomic::Ordering::Relaxed;
        client.last_ws_ts_ms.store(now, order);
        client.last_ws_xyz_ts_ms.store(now, order);
        assert_eq!(client.get_all_mids().await.unwrap()["ARM"].as_f64(), 100.0);
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 0);
        client.last_ws_xyz_ts_ms.store(now - 6_000, order);
        assert_eq!(client.get_all_mids().await.unwrap()["ARM"].as_f64(), 90.0);
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 2);
        handle.abort();
    }

    #[tokio::test]
    async fn cooldown_without_cached_positions_is_an_error_not_a_flat_book() {
        let (url, handle) = run_mock_info_server(move |_| (200, serde_json::json!({}))).await;
        let client = create_mock_client(&url).await;
        *client.rate_limit_cooldown_until.lock().unwrap() =
            Some(std::time::Instant::now() + Duration::from_secs(5));
        let error = client.get_positions().await.unwrap_err();
        assert!(is_rate_limited(&error));
        assert!(*client.positions_degraded.lock().unwrap());
        handle.abort();
    }

    #[tokio::test]
    async fn ledger_429_backs_off_the_collector_and_leaves_protection_queries_alone() {
        use crate::models::*;
        let (url, handle) = run_mock_info_server(move |body| {
            if body["type"] == "userAbstraction" {
                (200, serde_json::json!("unifiedAccount"))
            } else if body["type"] == "frontendOpenOrders" {
                (200, serde_json::json!([]))
            } else {
                (429, serde_json::json!({"error":"rate limited"}))
            }
        })
        .await;
        let client = create_mock_client(&url).await;
        let context = client.readonly_ledger_context().unwrap();
        let cancel = Arc::new(std::sync::atomic::AtomicBool::new(false));
        let http = reqwest::Client::builder().no_proxy().build().unwrap();
        let _ = context
            .collect(
                &http,
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 100,
                    end_ms: 1000,
                },
                cancel,
            )
            .await;
        assert!(
            client.ledger_cooldown_until.lock().unwrap().is_some(),
            "the collector must remember its own 429"
        );
        assert!(client.rate_limit_cooldown_until.lock().unwrap().is_none());
        client.get_open_orders().await.unwrap();
        handle.abort();
    }

    #[tokio::test]
    async fn live_stop_open_orders_429_stops_remaining_dexs_and_obeys_cooldown() {
        let requests = Arc::new(std::sync::Mutex::new(Vec::new()));
        let captured = requests.clone();
        let (url, handle) = run_mock_info_server(move |body| {
            captured.lock().unwrap().push(body.clone());
            if body.get("dex").is_some() {
                (429, serde_json::json!({"error":"rate limited"}))
            } else {
                (200, serde_json::json!([]))
            }
        })
        .await;
        let mut client = create_mock_client(&url).await;
        client.perp_dex_names = vec!["xyz".into(), "para".into(), "mkts".into(), "io".into()];
        let error = client.get_open_orders().await.unwrap_err();
        assert!(is_rate_limited(&error));
        {
            let sent = requests.lock().unwrap();
            assert_eq!(sent.len(), 2, "must stop before the remaining DEXs");
            assert_eq!(sent[1]["dex"], "xyz");
        }
        assert!(is_rate_limited(
            &client.get_open_orders().await.unwrap_err()
        ));
        assert_eq!(
            requests.lock().unwrap().len(),
            2,
            "cooldown must not issue another HTTP request"
        );
        handle.abort();
    }
    fn live_stop_wire_fixture(
        buy: bool,
    ) -> (serde_json::Value, Vec<HlFill>, OrderQueryExpectation) {
        let cloid = "0x9ca7307915f90f236ac276274aa6f097";
        let raw = serde_json::json!({
            "status":"order","order":{"status":"filled","statusTimestamp":1793294076819_i64,"order":{
                "coin":"xyz:NBIS","side":if buy {"B"} else {"A"},
                "limitPx":"156.34","sz":"0.0","origSz":"1.76","oid":589573406560_u64,
                "timestamp":1793294076819_i64,"triggerCondition":"Triggered","isTrigger":false,
                "triggerPx":"0.0","reduceOnly":true,"orderType":"Stop Market","cloid":cloid
            }}
        });
        let fills = vec![(0.35, 1), (1.41, 2)]
            .into_iter()
            .map(|(sz, tid)| HlFill {
                symbol: Symbol::new("NBIS"),
                side: if buy { "buy" } else { "sell" }.into(),
                px: 173.61,
                sz,
                time_ms: 1793294076819,
                fee: 0.01,
                closed_pnl: -1.0,
                dir: if buy { "Close Short" } else { "Close Long" }.into(),
                oid: 589573406560,
                tid,
                cloid: Some(cloid.into()),
            })
            .collect();
        (
            raw,
            fills,
            OrderQueryExpectation {
                purpose: OrderQueryPurpose::ReduceOnly,
                direction: Some(if buy { 1 } else { -1 }),
                target_qty: Some(1.76),
                since_ms: Some(1793289601630),
            },
        )
    }

    #[test]
    fn live_stop_wire_purpose_and_execution_guards() {
        for buy in [true, false] {
            let (raw, fills, exp) = live_stop_wire_fixture(buy);
            let check =
                |raw: &serde_json::Value, fills: &[HlFill], exp: Option<&OrderQueryExpectation>| {
                    parse_order_status_and_fills(
                        raw,
                        fills,
                        &Symbol::new("NBIS"),
                        "0x9ca7307915f90f236ac276274aa6f097",
                        exp,
                    )
                    .unwrap()
                };
            let mut duplicated = fills.clone();
            duplicated.push(fills[0].clone());
            match check(&raw, &duplicated, Some(&exp)) {
                OrderStatusQuery::Filled { oid, fills } => {
                    assert_eq!(oid, 589573406560);
                    assert!((fills.total_sz - 1.76).abs() < 1e-9);
                    assert!((fills.avg_px - 173.61).abs() < 1e-9, "must not use limitPx");
                    assert_eq!(fills.fill_count, 2);
                    assert_eq!(fills.last_fill_time_ms, Some(1793294076819));
                }
                other => panic!("triggered stop rejected: {other:?}"),
            }
            assert!(matches!(
                check(&raw, &fills, None),
                OrderStatusQuery::Unknown { .. }
            ));
            let mut entry = exp;
            entry.purpose = OrderQueryPurpose::Entry;
            assert!(matches!(
                check(&raw, &fills, Some(&entry)),
                OrderStatusQuery::Unknown { .. }
            ));
            for (field, value) in [
                ("reduceOnly", serde_json::json!(false)),
                ("reduceOnly", serde_json::json!("true")),
                ("reduceOnly", serde_json::Value::Null),
                ("coin", serde_json::json!("xyz:AMD")),
                (
                    "cloid",
                    serde_json::json!("0x11111111111111111111111111111111"),
                ),
                ("side", serde_json::json!(if buy { "A" } else { "B" })),
                ("origSz", serde_json::json!("2")),
                ("oid", serde_json::json!(123)),
            ] {
                let mut bad = raw.clone();
                bad["order"]["order"][field] = value;
                assert!(
                    matches!(
                        check(&bad, &fills, Some(&exp)),
                        OrderStatusQuery::Unknown { .. }
                    ),
                    "{field}"
                );
            }
            let mut missing = raw.clone();
            missing["order"]["order"]
                .as_object_mut()
                .unwrap()
                .remove("reduceOnly");
            assert!(matches!(
                check(&missing, &fills, Some(&exp)),
                OrderStatusQuery::Unknown { .. }
            ));
            assert!(matches!(
                check(&raw, &fills[..1], Some(&exp)),
                OrderStatusQuery::Unknown { .. }
            ));
            let legacy: OrderQueryExpectation =
                serde_json::from_value(serde_json::json!({"direction":1})).unwrap();
            assert_eq!(legacy.purpose, OrderQueryPurpose::Entry);
        }
    }

    #[tokio::test]
    async fn live_stop_wire_real_http_query() {
        let (raw, fills, exp) = live_stop_wire_fixture(false);
        let wire_fills: Vec<_> = fills
            .iter()
            .map(|f| {
                serde_json::json!({
                    "coin":"xyz:NBIS","side":"A","px":f.px.to_string(),"sz":f.sz.to_string(),
                    "time":f.time_ms,"fee":f.fee.to_string(),"closedPnl":f.closed_pnl.to_string(),
                    "dir":f.dir,"oid":f.oid,"tid":f.tid,"cloid":f.cloid
                })
            })
            .collect();
        let requests = Arc::new(std::sync::Mutex::new(Vec::new()));
        let recorded = requests.clone();
        let (url, handle) = run_mock_info_server(move |body| {
            recorded.lock().unwrap().push(body.clone());
            match body["type"].as_str().unwrap() {
                "orderStatus" => (200, raw.clone()),
                "userFillsByTime" => (200, serde_json::json!(wire_fills)),
                other => panic!("unexpected HTTP request {other}"),
            }
        })
        .await;
        let client = create_mock_client(&url).await;
        let result = client
            .query_order_by_cloid(
                &Symbol::new("NBIS"),
                ClientOrderId::from_hex("0x9ca7307915f90f236ac276274aa6f097").unwrap(),
                Some(exp),
            )
            .await
            .unwrap();
        match result {
            OrderStatusQuery::Filled { fills, .. } => {
                assert!((fills.avg_px - 173.61).abs() < 1e-9);
                assert!((fills.total_sz - 1.76).abs() < 1e-9);
            }
            other => panic!("HTTP stop recovery failed: {other:?}"),
        }
        let sent = requests.lock().unwrap();
        assert_eq!(sent.len(), 2);
        assert_eq!(sent[0]["type"], "orderStatus");
        assert_eq!(sent[1]["startTime"], 1793289601630_i64);
        handle.abort();
    }

    #[tokio::test]
    async fn test_d3_pagination_overlapping_boundary_success() {
        // 模拟第 1 页 2000 条 (tid 1..=2000)，最大时间戳 1000ms (且 1000ms 有多条)
        // 第 2 页按 startTime: 1000 请求，返回重叠的 1000ms 条目 (tid 2000) 与新条目 (tid 2001..=2005)
        let (url, _handle) = run_mock_info_server(|body| {
            let req_type = body.get("type").and_then(|v| v.as_str()).unwrap_or("");
            if req_type == "userFillsByTime" {
                let start_time = body.get("startTime").and_then(|v| v.as_i64()).unwrap_or(0);
                if start_time == 100 {
                    let mut items = Vec::new();
                    for i in 1..=1999 {
                        items.push(serde_json::json!({
                            "coin": "xyz:SNDK", "side": "B", "px": "100.0", "sz": "1.0",
                            "time": 500, "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                            "oid": 100, "tid": i, "cloid": null
                        }));
                    }
                    // 第 2000 条时间为 1000
                    items.push(serde_json::json!({
                        "coin": "xyz:SNDK", "side": "B", "px": "100.0", "sz": "1.0",
                        "time": 1000, "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                        "oid": 100, "tid": 2000, "cloid": null
                    }));
                    (200, serde_json::Value::Array(items))
                } else if start_time == 1000 {
                    // 第 2 页重叠返回 tid 2000，以及 5 条新条目
                    let mut items = Vec::new();
                    items.push(serde_json::json!({
                        "coin": "xyz:SNDK", "side": "B", "px": "100.0", "sz": "1.0",
                        "time": 1000, "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                        "oid": 100, "tid": 2000, "cloid": null
                    }));
                    for i in 2001..=2005 {
                        items.push(serde_json::json!({
                            "coin": "xyz:SNDK", "side": "B", "px": "100.0", "sz": "1.0",
                            "time": 1000 + (i - 2000), "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                            "oid": 100, "tid": i, "cloid": null
                        }));
                    }
                    (200, serde_json::Value::Array(items))
                } else {
                    (200, serde_json::json!([]))
                }
            } else {
                (200, serde_json::json!([]))
            }
        }).await;

        let client = create_mock_client(&url).await;
        let fills = client.get_my_trades(Some(100)).await.unwrap();
        // 总数应为 2000 (第一页) + 5 (第二页新增，重复的 2000 已去重) = 2005
        assert_eq!(
            fills.len(),
            2005,
            "重叠分页抓取并去重后总条目数必须严格为 2005"
        );
    }

    #[tokio::test]
    async fn test_d3_pagination_saturated_without_progress_fails() {
        // 模拟第 1 页 2000 条全部为 1000ms；第 2 页重叠请求后依然返回相同的 2000 条 (无新进展)
        let (url, _handle) = run_mock_info_server(|body| {
            let start_time = body.get("startTime").and_then(|v| v.as_i64()).unwrap_or(0);
            let mut items = Vec::new();
            for i in 1..=2000 {
                items.push(serde_json::json!({
                    "coin": "xyz:SNDK", "side": "B", "px": "100.0", "sz": "1.0",
                    "time": 1000, "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                    "oid": 100, "tid": i, "cloid": null
                }));
            }
            if start_time == 500 || start_time == 1000 {
                (200, serde_json::Value::Array(items))
            } else {
                (200, serde_json::json!([]))
            }
        })
        .await;

        let client = create_mock_client(&url).await;
        let res = client.get_my_trades(Some(500)).await;
        assert!(res.is_err(), "同毫秒饱和无进展必须报错拦截");
        let err_msg = res.unwrap_err().to_string();
        assert!(
            err_msg.contains("saturated on timestamp"),
            "错误必须明确指明同毫秒饱和: {}",
            err_msg
        );
    }

    #[tokio::test]
    async fn test_d3_pagination_exhausted_max_pages_fails() {
        // 模拟连续 5 页全部返回满额 2000 条，每页时间戳推进，但达到第 5 页仍满额 (窗口被截断)
        let (url, _handle) = run_mock_info_server(|body| {
            let start_time = body.get("startTime").and_then(|v| v.as_i64()).unwrap_or(0);
            let mut items = Vec::new();
            for i in 1..=2000 {
                items.push(serde_json::json!({
                    "coin": "xyz:SNDK", "side": "B", "px": "100.0", "sz": "1.0",
                    "time": start_time + i, "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                    "oid": 100, "tid": (start_time * 10000) + i, "cloid": null
                }));
            }
            (200, serde_json::Value::Array(items))
        })
        .await;

        let client = create_mock_client(&url).await;
        let res = client.get_my_trades(Some(100)).await;
        assert!(res.is_err(), "预算耗尽窗口截断必须报错拦截");
        let err_msg = res.unwrap_err().to_string();
        assert!(
            err_msg.contains("window truncated"),
            "错误必须指明窗口截断: {}",
            err_msg
        );
    }

    #[tokio::test]
    async fn test_d3_corrupted_fill_fails() {
        // 模拟返回损坏条目 (非法 side)
        let (url, _handle) = run_mock_info_server(|_| {
            let items = vec![serde_json::json!({
                "coin": "xyz:SNDK", "side": "INVALID_SIDE", "px": "100.0", "sz": "1.0",
                "time": 1000, "fee": "0.01", "closedPnl": "0.0", "dir": "Open Long",
                "oid": 100, "tid": 1, "cloid": null
            })];
            (200, serde_json::Value::Array(items))
        })
        .await;

        let client = create_mock_client(&url).await;
        let res = client.get_my_trades(Some(100)).await;
        assert!(res.is_err(), "损坏成交记录必须报错拦截");
        let err_msg = res.unwrap_err().to_string();
        assert!(
            err_msg.contains("corrupted fill record"),
            "错误必须指明条目损坏: {}",
            err_msg
        );
    }

    #[tokio::test]
    async fn test_d3_http_429_fails_and_short_circuits() {
        // 模拟 HTTP 429
        let (url, _handle) =
            run_mock_info_server(|_| (429, serde_json::json!({"error": "Too Many Requests"})))
                .await;

        let client = create_mock_client(&url).await;
        let res = client.get_my_trades(Some(100)).await;
        assert!(res.is_err(), "HTTP 429 必须报错拦截");
        let err_msg = res.unwrap_err().to_string();
        assert!(
            err_msg.contains("429 Rate Limited"),
            "错误必须指明 429 Rate Limited: {}",
            err_msg
        );
    }

    #[tokio::test]
    async fn codex_signed_fill_values_must_survive_http_parsing() {
        let (url, handle) = run_mock_info_server(|_| {
            (
                200,
                serde_json::json!([{
                    "coin": "xyz:SNDK", "side": "A", "px": "100", "sz": "1", "time": 1000,
                    "fee": "-0.01", "closedPnl": "-12.5", "dir": "Close Long", "oid": 123, "tid": 42
                }]),
            )
        })
        .await;
        let client = create_mock_client(&url).await;
        let fills = client.get_my_trades(Some(100)).await.unwrap();
        handle.abort();
        assert_eq!(fills.len(), 1);
        assert_eq!(
            (fills[0].closed_pnl, fills[0].fee),
            (-12.5, -0.01),
            "legal signed fill values were silently replaced"
        );
    }

    #[tokio::test]
    async fn test_e1_signed_fill_values_matrix() {
        // 参数化测试：正数、零、负数以及缺省/null 字段
        let test_cases = vec![
            // (fee_str, pnl_str, expected_fee, expected_pnl)
            (Some("-0.01"), Some("-12.5"), -0.01, -12.5),
            (Some("0.05"), Some("25.75"), 0.05, 25.75),
            (Some("0.0"), Some("0.0"), 0.0, 0.0),
            (Some(""), Some(""), 0.0, 0.0),
            (None, None, 0.0, 0.0),
        ];

        for (fee_opt, pnl_opt, exp_fee, exp_pnl) in test_cases {
            let mut item = serde_json::json!({
                "coin": "xyz:SNDK",
                "side": "A",
                "px": "100.0",
                "sz": "1.0",
                "time": 1000,
                "dir": "Close Long",
                "oid": 123,
                "tid": 42
            });
            if let Some(f) = fee_opt {
                item["fee"] = serde_json::Value::String(f.to_string());
            }
            if let Some(p) = pnl_opt {
                item["closedPnl"] = serde_json::Value::String(p.to_string());
            }

            let (url, handle) =
                run_mock_info_server(move |_| (200, serde_json::Value::Array(vec![item.clone()])))
                    .await;

            let client = create_mock_client(&url).await;
            let fills = client.get_my_trades(Some(100)).await.unwrap();
            handle.abort();
            assert_eq!(fills.len(), 1);
            assert!(
                (fills[0].fee - exp_fee).abs() < 1e-9,
                "fee mismatch for {:?}: got {}, expected {}",
                fee_opt,
                fills[0].fee,
                exp_fee
            );
            assert!(
                (fills[0].closed_pnl - exp_pnl).abs() < 1e-9,
                "closed_pnl mismatch for {:?}: got {}, expected {}",
                pnl_opt,
                fills[0].closed_pnl,
                exp_pnl
            );
        }
    }

    #[tokio::test]
    async fn test_e1_invalid_fill_values_rejected() {
        // 参数化测试：非法字段必须报错拦截，禁止静默伪造默认值
        let invalid_cases = vec![
            ("fee", "not_a_number"),
            ("fee", "NaN"),
            ("fee", "Infinity"),
            ("closedPnl", "corrupted"),
            ("closedPnl", "NaN"),
            ("closedPnl", "-Infinity"),
            ("px", "0"),
            ("px", "-100"),
            ("px", "NaN"),
            ("sz", "0"),
            ("sz", "-1"),
            ("sz", "Infinity"),
        ];

        for (field, val) in invalid_cases {
            let mut item = serde_json::json!({
                "coin": "xyz:SNDK",
                "side": "B",
                "px": "100.0",
                "sz": "1.0",
                "time": 1000,
                "fee": "0.01",
                "closedPnl": "0.0",
                "dir": "Open Long",
                "oid": 123,
                "tid": 42
            });
            item[field] = serde_json::Value::String(val.to_string());

            let (url, handle) =
                run_mock_info_server(move |_| (200, serde_json::Value::Array(vec![item.clone()])))
                    .await;

            let client = create_mock_client(&url).await;
            let res = client.get_my_trades(Some(100)).await;
            handle.abort();
            assert!(
                res.is_err(),
                "invalid value '{}' for field '{}' must be rejected",
                val,
                field
            );
            let err_msg = res.unwrap_err().to_string();
            assert!(
                err_msg.contains("corrupted fill record"),
                "error must mention corrupted fill record for {}='{}': {}",
                field,
                val,
                err_msg
            );
        }
    }

    fn ledger_fill(tid: u64, time: i64) -> serde_json::Value {
        serde_json::json!({"coin":"xyz:SMSN", "side":"B", "px":"100.00", "sz":"2.0",
            "oid":100, "tid":tid, "time":time, "fee":"-0.025", "feeToken":"USDC",
            "builderFee":"0.010", "closedPnl":"0"})
    }

    #[tokio::test]
    async fn ledger_real_http_fee_text_mode_and_namespaces() {
        let (url, server) = run_mock_info_server(|body| {
            assert_eq!(body["user"], "0x000000000000000000000000000000000001e240");
            if body["type"] == "userAbstraction" {
                return (200, serde_json::json!("unifiedAccount"));
            }
            assert_eq!(body["type"], "userFillsByTime");
            assert_eq!(body["startTime"], 100);
            assert_eq!(body["endTime"], 1000);
            (200, serde_json::json!([ledger_fill(1, 500)]))
        })
        .await;
        let client = create_mock_client(&url).await;
        let batch = crate::broker::Broker::get_account_evidence(
            &client,
            crate::models::LedgerSource::FillFees,
            crate::models::LedgerWindow {
                start_ms: 100,
                end_ms: 1000,
            },
        )
        .await
        .unwrap();
        assert!(batch.cursor_eligible());
        assert_eq!(batch.records.len(), 1);
        assert_eq!(batch.records[0].amount.as_ref().unwrap().raw(), "-0.025");
        assert_eq!(batch.records[0].coin.as_deref(), Some("xyz:SMSN"));
        assert_eq!(batch.records[0].raw["builderFee"], "0.010");
        batch.validate().unwrap();
        server.abort();
    }

    #[tokio::test]
    async fn ledger_mode_and_429_never_become_empty_success() {
        use crate::models::*;
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let seen = calls.clone();
        let (url, server) = run_mock_info_server(move |body| {
            seen.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            if body["type"] == "userAbstraction" {
                return (200, serde_json::json!("unifiedAccount"));
            }
            (429, serde_json::json!({"error":"limited"}))
        })
        .await;
        let client = create_mock_client(&url).await;
        let batch = client
            .get_account_evidence(
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 0,
                    end_ms: 1000,
                },
            )
            .await
            .unwrap();
        assert_eq!(batch.failure, Some(LedgerFetchFailure::Http(429)));
        assert!(!batch.cursor_eligible());
        assert!(client
            .get_account_evidence(
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 0,
                    end_ms: 1000
                }
            )
            .await
            .is_err());
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 2);
        server.abort();
        for mode in [
            serde_json::json!("default"),
            serde_json::json!("new-mode"),
            serde_json::Value::Null,
        ] {
            let (url, server) = run_mock_info_server(move |body| {
                assert_eq!(body["type"], "userAbstraction");
                (200, mode.clone())
            })
            .await;
            let client = create_mock_client(&url).await;
            let batch = client
                .get_account_evidence(
                    LedgerSource::NonFunding,
                    LedgerWindow {
                        start_ms: 0,
                        end_ms: 1000,
                    },
                )
                .await
                .unwrap();
            assert!(batch.issues.contains(&LedgerIssue::UnsupportedMode));
            assert!(batch.pages.is_empty());
            assert!(!batch.cursor_eligible());
            server.abort();
        }
        assert!(crate::broker::Broker::get_account_evidence(
            &crate::broker::NullBroker,
            LedgerSource::Funding,
            LedgerWindow {
                start_ms: 0,
                end_ms: 1000
            }
        )
        .await
        .is_err());
    }

    #[tokio::test]
    async fn ledger_overlap_and_saturation_use_actual_http_reader() {
        use crate::models::*;
        let (url, server) = run_mock_info_server(|body| {
            if body["type"] == "userAbstraction" {
                return (200, serde_json::json!("unifiedAccount"));
            }
            if body["startTime"] == 100 {
                let mut fills: Vec<_> = (1..=1999).map(|i| ledger_fill(i, 500)).collect();
                fills.push(ledger_fill(2000, 600));
                (200, serde_json::json!(fills))
            } else {
                assert_eq!(body["startTime"], 600);
                (
                    200,
                    serde_json::json!([ledger_fill(2000, 600), ledger_fill(2001, 600)]),
                )
            }
        })
        .await;
        let client = create_mock_client(&url).await;
        let batch = client
            .get_account_evidence(
                LedgerSource::FillFees,
                LedgerWindow {
                    start_ms: 100,
                    end_ms: 1000,
                },
            )
            .await
            .unwrap();
        assert_eq!(batch.pages.len(), 2, "{batch:?}");
        assert_eq!(batch.records.len(), 2001);
        assert!(batch.cursor_eligible());
        server.abort();
        let (url,server)=run_mock_info_server(|body| {
            if body["type"]=="userAbstraction" {return (200,serde_json::json!("unifiedAccount"));}
            (200,serde_json::json!((1..=500).map(|i|serde_json::json!({"time":100,"hash":format!("h{i}"),
                "delta":{"type":"funding","coin":"xyz:SMSN","usdc":"-0.1","szi":"2","fundingRate":"0.001"}})).collect::<Vec<_>>()))
        }).await;
        let client = create_mock_client(&url).await;
        let batch = client
            .get_account_evidence(
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 100,
                    end_ms: 1000,
                },
            )
            .await
            .unwrap();
        assert_eq!(batch.pages.len(), 1);
        assert!(!batch.cursor_eligible());
        assert!(matches!(batch.traversal, LedgerTraversal::Incomplete(_)));
        assert_eq!(batch.records[0].coin.as_deref(), Some("xyz:SMSN"));
        server.abort();
    }

    #[tokio::test]
    async fn ledger_partial_429_preserves_prior_page_and_has_no_retry() {
        use crate::models::*;
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let seen = calls.clone();
        let (url, server) = run_mock_info_server(move |body| {
            seen.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            if body["type"] == "userAbstraction" {
                return (200, serde_json::json!("unifiedAccount"));
            }
            if body["startTime"] == 100 {
                (
                    200,
                    serde_json::json!((1..=2000).map(|i| ledger_fill(i, 500)).collect::<Vec<_>>()),
                )
            } else {
                (429, serde_json::json!({"error":"rate limited"}))
            }
        })
        .await;
        let client = create_mock_client(&url).await;
        let b = client
            .get_account_evidence(
                LedgerSource::FillFees,
                LedgerWindow {
                    start_ms: 100,
                    end_ms: 1000,
                },
            )
            .await
            .unwrap();
        assert_eq!(b.pages.len(), 1, "{b:?}");
        assert_eq!(b.records.len(), 2000);
        assert_eq!(b.failure, Some(LedgerFetchFailure::Http(429)));
        assert!(!b.cursor_eligible());
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 3);
        server.abort();
    }

    #[tokio::test]
    async fn ledger_funding_nonfunding_and_unavailable_http_contracts() {
        use crate::models::*;
        for source in [LedgerSource::Funding, LedgerSource::NonFunding] {
            let (url,server)=run_mock_info_server(move |body| {
                if body["type"]=="userAbstraction" {return (200,serde_json::json!("unifiedAccount"));}
                assert_eq!(body["type"],source.endpoint_type());
                assert!(body.get("aggregateByTime").is_none());
                let delta=if source==LedgerSource::Funding {
                    serde_json::json!({"type":"funding","coin":"io:SMSN","usdc":"-1.2","szi":"-2.0","fundingRate":"0.00001"})
                } else {serde_json::json!({"type":"withdraw","usdc":"50","fee":"1"})};
                (200,serde_json::json!([{"time":500,"hash":"h","delta":delta}]))
            }).await;
            let client = create_mock_client(&url).await;
            let b = client
                .get_account_evidence(
                    source,
                    LedgerWindow {
                        start_ms: 100,
                        end_ms: 1000,
                    },
                )
                .await
                .unwrap();
            assert_eq!(b.records.len(), 1, "{b:?}");
            assert_eq!(b.traversal, LedgerTraversal::QueryComplete);
            assert!(!b.cursor_eligible());
            assert!(b.issues.contains(&LedgerIssue::UnprovenIdentity));
            server.abort();
        }
        let (url, server) = run_mock_info_server(|body| {
            if body["type"] == "userAbstraction" {
                return (200, serde_json::json!("unifiedAccount"));
            }
            (500, serde_json::json!({"error":"unavailable"}))
        })
        .await;
        let client = create_mock_client(&url).await;
        let b = client
            .get_account_evidence(
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 100,
                    end_ms: 1000,
                },
            )
            .await
            .unwrap();
        assert_eq!(b.failure, Some(LedgerFetchFailure::Http(500)));
        assert!(!b.cursor_eligible());
        let mut vault = create_mock_client(&url).await;
        vault.config.vault_address = Some(ethers_core::types::H160::from_low_u64_be(1));
        assert!(vault
            .get_account_evidence(
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 100,
                    end_ms: 1000
                }
            )
            .await
            .is_err());
        server.abort();
    }
    #[tokio::test]
    async fn collector_http_page_boundary_observes_new_shared_cooldown_and_keeps_prior_page() {
        use crate::models::*;
        let cooldown = Arc::new(std::sync::Mutex::new(None));
        let changed = cooldown.clone();
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let count = calls.clone();
        let (url,server)=run_mock_info_server(move |body| {
            count.fetch_add(1,std::sync::atomic::Ordering::SeqCst);
            if body["type"]=="userAbstraction" {return (200,serde_json::json!("unifiedAccount"));}
            *changed.lock().unwrap()=Some(std::time::Instant::now()+Duration::from_secs(60));
            let rows:Vec<_>=(1..=500).map(|i|serde_json::json!({"time":i,"hash":format!("h{i}"),"delta":{"type":"funding","coin":"xyz:SMSN","usdc":"0.01","szi":"1","fundingRate":"0.001"}})).collect();
            (200,serde_json::json!(rows))
        }).await;
        let context = ReadonlyLedgerContext::new(
            &url,
            "testnet",
            "0x0000000000000000000000000000000000000001",
            cooldown,
        )
        .unwrap();
        let b = context
            .collect(
                &reqwest::Client::builder().no_proxy().build().unwrap(),
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 0,
                    end_ms: 1000,
                },
                Arc::new(std::sync::atomic::AtomicBool::new(false)),
            )
            .await
            .unwrap();
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 2);
        assert_eq!(b.pages.len(), 1);
        assert_eq!(b.records.len(), 500);
        assert!(matches!(b.failure, Some(LedgerFetchFailure::Request(_))));
        assert!(!b.cursor_eligible());
        server.abort();
    }
    #[tokio::test]
    async fn collector_http_pre_cancel_and_exhausted_budget_send_no_extra_requests() {
        use crate::models::*;
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let count = calls.clone();
        let (url, server) = run_mock_info_server(move |_| {
            count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            (200, serde_json::json!("unifiedAccount"))
        })
        .await;
        let cooldown = Arc::new(std::sync::Mutex::new(None));
        let ctx = ReadonlyLedgerContext::new(
            &url,
            "testnet",
            "0x0000000000000000000000000000000000000001",
            cooldown.clone(),
        )
        .unwrap();
        let http = reqwest::Client::builder().no_proxy().build().unwrap();
        assert!(ctx
            .collect(
                &http,
                LedgerSource::Funding,
                LedgerWindow {
                    start_ms: 0,
                    end_ms: 1000
                },
                Arc::new(std::sync::atomic::AtomicBool::new(true))
            )
            .await
            .is_err());
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 0);
        let mut control = LedgerReadControl {
            cooldown,
            cancel: Arc::new(std::sync::atomic::AtomicBool::new(false)),
            deadline: std::time::Instant::now() + Duration::from_secs(10),
            remaining: 1,
            response_limit_bytes: 8 * 1024 * 1024,
        };
        let b = read_account_evidence_controlled(
            &http,
            &url,
            "testnet",
            &ctx.scope().account,
            LedgerSource::Funding,
            LedgerWindow {
                start_ms: 0,
                end_ms: 1000,
            },
            Some(&mut control),
        )
        .await
        .unwrap();
        assert_eq!(calls.load(std::sync::atomic::Ordering::SeqCst), 1);
        assert!(b.pages.is_empty());
        assert!(!b.cursor_eligible());
        server.abort();
    }
    #[tokio::test]
    async fn collector_background_response_budget_does_not_change_manual_api_limit() {
        use crate::models::*;
        let (url, server) = run_mock_info_server(|body| {
            if body["type"] == "userAbstraction" {
                return (200, serde_json::json!("unifiedAccount"));
            }
            (200, serde_json::json!("x".repeat(1024 * 1024 + 1)))
        })
        .await;
        let ctx = ReadonlyLedgerContext::new(
            &url,
            "testnet",
            "0x0000000000000000000000000000000000000001",
            Arc::new(std::sync::Mutex::new(None)),
        )
        .unwrap();
        let http = reqwest::Client::builder().no_proxy().build().unwrap();
        let window = LedgerWindow {
            start_ms: 0,
            end_ms: 1000,
        };
        let b = ctx
            .collect_background(
                &http,
                LedgerSource::Funding,
                window.clone(),
                Arc::new(std::sync::atomic::AtomicBool::new(false)),
            )
            .await
            .unwrap();
        assert!(
            matches!(&b.failure,Some(LedgerFetchFailure::Request(message)) if message.contains("exceeds 1048576 bytes"))
        );
        assert!(b.pages.is_empty());
        assert!(!b.cursor_eligible());
        let manual = ctx
            .collect(
                &http,
                LedgerSource::Funding,
                window,
                Arc::new(std::sync::atomic::AtomicBool::new(false)),
            )
            .await
            .unwrap();
        assert!(manual.failure.is_none());
        assert_eq!(manual.pages.len(), 1);
        server.abort();
    }
    #[test]
    fn test_manual_close_documented_cancel_statuses_are_terminal_not_fills() {
        let statuses = [
            "canceled",
            "marginCanceled",
            "vaultWithdrawalCanceled",
            "openInterestCapCanceled",
            "selfTradeCanceled",
            "reduceOnlyCanceled",
            "siblingFilledCanceled",
            "delistedCanceled",
            "liquidatedCanceled",
            "scheduledCancel",
        ];
        for buy in [true, false] {
            for status in statuses {
                for remaining in ["1.76", "0.0"] {
                    let (mut raw, _, expected) = live_stop_wire_fixture(buy);
                    raw["order"]["status"] = serde_json::json!(status);
                    raw["order"]["order"]["sz"] = serde_json::json!(remaining);
                    let parsed = parse_order_status_and_fills(
                        &raw,
                        &[],
                        &Symbol::new("NBIS"),
                        "0x9ca7307915f90f236ac276274aa6f097",
                        Some(&expected),
                    )
                    .unwrap();
                    assert!(
                        matches!(parsed, OrderStatusQuery::Cancelled { fills: None, .. }),
                        "{status} remaining={remaining}: {parsed:?}"
                    );
                }
            }
        }
    }

    #[test]
    fn test_documented_reject_statuses_are_terminal_not_fills() {
        // Hyperliquid info endpoint: every *Rejected status means rejected at placement.
        let statuses = [
            "rejected",
            "tickRejected",
            "minTradeNtlRejected",
            "perpMarginRejected",
            "reduceOnlyRejected",
            "badAloPxRejected",
            "iocCancelRejected",
            "badTriggerPxRejected",
            "marketOrderNoLiquidityRejected",
            "positionIncreaseAtOpenInterestCapRejected",
            "positionFlipAtOpenInterestCapRejected",
            "tooAggressiveAtOpenInterestCapRejected",
            "openInterestIncreaseRejected",
            "insufficientSpotBalanceRejected",
            "oracleRejected",
            "perpMaxPositionRejected",
        ];
        let parse = |raw: &serde_json::Value, e: &OrderQueryExpectation| {
            parse_order_status_and_fills(
                raw,
                &[],
                &Symbol::new("NBIS"),
                "0x9ca7307915f90f236ac276274aa6f097",
                Some(e),
            )
            .unwrap()
        };
        for buy in [true, false] {
            for status in statuses {
                let (mut raw, _, expected) = live_stop_wire_fixture(buy);
                raw["order"]["status"] = serde_json::json!(status);
                let parsed = parse(&raw, &expected);
                assert!(
                    matches!(parsed, OrderStatusQuery::Cancelled { fills: None, .. }),
                    "{status}: {parsed:?}"
                );
            }
        }
        let (mut raw, _, mut expected) = live_stop_wire_fixture(false);
        for status in ["futureRejected", "REDUCEONLYREJECTED", "Rejected"] {
            raw["order"]["status"] = serde_json::json!(status);
            assert!(matches!(
                parse(&raw, &expected),
                OrderStatusQuery::Unknown { .. }
            ));
        }
        raw["order"]["status"] = serde_json::json!("reduceOnlyRejected");
        expected.purpose = OrderQueryPurpose::Entry;
        assert!(matches!(
            parse(&raw, &expected),
            OrderStatusQuery::Unknown { .. }
        ));
    }

    #[test]
    fn test_manual_close_partial_cancel_keeps_real_fills_and_entry_guards() {
        let (mut raw, fills, mut expected) = live_stop_wire_fixture(false);
        raw["order"]["status"] = serde_json::json!("reduceOnlyCanceled");
        let parse = |raw: &serde_json::Value, fills: &[HlFill], e: &OrderQueryExpectation| {
            parse_order_status_and_fills(
                raw,
                fills,
                &Symbol::new("NBIS"),
                "0x9ca7307915f90f236ac276274aa6f097",
                Some(e),
            )
            .unwrap()
        };
        let parsed = parse(&raw, &fills[..1], &expected);
        match parsed {
            OrderStatusQuery::Cancelled {
                fills: Some(summary),
                ..
            } => assert_eq!(summary.total_sz, 0.35),
            other => panic!("only actual partial fill size may survive: {other:?}"),
        }
        for status in ["futureCanceled", "REDUCEONLYCANCELED", "", "triggered"] {
            raw["order"]["status"] = serde_json::json!(status);
            assert!(matches!(
                parse(&raw, &[], &expected),
                OrderStatusQuery::Unknown { .. }
            ));
        }
        raw["order"]["status"] = serde_json::json!("reduceOnlyCanceled");
        raw["order"]["order"]["reduceOnly"] = serde_json::json!(false);
        assert!(matches!(
            parse(&raw, &[], &expected),
            OrderStatusQuery::Unknown { .. }
        ));
        expected.purpose = OrderQueryPurpose::Entry;
        assert!(matches!(
            parse(&raw, &[], &expected),
            OrderStatusQuery::Unknown { .. }
        ));
        // Ordinary entry cancellations retain their exact quantity/fill consistency rule.
        raw["order"]["status"] = serde_json::json!("canceled");
        assert!(matches!(
            parse(&raw, &fills[..1], &expected),
            OrderStatusQuery::Unknown { .. }
        ));
        expected.purpose = OrderQueryPurpose::ReduceOnly;
        raw["order"]["order"]["reduceOnly"] = serde_json::json!(true);
        raw["order"]["status"] = serde_json::json!("filled");
        assert!(matches!(
            parse(&raw, &fills[..1], &expected),
            OrderStatusQuery::Unknown { .. }
        ));
        assert!(matches!(
            parse(&raw, &[], &expected),
            OrderStatusQuery::Unknown { .. }
        ));
    }

    #[tokio::test]
    async fn test_manual_close_koru_public_wire_real_http_parsing() {
        let status: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../archive/docs/manual-close-20261102/stop-status.raw.json"
        ))
        .unwrap();
        let fills: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../archive/docs/manual-close-20261102/fills.raw.json"
        ))
        .unwrap();
        let mut expected_fills: Vec<HlFill> = serde_json::from_str(include_str!(
            "../../../../archive/docs/manual-close-20261102/fills.normalized.json"
        ))
        .unwrap();
        let requests = Arc::new(std::sync::Mutex::new(Vec::new()));
        let seen = requests.clone();
        let (url, server) = run_mock_info_server(move |body| {
            seen.lock().unwrap().push(body.clone());
            (
                200,
                match body["type"].as_str().unwrap() {
                    "orderStatus" => status.clone(),
                    "userFillsByTime" => fills.clone(),
                    other => panic!("unexpected request {other}"),
                },
            )
        })
        .await;
        let client = create_mock_client(&url).await;
        let cloid = ClientOrderId::from_hex("0x059bcef219f23251769edbf12df60bee").unwrap();
        let since = 1793595600000_i64;
        let mut actual_fills = client.get_my_trades(Some(since)).await.unwrap();
        actual_fills.sort_by_key(|f| f.tid);
        expected_fills.sort_by_key(|f| f.tid);
        assert_eq!(actual_fills, expected_fills);
        let result = client
            .query_order_by_cloid(
                &Symbol::new("KORU"),
                cloid,
                Some(OrderQueryExpectation {
                    purpose: OrderQueryPurpose::ReduceOnly,
                    direction: Some(-1),
                    target_qty: Some(25.5),
                    since_ms: Some(since),
                }),
            )
            .await
            .unwrap();
        assert!(
            matches!(result, OrderStatusQuery::Cancelled { fills: None, .. }),
            "{result:?}"
        );
        assert_eq!(requests.lock().unwrap().len(), 3);
        server.abort();
    }
}

#[cfg(test)]
mod asset_identity_contract_tests {
    use super::*;
    #[test]
    fn shared_native_normalization_cases() {
        let cases: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../contracts/asset-identity.cases.json"
        ))
        .unwrap();
        assert_eq!(cases["schema"], 1);
        assert_eq!(ASSET_IDENTITY_RULES_SHA256.len(), 64);
        for case in cases["normalization"].as_array().unwrap() {
            let input = case["input"].as_str().unwrap();
            assert_eq!(
                from_hl_api_coin(input),
                case["canonical"].as_str().unwrap(),
                "input={input:?}"
            );
        }
    }

    #[test]
    fn generated_aliases_match_author_rules() {
        let rules: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../contracts/asset-identity.rules.json"
        ))
        .unwrap();
        let groups = rules["alias_groups"].as_array().unwrap();
        assert_eq!(groups.len(), ASSET_ALIAS_RULES.len());
        for group in groups {
            for alias in group["aliases"].as_array().unwrap() {
                assert_eq!(
                    asset_alias_pair(alias.as_str().unwrap()),
                    Some((
                        group["canonical"].as_str().unwrap(),
                        group["native"].as_str().unwrap()
                    ))
                );
            }
        }
    }

    #[test]
    fn existing_forward_routes_are_unchanged() {
        let payload: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../contracts/asset-identity.cases.json"
        ))
        .unwrap();
        let cases = payload["forward_compatibility"].as_array().unwrap();
        assert_eq!(cases.len(), 23);
        for case in cases {
            let input = case["input"].as_str().unwrap();
            assert_eq!(
                resolve_hl_api_coin(input),
                case["rust"].as_str().unwrap(),
                "input={input:?}"
            );
        }
    }
}
