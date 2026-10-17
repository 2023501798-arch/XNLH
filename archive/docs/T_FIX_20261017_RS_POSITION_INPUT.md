# T-FIX-20261017-RS-POSITION-INPUT 第一阶段离线核查报告

> **任务**: `hl-client::get_positions` 输入语义离线核查与最小修复方案（第一阶段；不修改业务代码）。
> **基线（固定）**: `7d5c76f3b219aeb0e0aa5b403dd890817c3dc58c`（= 2026-10-17 时点 main 尖端，STOP02-RS 提交链）。
> **分支 / 工作树**: `qdr/T-FIX-20261017-RS-POSITION-INPUT` / `/mnt/d/XNLH-wt/qdr-T-FIX-20261017-RS-POSITION-INPUT`。
> **运行工具**: Qoder Desktop（CLI Agent 会话）。
> **模型版本**: 宿主未向会话暴露模型标识/版本，无法自报；不猜测。
> **时间**: 开始 2026-10-17 09:45:37 UTC，报告定稿约 09:56 UTC（见 §9 实际耗时）。
> **前置取证**: `archive/docs/STOP02_RS_20261017.md` §五（agy 静态取证）。本报告独立核对并**用真实解析入口离线复现**，补全了下游链路与 DEX 扫描列表影响；结论一致，未沿用其结论代替本单验证。

## 0. 结论摘要

| 编号 | 结论 | 证据级别 |
|---|---|---|
| **P1** | 交易所返回 **schema 合法但 `szi` 为空串/非数字** 时，`get_positions` 将其**静默归零**（当空仓丢弃），`any_failed` 不置位、`positions_degraded=false`；命名 DEX 还会被记入 `empty_success_dexs` 并被 `sync_active_dexs` **移出活跃扫描列表**。下游引擎因此可能把"未知仓"当"外部已平仓"，在 120s 宽限后补记假成交并撤销交易所止损。 | 代码事实 + 真实 SDK 解析/真实 `sync_active_dexs` 离线复现；下游链路为代码阅读推演（见 §5） |
| **P2** | `szi` 为 `NaN`/`inf`/`-Infinity` 时解析成功且**穿透** `abs()<1e-8` 过滤，以非有限值构造 `HlPosition` 下发（`degraded=false`）。引擎侧不会发出错误平仓单（数量校验拦截），但该仓无法被本地平仓、引擎侧止损挂设失败并反复告警；运维对账对 NaN 报 `MissingProtection`。 | 离线复现（SDK 解析 + 表达式复刻）+ 消费者代码事实 |
| — | 缺失 `szi`/`assetPositions`、字段类型错 → **整个 DEX 响应解析失败** → `any_failed=true` → `degraded` 生效（fail-closed，正常）。 | 离线复现 |
| — | 真正零仓（`0`/`0.0`）→ 正确过滤为空；命名 DEX 显示"明确 0 仓"后被移出活跃列表（既有设计）。 | 离线复现 |
| — | 单/多 DEX 查询失败（网络/429/非 2xx/整包解析失败）→ `degraded=true`；引擎跳过外部平仓对账、阻断开仓、保留 SL 键；ops `reconcile`/`preflight`/`doctor` 均按降级拒绝"全部正常"。 | 代码事实（既有测试覆盖薄弱点见 §7） |
| — | 缓存 3s 命中直接返回上次结果、不改写降级标记；429 冷却期置 `degraded=true` 并返回缓存或空列表。现有消费者均检查该标记。 | 代码事实 |
| — | `entryPx` 为空/null → 位置仍下发但 `entry_price=None` → 引擎跳过该仓的退出评估与 SL 补挂（无假空仓，但该仓在引擎侧无人管理）。 | 代码事实（输入类别行为，非本单认定的缺陷） |
| — | `unrealizedPnl`/`returnOnEquity`/`marginUsed` 非法字符串 → 静默 0.0（当前消费者仅展示用途，低危）。 | 代码事实 |

**一句话**：源端对被共享的"持仓事实"做了两处不应有的静默化——**非法数字当零仓**（P1，会把未知变正常），**非有限数字当有效仓**（P2，会让仓位不可管理）；其余输入类别已是 fail-closed。

## 1. 范围与边界

- 只做离线核查与最小修复方案：**未修改任何业务代码**、未新增公共接口、未读取凭据、未联网（交易所/GitHub 以外均未访问）、未读取生产数据库、未跑全量门禁。
- 临时探针为一次性 cargo 集成测试文件（`quant-rs/crates/hl-client/tests/tmp_position_input_probe.rs`，仅本次运行使用，**已删除、未提交**；全文见附录 A）。放在 `tests/` 而非 `scratch/` 是因为必须复用 crate 内真实依赖（SDK/quant-core）进行编译，`scratch/` 独立工程无法离线链接同一套锁定依赖。
- 本阶段**不实现修复**；修复涉及 `hl-client`（AGENTS §3 Ask First 4 所列核心风控路径），合入前须用户单独确认。

## 2. 全链路（代码事实，基线 7d5c76f）

```
Hyperliquid POST {type:"clearinghouseState", user, dex?}
  → serde 反序列化 hyperliquid_rust_sdk 0.6.0 UserStateResponse        (外部 crate)
  → get_positions 提取/过滤                                            (client.rs:611-787)
      · 逐 DEX 请求 + 429 短路（MAX_429_PER_FULL_SCAN=2）               (669-708)
      · 逐持仓：size 解析 → abs<1e-8 过滤 → 构造 HlPosition             (733-771)
      · 命名 DEX 空仓标记 empty_success_dexs → sync_active_dexs         (772-782, 238-253)
      · position_cache 写入（3s TTL） + positions_degraded=any_failed   (620-627, 783-784)
  → 消费者
      · xnlh-real: evaluate_exits_and_risk(322-361) / reconcile_external_closes(2138-2331)
        / update_cached_positions(1786-1810) / evaluate_exits(705-869)
        / ensure_exchange_sls(2043-2133) / evaluate_entries(1195-1206,1326-1346)
        / 心跳权益与暴露(488-553)
      · xnlh-ops: reconcile(667-704) / preflight(339-348,464-470) / doctor(main.rs:843-887)
      · Go(quant-go) 与 Python broker 各自独立解析，**不在本单范围**
```

关键行号（均指基线 7d5c76f）：

- `client.rs:735` `let size: f64 = pos.szi.parse().unwrap_or(0.0);`
- `client.rs:736-738` `if size.abs() < 1e-8 { continue; }`
- `client.rs:739` `dex_has_pos = true;`（在 738 的 `continue` 之后才置位）
- `client.rs:772-775` `if !dex_has_pos { empty_success_dexs.push(dex) }`
- `client.rs:783-784` 缓存写入 + `*positions_degraded = any_failed`
- `client.rs:238-253` `sync_active_dexs`：仅"明确成功且零仓"才移出活跃列表
- SDK `PositionData.szi: String`（必填，无 `#[serde(default)]`）；`UserStateResponse.asset_positions: Vec<AssetPosition>`（必填）

## 3. 输入类别矩阵（离线实测）

探针输出（真实 SDK `UserStateResponse` 反序列化 + 与 `client.rs:724-777` 逐行同构的提取表达式；见附录 A/B）：

| 输入 | SDK 解析 | any_failed | 下发持仓数 | size | dex_has_pos | empty_success（命名 DEX） |
|---|---|---|---|---|---|---|
| `szi="1.5"`（多） | Ok | false | 1 | 1.5 | true | false |
| `szi="-2.25"`（空） | Ok | false | 1 | -2.25 | true | false |
| `szi="0"` / `"0.0"` | Ok | false | 0 | — | false | **true**（明确零仓，正常） |
| `szi=""`（空串） | Ok | **false** | 0 | — | false | **true（P1）** |
| `szi="abc"`（非法） | Ok | **false** | 0 | — | false | **true（P1）** |
| `szi="NaN"` | Ok | false | 1 | **NaN** | true | false（P2） |
| `szi="inf"` | Ok | false | 1 | **inf** | true | false（P2） |
| `szi="-Infinity"` | Ok | false | 1 | **-inf** | true | false（P2） |
| 缺失 `szi` 字段 | **Err** | **true** | 0 | — | false | false（fail-closed） |
| 缺失 `assetPositions` | **Err** | **true** | 0 | — | false | false（fail-closed） |
| `entryPx=null` | Ok | false | 1 | 1.5 | true | false（entry_price=None） |
| `marginUsed="NaN"` | Ok | false | 1 | 1.5 | true | false（辅助字段 NaN） |

补充实测（真实公开函数 `sync_active_dexs`）：
- `empty szi` → `empty_success=true, any_failed=false` → `active_dexs: ["xyz"] → []`（该 DEX 被移出稳态扫描列表）。
- `NaN szi` → `hit_dex=true, any_failed=false` → `active_dexs: ["xyz"] → ["xyz"]`（保留）。

## 4. 已证实问题 P1：非法 `szi` 静默归零 → "未知"被当成"明确空仓"

**触发条件**：某 DEX 返回 HTTP 200、整包 JSON 结构合法，但持仓对象的 `szi` 为空串或非数字字符串（SDK 层面 `szi` 只是 `String`，不会拦截内容格式）。

**代码事实**：
1. `client.rs:735` `.parse().unwrap_or(0.0)` 把解析失败折叠为 `0.0`；
2. `736-738` 以"数量为 0"跳过该持仓；
3. `any_failed` 未置位 → `784` 行 `positions_degraded=false`；
4. `739` 未置 `dex_has_pos` → `772-775` 把该命名 DEX 记入 `empty_success_dexs` → `sync_active_dexs` 将其移出 `active_dexs`（此后非全量轮次不再查它，仅 30s 一次全量扫描；
   主 DEX 不受 `active_dexs` 影响，但同样每轮被静默丢弃）；
5. `783` 将这份"缺了一条持仓但标记正常"的结果写入 3s 缓存。

**离线复现证据**：见 §3 矩阵（真实 SDK + 真实 `sync_active_dexs` 输出）。**未复现**：HTTP 请求与整函数执行（无注入点，见 §8）。

**下游后果（代码阅读推演，未在引擎实例运行）**：
- `xnlh-real`：`evaluate_exits_and_risk` 见 `degraded=false` → 进入 `reconcile_external_closes`（`engine.rs:2138`）。该仓在 `shadow_state:entry_time_*` 中有键、但本轮 `positions` 列表中缺失 → 超过 120s 宽限后按"外部平仓"处理：补记一笔估算成交、更新熔断（2284）、`clear_position_keys`（2293）、**`cancel_exchange_sl` 撤销交易所真实止损单**（2329）。即：一次输入格式异常可演化为"假成交 + 撤掉真实保护"。
- `xnlh-ops reconcile`：`degraded=false` 不触发 678 行的降级拒绝；`on_chain` 列表缺该仓 → 持仓差分会报不匹配（可见），但**止损保护审计在缺少该仓的情况下不会报缺保护**（因为遍历的是远端持仓列表）。doctor 同理：看不到该仓、无降级，输出干净。
- 严重性：资金保护 + 账本完整性；触发概率无法离线评估（依赖交易所返回形态）。

**与既有取证的关系**：`STOP02_RS_20261017.md` §五已做静态取证并给出改造建议；本单独立复现该行为，并新增两点：① 命名 DEX 会被移出 `active_dexs`（不仅"当空仓"，还会降低后续发现概率）；② 主 DEX 同样受影响（`active_dexs` 只对命名 DEX 生效）。

## 5. 已证实问题 P2：非有限 `szi` 穿透为有效持仓

**触发条件**：`szi` 为 `"NaN"` / `"inf"` / `"-Infinity"`（Rust `f64::from_str` 接受这些字面量）。

**代码事实 + 实测**：解析成功且 `NaN.abs() < 1e-8` 为 false → 不被过滤；`dex_has_pos=true`；以 `size=NaN/±inf` 构造 `HlPosition` 下发；`degraded=false`。

**消费者后果（代码事实）**：
- `evaluate_exits`：方向判定 `pos.size > 0.0`（`engine.rs:732`）对 NaN 取 false → 按空头处理；当出场信号触发时 `abs_sz` 非有限 → `853-869` 明确拦截并打印"平仓数量无效"——**不会发出错误平仓单**，但该仓永远无法经本地出场。
- `ensure_exchange_sls`：`direction` 同上误判；`2115` 以 `pos.size.abs()` 调 `arm_exchange_sl`；`Quantity::new(NaN/inf)` 返回 None（`quant-core/types.rs:43-46`，实测拒绝）→ 挂设失败 → `sl_arm_failed` → 告警（60s 节流重试）。若开仓时交易所 SL 已挂好，该单仍在；若缺失（如重启后），引擎**无法补挂**。
- `update_cached_positions`：非降级路径直接以原始列表覆盖缓存（含非有限仓，`1787-1788`）；降级路径跳过非有限仓（`1791`）。
- 心跳权益/暴露（`488-499, 542-553`）：`total_notional` 变 NaN → `exposure_pct` 写 NaN 并打印；快照行带 NaN 尺寸（SQLite 对 NaN 的落库形态属存储层行为，未验证）。
- `evaluate_entries`：`occupied` 排除非有限仓（`1201-1206`），但 `held_symbols` 含该仓（`1195`）→ 同标的重复开仓仍被拦。
- `xnlh-ops audit_position_protections`：显式拒绝非有限尺寸并报 `MissingProtection`（`reconcile.rs:345-365`，STOP02-RS 已加）；本地快照出现非有限尺寸会直接 `bail!`（`reconcile.rs:183`）。

**结论**：P2 不产生错误发单/假空仓，但会让持仓进入"可见但不可管理"状态并持续告警；属于需要修的同源问题（与 P1 同一处解析）。

## 6. 多 DEX / 缓存 / 恢复语义（是否可能把未知当正常空仓）

| 场景 | 行为（代码事实） | 是否 fail-closed |
|---|---|---|
| 某 DEX 网络失败/429/非 2xx/整包解析失败，其余 DEX 成功且为空 | `any_failed=true` → `degraded=true`；返回其余部分；**不**把失败 DEX 记入 empty_success，保留在 `active_dexs` | ✅ 引擎跳过外部平仓、阻断开仓；ops 三入口均报降级 |
| 429 达阈值（2 次）短路 | `any_failed=true` + 5s 冷却；冷却期 `degraded=true`，返回缓存或空列表 | ✅（消费者均检查标记） |
| 3s 缓存命中 | 直接返回上次结果，不改写 `positions_degraded`（沿用上次扫描值） | ✅ 上次若降级则仍为 true |
| 下一轮恢复 | 仅当某轮**零失败**才 `degraded=false`；非全量轮次只查主 DEX + `active_dexs`（全量每 30s） | ✅（恢复语义成立） |
| **P1 场景** | 无失败、`degraded=false`、持仓被静默丢弃、命名 DEX 被移出 `active_dexs` | ❌ **未知被当正常空仓** |

## 7. 最小修复方案（供评审，本阶段未实施）

**文件范围**：仅 `quant-rs/crates/hl-client/src/client.rs`（`get_positions` 逐持仓提取循环，约 ±12 行）。无签名/接口变更，消费者无需修改。

**草案**（核心：非法/非有限 `szi` 既不下发也不得算"明确空仓"，而是标记本 DEX 降级）：

```rust
let mut dex_invalid = false;
for asset_pos in state.asset_positions {
    let pos = asset_pos.position;
    let size: f64 = match pos.szi.parse::<f64>() {
        Ok(v) if v.is_finite() => v,
        _ => {
            // 持仓数量未知：既不能当 0 仓丢弃，也不能把非有限值传给下游
            eprintln!("[Positions] WARN: invalid szi (dex={:?}, coin={}, szi={:?}), marking DEX degraded",
                      dex, pos.coin, pos.szi);
            dex_invalid = true;
            continue;
        }
    };
    if size.abs() < 1e-8 { continue; }
    dex_has_pos = true;
    // ... 后续字段解析与 push 保持不变
}
// 循环后：
if dex_invalid { any_failed = true; }
if let Some(d) = dex {
    if !dex_has_pos && !dex_invalid {
        empty_success_dexs.push(d.to_string());
    }
}
```

**同一 diff 内建议一并考虑（待主审定，不扩大范围）**：`unrealized_pnl`/`return_on_equity`/`margin_used` 的 `parse().unwrap_or(0.0)` 同样会把 `"NaN"` 解析为 NaN 或把非法串静默变 0，建议统一加 `is_finite` 过滤（展示层字段，不置降级）。

**消费者影响**：`degraded` 覆盖范围扩大 → 引擎/ops 现有 fail-closed 分支自动接管（跳过外部平仓、阻断开仓、保留 SL 键、对账报降级）；无接口变化，无行为分叉。

**必要测试**：
1. 正常对照：多/空/零仓输入 → 持仓与 DEX 列表行为不变；
2. 反向：`""`/`"abc"`/`"NaN"`/`"inf"` → 不产生 `HlPosition`、`degraded=true`、命名 DEX 不被 `empty_success` 移除；
3. 整包解析失败对照（缺 `szi`/缺 `assetPositions`）→ 维持 fail-closed；
4. 建议把逐持仓提取抽为 crate 内纯函数（`pub(crate)` 或私有 + 单测）以便不依赖 HTTP 的端到端单测——仍属 client.rs 内部改动，不新增公共接口。

**合入前需单独确认的核心路径**：`hl-client` 属 AGENTS §3 Ask First 4 明确列出的风控路径（`hl-client`、下单与仓位路径），修复合入前需用户单独确认；建议 codex 主审该 diff 与新增测试。

## 8. 未验证事项（如实声明）

1. **`get_positions` 全函数未离线执行**：请求层与 `reqwest` 硬耦合、无注入 trait（源码注释自证），无法在无网络条件下注入构造响应；本报告的证据为「真实 SDK 反序列化 + 真实 `sync_active_dexs` + 与 724-777 行同构的表达式复刻」，**不是**整条 HTTP 链路验证。
2. **未观察真实 HL 异常响应**：未联网，无法确认 `szi` 为空串/非数字/NaN 在真实交易所响应中的出现概率与具体形态。
3. **引擎/ops 下游后果为代码阅读推演**：未在引擎实例或集成测试中注入非有限持仓跑完整循环；`reconcile_external_closes` 的假成交/撤止损链属代码路径事实，但未实机复现。
4. **Go / Python 消费者的独立持仓解析未审**：本单仅覆盖 Rust `hl-client`。
5. **429/冷却/缓存时序未真实触发**：仅有代码事实与既有单测（`tobs21_*`）支撑。

## 9. 实际耗时

- 开始：2026-10-17 09:45:37 UTC（建 worktree）
- 结束：2026-10-17 09:56 UTC（报告提交）
- **合计约 10 分钟**（含 cargo 首次编译约 2m23s、二次编译 1m32s、探针两次运行、链路阅读与报告）。

## 附录 A：探针源码（临时集成测试，运行后已删除、未提交）

文件：`quant-rs/crates/hl-client/tests/tmp_position_input_probe.rs`

```rust
//! 临时离线探针 (T-FIX-20261017-RS-POSITION-INPUT) — 用完删除，源码留报告。
//! 真实入口：hyperliquid_rust_sdk::UserStateResponse 反序列化（与 get_positions 同一 SDK 类型）
//! 真实入口：hl_client::client::sync_active_dexs（get_positions 末尾实际调用的公开函数）
//! 说明：get_positions 的逐字段提取逻辑内联且与 reqwest 耦合，无法离线注入 HTTP；
//! 下方 `replica_intake` 是对 client.rs:724-777 提取/判定表达式的逐行复刻，仅用于展示行为，
//! 不冒充原函数执行。链路口径结论以源码行号 + 该复刻输出共同支撑，报告会注明限制。

use hl_client::client::sync_active_dexs;
use quant_core::{Price, Quantity};
use serde_json::{json, Value};

fn state_json(asset_position: Option<Value>) -> Value {
    json!({
        "assetPositions": asset_position.map(|p| vec![p]).unwrap_or_default(),
        "crossMarginSummary": {
            "accountValue": "1000.0", "totalMarginUsed": "10.0",
            "totalNtlPos": "20.0", "totalRawUsd": "990.0"
        },
        "marginSummary": {
            "accountValue": "1000.0", "totalMarginUsed": "10.0",
            "totalNtlPos": "20.0", "totalRawUsd": "990.0"
        },
        "withdrawable": "900.0"
    })
}

fn position(szi: Option<&str>, entry_px: Option<&str>, margin_used: &str) -> Value {
    let mut p = json!({
        "coin": "XYZ-TEST",
        "leverage": {"type": "cross", "value": 2},
        "liquidationPx": "50.0",
        "marginUsed": margin_used,
        "positionValue": "20.0",
        "returnOnEquity": "0.1",
        "unrealizedPnl": "1.0",
        "maxLeverage": 20,
        "cumFunding": {"allTime": "0.0", "sinceOpen": "0.0", "sinceChange": "0.0"}
    });
    if let Some(s) = szi {
        p["szi"] = json!(s);
    }
    match entry_px {
        Some(e) => p["entryPx"] = json!(e),
        None => p["entryPx"] = Value::Null,
    }
    json!({"position": p, "type": "oneWay"})
}

#[derive(Debug, Default)]
struct Intake {
    parse_ok: bool,
    any_failed: bool,
    sizes: Vec<f64>,
    emitted: usize,
    dex_has_pos: bool,
    empty_success: bool,
}

/// 逐行复刻 client.rs:724-777 的提取与判定表达式（非原函数）。
fn replica_intake(raw: &Value, dex: Option<&str>) -> Intake {
    let mut out = Intake::default();
    let state: hyperliquid_rust_sdk::UserStateResponse = match serde_json::from_value(raw.clone()) {
        Ok(s) => {
            out.parse_ok = true;
            s
        }
        Err(_) => {
            out.any_failed = true; // client.rs:727-729
            return out;
        }
    };
    let mut dex_has_pos = false;
    for asset_pos in state.asset_positions {
        let pos = asset_pos.position;
        let size: f64 = pos.szi.parse().unwrap_or(0.0); // client.rs:735
        if size.abs() < 1e-8 {
            continue; // client.rs:736-738
        }
        dex_has_pos = true; // client.rs:739
        out.sizes.push(size);
        out.emitted += 1;
    }
    out.dex_has_pos = dex_has_pos;
    out.empty_success = dex.is_some() && !dex_has_pos; // client.rs:772-775
    out
}

#[test]
fn probe_position_input_semantics() {
    println!("\n== 1) 真实 SDK 反序列化 + 提取表达式复刻 ==");
    println!("case                parse  any_failed  emitted  sizes           dex_has  empty_success");
    let cases: Vec<(&str, Value)> = vec![
        ("long 1.5", state_json(Some(position(Some("1.5"), Some("100.0"), "10.0")))),
        ("short -2.25", state_json(Some(position(Some("-2.25"), Some("100.0"), "10.0")))),
        ("zero 0", state_json(Some(position(Some("0"), Some("100.0"), "10.0")))),
        ("zero 0.0", state_json(Some(position(Some("0.0"), Some("100.0"), "10.0")))),
        ("empty szi", state_json(Some(position(Some(""), Some("100.0"), "10.0")))),
        ("invalid abc", state_json(Some(position(Some("abc"), Some("100.0"), "10.0")))),
        ("NaN szi", state_json(Some(position(Some("NaN"), Some("100.0"), "10.0")))),
        ("inf szi", state_json(Some(position(Some("inf"), Some("100.0"), "10.0")))),
        ("-Infinity szi", state_json(Some(position(Some("-Infinity"), Some("100.0"), "10.0")))),
        ("missing szi", state_json(Some(position(None, Some("100.0"), "10.0")))),
        ("missing assetPositions", {
            let mut v = state_json(None);
            v.as_object_mut().unwrap().remove("assetPositions");
            v
        }),
        ("entryPx null", state_json(Some(position(Some("1.5"), None, "10.0")))),
        ("marginUsed NaN", state_json(Some(position(Some("1.5"), Some("100.0"), "NaN")))),
    ];
    for (name, raw) in &cases {
        let r = replica_intake(raw, Some("xyz"));
        println!(
            "{:<22} {:<6} {:<11} {:<8} {:<15} {:<8} {}",
            name, r.parse_ok, r.any_failed, r.emitted, format!("{:?}", r.sizes),
            r.dex_has_pos, r.empty_success
        );
    }

    println!("\n== 2) 真实 sync_active_dexs: 无效 szi 被当成“明确空仓”后剔除该 DEX ==");
    let r_empty = replica_intake(&cases[4].1, Some("xyz")); // empty szi
    let r_nan = replica_intake(&cases[6].1, Some("xyz")); // NaN szi
    let mut act = vec!["xyz".to_string()];
    if r_empty.empty_success {
        sync_active_dexs(&mut act, &[], &["xyz".to_string()]);
    }
    println!("empty szi: empty_success={} any_failed={} -> active_dexs={:?}",
             r_empty.empty_success, r_empty.any_failed, act);
    let mut act2 = vec!["xyz".to_string()];
    sync_active_dexs(&mut act2, &["xyz".to_string()], &[]);
    println!("NaN szi  : hit_dex=true any_failed={} -> active_dexs={:?} (保留探测)",
             r_nan.any_failed, act2);

    println!("\n== 3) 强类型边界对非有限值的拒绝 ==");
    println!("Quantity::new(NaN)={:?}  Quantity::new(inf)={:?}  Quantity::new(1.5)={:?}",
             Quantity::new(f64::NAN).is_some(), Quantity::new(f64::INFINITY).is_some(),
             Quantity::new(1.5).is_some());
    println!("Price::new(NaN)={:?}  Price::new(inf)={:?}",
             Price::new(f64::NAN).is_some(), Price::new(f64::INFINITY).is_some());

    println!("\n== 4) std 解析事实 ==");
    for s in ["", "abc", "NaN", "inf", "-Infinity", "0", "-2.25"] {
        println!("  parse::<f64>({:>12?}) = {:?}", s, s.parse::<f64>());
    }
}
```

## 附录 B：运行命令与原始输出

```bash
cd /mnt/d/XNLH-wt/qdr-T-FIX-20261017-RS-POSITION-INPUT/quant-rs
cargo test -p hl-client --test tmp_position_input_probe --offline -- --nocapture
```

原始输出（节选完整语义部分）：

```text
== 1) 真实 SDK 反序列化 + 提取表达式复刻 ==
case                parse  any_failed  emitted  sizes           dex_has  empty_success
long 1.5               true   false       1        [1.5]           true     false
short -2.25            true   false       1        [-2.25]         true     false
zero 0                 true   false       0        []              false    true
zero 0.0               true   false       0        []              false    true
empty szi              true   false       0        []              false    true
invalid abc            true   false       0        []              false    true
NaN szi                true   false       1        [NaN]           true     false
inf szi                true   false       1        [inf]           true     false
-Infinity szi          true   false       1        [-inf]          true     false
missing szi            false  true        0        []              false    false
missing assetPositions false  true        0        []              false    false
entryPx null           true   false       1        [1.5]           true     false
marginUsed NaN         true   false       1        [1.5]           true     false

== 2) 真实 sync_active_dexs: 无效 szi 被当成“明确空仓”后剔除该 DEX ==
empty szi: empty_success=true any_failed=false -> active_dexs=[]
NaN szi  : hit_dex=true any_failed=false -> active_dexs=["xyz"] (保留探测)

== 3) 强类型边界对非有限值的拒绝 ==
Quantity::new(NaN)=false  Quantity::new(inf)=false  Quantity::new(1.5)=true
Price::new(NaN)=false  Price::new(inf)=false

== 4) std 解析事实 ==
  parse::<f64>(          "") = Err(ParseFloatError { kind: Empty })
  parse::<f64>(       "abc") = Err(ParseFloatError { kind: Invalid })
  parse::<f64>(       "NaN") = Ok(NaN)
  parse::<f64>(       "inf") = Ok(inf)
  parse::<f64>( "-Infinity") = Ok(-inf)
  parse::<f64>(         "0") = Ok(0.0)
  parse::<f64>(    "-2.25") = Ok(-2.25)

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
```

## 附录 C：源码指纹（基线 7d5c76f）

| 文件 | sha256 |
|---|---|
| `quant-rs/crates/hl-client/src/client.rs` | `7e4911899375c6c05299035399696655a098c19efe656cfea76a98588ed0ac8f` |
| `quant-rs/crates/hl-client/src/models.rs` | `026bc66bb1096d9494245fb39393dd2f19ec3aebf592a5315e06aa4050fc8767` |
| `quant-rs/crates/hl-client/src/broker.rs` | `01c0234192e04d123f170b9a0a256332e6b25e21b8a717d64171df3cdc61189b` |
| `quant-rs/bins/xnlh-ops/src/reconcile.rs` | `1be3d28ab05740fd00b73dee7fda9803fd485b3679881f31129176045758a58e` |
| `quant-rs/bins/xnlh-real/src/engine.rs` | `c6a7546d497c9500a0288ca46fdb222adb432b807c0f8ca27a849b5b72545274` |
