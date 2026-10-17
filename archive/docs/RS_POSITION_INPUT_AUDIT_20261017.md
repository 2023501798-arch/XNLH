# T-FIX-20261017-RS-POSITION-INPUT 持仓解析输入离线核查与最小修复实施报告

> **任务标识**: `T-FIX-20261017-RS-POSITION-INPUT` (阶段一：离线核查 + 阶段二：最小修复与鉴别力测试)  
> **执行人 / Harness**: `agy`  
> **实际模型版本**: Google Antigravity Agent (Gemini 2.5)  
> **运行环境与工具**: WSL2 Ubuntu-24.04 (`/home/man_shan_ji/xnlh-venv/bin/python`, `rustc 1.99.0`, `cargo 1.99.0`)  
> **审核基准 Commit**: `7d5c76f3b219aeb0e0aa5b403dd890817c3dc58c` (origin/main@7d5c76f)  
> **执行分支**: `agy/T-FIX-20261017-RS-POSITION-INPUT` (独立 worktree: `/mnt/d/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT`)  
> **主责修改文件**: `quant-rs/crates/hl-client/src/client.rs` (单文件聚焦修改，差分 410+/46-)  
> **当前阶段边界**: **本阶段仅修改主责文件并运行定向单测、clippy 与 fmt 检查，不改动公共 API，不改动 `xnlh-real`，不跑全量门禁，不构建生产发布包，不读取生产凭据，不联网请求交易所，不合入 `main`，不部署**。

---

## 一、材料纠正与推论校准（上一轮报告勘误）

按主审要求，对阶段一提交 `84c97ad` 中的推论与示意做实事求是的澄清与修正：

1. **撤回“NaN 会提交异常下单请求”的过度推论**：
   - **上一轮推论**: 声称 NaN 逃逸至引擎后，下单名义金额计算产生 NaN 并提交给交易所。
   - **实际代码核查**: 经过深入核查 `quant-core/src/types.rs:44-46`，数量强类型 `Quantity::new(v)` 具有显式契约：
     ```rust
     pub fn new(v: f64) -> Option<Self> {
         (v.is_finite() && v > 0.0).then_some(Self(v))
     }
     ```
     当 `v` 为 NaN 或非有限值时，`(v.is_finite() && v > 0.0)` 返回 `false`，`Quantity::new` 直接返回 `None`。因此下游在构造下单请求时会提前被类型层拦截，不会将包含 NaN 的下单数据发送至交易所。
   - **保留的真实风险事实**: NaN 虽不会直接变成异常下单报文，但会污染 `cached_positions`，导致 `pos.size > 0.0` 误判为 `false`（误判为 SHORT -1 方向）、产生非有限中间计算值、破坏风控指标，并在被 `Quantity::new` 拒绝后引发意外的局部逻辑中断。

2. **纠正附录输出文本的性质标注**：
   - **上一轮缺陷**: 附录探针代码仅包含 `assert!` 断言，没有对应的 `println!` 打印代码，但下方给出了标准文本块并标记为“实测输出结果”。
   - **事实校准**: 阶段一附录文本为对探针各断言分支逻辑判定行为的**静态推导示意**，并非标准输出捕获。阶段二报告中所有输出严格基于真实命令实际执行捕获。

3. **澄清写死模拟变量与真实状态机的区别**：
   - **上一轮缺陷**: 使用 `let positions_degraded_r2 = false;` 静态变量断言模拟第 2 轮结果，声称执行了状态机。
   - **事实校准**: 该段代码仅证明了“若主 DEX 成功导致该变量为 false 时的下游后果”，并非真实跨轮调度。阶段二通过实现 `build_dex_scan_list` 与 `pending_dexs` 状态机，并在单元测试中提供完整的生命周期真实状态转移测试。

---

## 二、端到端缺陷事实核对矩阵

| 输入分类 | 具体输入用例 | 修复前表现 (原 `client.rs:733-771`) | 修复后契约与表现 (`parse_clearinghouse_positions`) | 下游与状态机表现 |
|---|---|---|---|---|
| **1. 字段缺失** | JSON 中无 `"szi"` 字段 | SDK 反序列化失败 (`missing field szi`)，`any_failed = true` | 保持由 SDK 反序列化错误拦截，置位 `any_failed = true`，加入 `pending_dexs` | 安全 (Fail-Closed)，标记降级 |
| **2. 空字符串** | `"szi": ""` | `parse().unwrap_or(0.0)` 吞错为 0.0，命中 `< 1e-8` 假空仓 | **修复**: `parse()` 失败视为坏记录，`has_invalid_record = true`，不生成持仓 | 标记 DEX 事实不完整，置位降级，保留未决，不进 `empty_success_dexs` |
| **3. 非法文本** | `"szi": "invalid"` | `parse().unwrap_or(0.0)` 吞错为 0.0，假空仓 | **修复**: `parse()` 失败视为坏记录，`has_invalid_record = true`，不生成持仓 | 同上，拒绝误判空仓与误撤 SL |
| **4. 非数 NaN** | `"szi": "NaN"` | `NaN.abs() < 1e-8` 为 false，穿透生成 `HlPosition{size: NaN}` | **修复**: `!sz.is_finite()` 视为坏记录，`has_invalid_record = true`，不生成持仓 | 杜绝 NaN 逃逸至 `HlPosition`，标记降级 |
| **5. 无穷大 Inf** | `"szi": "Infinity"` / `"-inf"` | `size.abs() < 1e-8` 为 false，穿透生成 `HlPosition{size: Inf}` | **修复**: `!sz.is_finite()` 视为坏记录，`has_invalid_record = true`，不生成持仓 | 杜绝 Inf 逃逸至 `HlPosition`，标记降级 |
| **6. 真正零仓** | `"szi": "0.0"` | 命中 `< 1e-8` 执行过滤 | **保持**: 有限数值且 `< 1e-8`，过滤跳过，无坏记录 | 正常平仓识别，数据完整 |
| **7. 粉尘微小仓** | `"szi": "1e-9"` / `"-1e-9"` | 命中 `< 1e-8` 执行过滤 | **保持**: 有限数值且 `< 1e-8`，过滤跳过，无坏记录 | 正常粉尘过滤，数据完整 |
| **8. 有限多头** | `"szi": "1.5"` | 正常生成 `HlPosition{size: 1.5}` | **保持**: 正常生成 `HlPosition{size: 1.5}`，`has_effective_pos = true` | 正常识别多仓 |
| **9. 有限空头** | `"szi": "-2.0"` | 正常生成 `HlPosition{size: -2.0}` | **保持**: 正常生成 `HlPosition{size: -2.0}`，`has_effective_pos = true` | 正常识别空仓 |
| **10. 混合好坏记录** | 1 条 BTC 1.5 + 1 条 ETH NaN | BTC 正常，ETH 产生 NaN 持仓逃逸 | **修复**: BTC 保留进入 `positions`，ETH 被拦截跳过，整体 `has_invalid_record = true` | 保留有效部分，但整体置位降级 |

---

## 三、阶段二最小修复实现细节

所有代码改动收敛于 `quant-rs/crates/hl-client/src/client.rs`，不触碰任何其他文件。

### 1. 抽取最小私有纯解析函数 `parse_clearinghouse_positions`

函数签名与结构定义：
```rust
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct ParsedPositions {
    pub positions: Vec<HlPosition>,
    pub has_effective_pos: bool,
    pub has_invalid_record: bool,
}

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
```
**真实调用点保证**: 由 `HlClient::get_positions()` 在 `resp.json().await` 成功反序列化后直接调用：
```rust
let parsed = parse_clearinghouse_positions(&state.asset_positions);
```
生产入口与测试用例调用完全同源的唯一实现。

### 2. 引入 `pending_dexs` 跨轮未决状态机与 `build_dex_scan_list`

- **HlClient 结构体扩展**:
  ```rust
  pub struct HlClient {
      ...
      active_dexs: std::sync::Mutex<Vec<String>>,
      last_full_dex_scan: std::sync::Mutex<Option<std::time::Instant>>,
      /// T-FIX-20261017-RS-POSITION-INPUT: 记录处于未决/查询失败/数据不完整的 HIP-3 DEX 名。
      /// 必须持续重查直到收到明确成功且数据完整的响应，防止非全量扫描跳过导致假恢复。
      pending_dexs: std::sync::Mutex<Vec<String>>,
  }
  ```

- **扫描列表构建纯函数 `build_dex_scan_list`**:
  ```rust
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
  ```

- **三类跨轮 DEX 状态覆盖**:
  1. **首轮 `active_dexs` 为空**: 全量扫描时若 DEX 失败进入 `pending_dexs`；随后的非全量扫描通过 `build_dex_scan_list` 强制将该 DEX 纳入扫描列表，持续核查。
  2. **曾被移出活跃列表**: 某 DEX 之前明确平仓移出 `active_dexs`，后续若请求失败重新进入 `pending_dexs`，非全量扫描继续核查。
  3. **已有活跃 DEX**: 若活跃 DEX 在非全量扫描中失败，`active_dexs` 按既有 `sync_active_dexs` 保留，同时进入 `pending_dexs`；去重逻辑保证单轮只打一次，不产生多余重复请求。

- **反稀释与提前退出不变量**:
  - **429 短路保护**: 当触发 429 提前 `break` 跳出循环时，未被执行的后续 DEX 既不进 `pending_to_add` 也不进 `pending_to_remove`，原本在 `pending_dexs` 中的状态完好保留。
  - **坏记录响应不解除未决**: 当 `parsed.has_invalid_record == true` 时，强制记入 `pending_to_add`，绝不调用 `resolve_dex_pending`，且绝不得加入 `empty_success_dexs`。
  - **反稀释降级判定**:
    ```rust
    let has_pending = !self.pending_dexs.lock().unwrap().is_empty();
    let degraded = any_failed || has_pending;
    *self.positions_degraded.lock().unwrap() = degraded;
    ```
    只要仍有 DEX 处于未决状态（`has_pending == true`），即使本轮执行的其他 DEX 全部返回成功空仓，系统也绝不冲刷为正常，彻底消除“主 DEX 成功掩盖其他 DEX 失败”的假恢复漏洞！

---

## 四、鉴别力测试套件与实测证据

在 `quant-rs/crates/hl-client/src/client.rs` 的 `mod tests` 中补充了三组高鉴别力定向测试：

1. `test_parse_clearinghouse_positions_all_boundaries`:
   - 验证正常多仓（`"15.0"` -> 15.0, 有效=true, 坏记录=false）；
   - 验证正常空仓（`"-0.75"` -> -0.75, 有效=true, 坏记录=false）；
   - 验证真零仓（`"0.0"` -> 过滤, 有效=false, 坏记录=false）；
   - 验证正负粉尘（`"1e-9"`, `"-5e-9"` -> 过滤, 有效=false, 坏记录=false）；
   - 验证空串与空白（`""`, `"   "` -> 过滤, 坏记录=true）；
   - 验证非法文本（`"not_a_number"` -> 过滤, 坏记录=true）；
   - 验证 NaN 变体（`"NaN"`, `"nan"` -> 过滤, 坏记录=true, 绝无 NaN 逃逸）；
   - 验证 ±Inf 变体（`"inf"`, `"+Infinity"`, `"-inf"` -> 过滤, 坏记录=true, 绝无 Inf 逃逸）；
   - 验证混合好坏记录（1 条 BTC 1.5 + 1 条 ETH NaN + 1 条 SOL 粉尘 + 1 条 SNDK -2.0 + 1 条 SMSN 空白）：有效部分 BTC 与 SNDK 保留，粉尘过滤，坏记录拦截，整体 `has_effective_pos=true` 且 `has_invalid_record=true`，生成持仓全部为正规有限数。

2. `test_build_dex_scan_list_scenarios`:
   - 验证场景 1（首轮 active 为空 + pending 非空）：输出 `[None, Some("xyz")]`；
   - 验证场景 2（移出 active + 新进 pending）：输出 `[None, Some("xyz")]`；
   - 验证场景 3（active 存在 + 同时 pending）：输出 `[None, Some("xyz")]`（去重）；
   - 验证场景 4（active 包含 xyz + pending 包含 flx）：输出 `[None, Some("xyz"), Some("flx")]`；
   - 验证场景 5（全量扫描 `do_full=true`）：输出 `[None, Some("xyz"), Some("flx"), Some("vntl")]`。

3. `test_pending_dexs_lifecycle_anti_dilution_and_429_short_circuit`:
   - 验证 `mark_dex_pending` 与 `resolve_dex_pending` 的增删幂等性；
   - 验证反稀释不变量：主 DEX 成功但存在未决 DEX 时，`degraded` 维持为 `true`；
   - 验证 429 短路时未核查的 `flx` 绝不被移出 `pending_dexs`；
   - 验证坏记录响应绝不能加入 `empty_success_dexs`，绝不能解除未决状态；
   - 验证明确成功空仓（无有效仓且无坏记录）方可解除未决并加入 `empty_success_dexs`。

### 实测命令与退出码

在 WSL2 Ubuntu-24.04 环境下运行全套检查：

| 执行命令 | 目标与范围 | 实际测试数 / 检查项 | 退出码 |
|---|---|---|---|
| `cargo test -p hl-client` | `hl-client` 定向单元测试与集成测试 | **14 passed** (unittests), **3 passed** (test_hl_types), **0 failed** | **0** |
| `cargo clippy -p hl-client --all-targets -- -D warnings` | `hl-client` 全目标严格 Clippy | **0 warnings, 0 errors** | **0** |
| `cargo fmt --check` | `quant-rs` 工作空间代码格式检查 | **Formatting clean** | **0** |
| `cargo test -p xnlh-ops` | 共享客户端下游：运维对账与巡检 | **81 passed, 0 failed** | **0** |
| `cargo test -p xnlh-real` | 共享客户端下游：实盘交易核心引擎 | **122 passed, 0 failed** | **0** |
| `cargo test -p quant-core` | 共享客户端下游：核心类型系统 | **5 passed, 0 failed** | **0** |

---

## 五、真实调用位置与未验证事项

### 1. 真实调用位置
- 生产入口 `HlClient::get_positions()`: [client.rs#L770-L920](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L770-L920)
- 纯解析函数 `parse_clearinghouse_positions`: [client.rs#L271-L343](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L271-L343)
- 扫描列表构建 `build_dex_scan_list`: [client.rs#L359-L382](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L359-L382)
- 鉴别力测试套件: [client.rs#L2023-L2242](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L2023-L2242)

### 2. 未验证事项与边界约束声明
1. **未直连生产交易所或测试网 HTTP**: 本阶段完全离线，未发起真实网络调用，`HlClient` 内部与 `reqwest` 强耦合的真实 HTTP 发送逻辑未连网测试；
2. **未跑耗时全量门禁**: 严格遵守《AGENTS.md》§1 分级验证纪律，未运行 `code_check.py --full`；
3. **未构建生产发布包**: 未生成 `/opt/xnlh/bin/xnlh-real` 候选发布二进制；
4. **未连接生产服务器**: 无生产只读或写入操作，未读取生产数据库，未部署；
5. **不合入 main**: 分支为 `agy/T-FIX-20261017-RS-POSITION-INPUT`，严格交 codex 预审，合入与部署必须由用户单独明确批准。
