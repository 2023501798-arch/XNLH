# T-FIX-20261017-RS-POSITION-INPUT 持仓解析输入离线核查与最小修复实施报告

> **任务标识**: `T-FIX-20261017-RS-POSITION-INPUT` (阶段一：离线核查 + 阶段二：最小修复与 R1/R2 返工落实)  
> **执行人 / Harness**: `agy`  
> **实际模型版本**: Google Antigravity Agent (Gemini 2.5)  
> **运行环境与工具**: WSL2 Ubuntu-24.04 (`/home/man_shan_ji/xnlh-venv/bin/python`, `rustc 1.99.0`, `cargo 1.99.0`)  
> **审核基准 Commit**: `7d5c76f3b219aeb0e0aa5b403dd890817c3dc58c` (origin/main@7d5c76f)  
> **执行分支**: `agy/T-FIX-20261017-RS-POSITION-INPUT` (独立 worktree: `/mnt/d/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT`)  
> **主责修改文件**: `quant-rs/crates/hl-client/src/client.rs` (单文件聚焦修改，差分 468+/52-)  
> **当前阶段边界**: **本阶段仅修改主责文件并运行定向单测、clippy 与 fmt 检查，不改动公共 API，不改动 `xnlh-real`，不跑全量门禁，不构建生产发布包，不读取生产凭据，不联网请求交易所，不合入 `main`，不部署**。

---

## 一、材料纠正与推论校准（阶段一报告勘误）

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
   - **事实校准**: 该段代码仅证明了“若主 DEX 成功导致该变量为 false 时的下游后果”，并非真实跨轮调度。阶段二通过实现 `build_dex_scan_list`、`DexScanBatchOutcome` 与 `pending_dexs` 状态机，并在单元测试中提供完整的生命周期真实状态转移测试。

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

## 三、Codex 预审两处返工问题与集中修复

在提交 `a1245eb` 预审中，Codex 独立审阅（`ddd9af5`）发现了两处核心接线与状态机缺陷，本轮集中修复并打通真实接线：

### 1. 修复 R1：成功响应解除真实 pending（解决永久降级漏洞）
- **缺陷根因**:
  原代码在循环中对局部空 `Vec` 执行 `resolve_dex_pending(&mut pending_to_remove, d)`。而 `resolve_dex_pending` 的实现是 `retain(|x| x != d)`，对空 `Vec` 调 `retain` 永远为空，导致 `pending_to_remove` 从未收集到任何待解除的 DEX，真实 `self.pending_dexs` 里的项永不被删除，系统陷入永久降级。
- **修复措施**:
  抽取生产与测试共用的 `DexScanBatchOutcome` 结构体：
  在 `record_parsed` 中，当 DEX 明确可信成功（`!parsed.has_invalid_record`）时，显式将该 DEX 加入 `pending_to_remove` 待解除队列（`mark_dex_pending(&mut self.pending_to_remove, d)`）。在单轮结束调用 `outcome.commit(&mut act, &mut pend)` 时，先处理添加，再统一从 `pending_dexs` 中安全解除成功项。

### 2. 修复 R2：429 短路记录未扫描的剩余 DEX（解决假恢复漏洞）
- **缺陷根因**:
  原代码在触发 429 短路 `break` 时，仅将当前遭遇 429 的单个 DEX 记入未决，未执行扫描列表中的后续 DEX（若此前不在 `active` 也不在 `pending`）被直接遗漏。下一轮局部扫描漏检这些 DEX，一旦遭遇 429 的那个 DEX 恢复，系统就会错误恢复为假正常。
- **修复措施**:
  在 `DexScanBatchOutcome` 增加 `record_short_circuit_skipped`:
  ```rust
  pub(crate) fn record_short_circuit_skipped<'a, I>(&mut self, remaining_dexs: I)
  where
      I: IntoIterator<Item = Option<&'a str>>,
  {
      self.any_failed = true;
      for d in remaining_dexs.into_iter().flatten() {
          mark_dex_pending(&mut self.pending_to_add, d);
      }
  }
  ```
  当触发 429 短路跳出时，通过 `dex_list.iter().skip(i + 1).copied()` 将尚未扫描的全部必要命名 DEX 全部安全纳入未决重查名单，直到其自身明确可信成功。已尝试项的成功不能代替未核查项。

### 3. 生产与测试共用 `DexScanBatchOutcome` 结构
消除测试自写 `retain` 绕过生产逻辑的问题，`get_positions` 内部与单元测试 100% 调用同一套 `DexScanBatchOutcome` 累积与 `commit` 逻辑：
```rust
let degraded = {
    let mut act = self.active_dexs.lock().unwrap();
    let mut pend = self.pending_dexs.lock().unwrap();
    outcome.commit(&mut act, &mut pend)
};
```

---

## 四、鉴别力测试套件与实测证据

在 `quant-rs/crates/hl-client/src/client.rs` 的 `mod tests` 中补充了高鉴别力定向测试：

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

3. `test_pending_dexs_lifecycle_full_recovery_via_outcome` (R1 闭环验证):
   - 模拟第 1 轮全量扫描 `xyz` 失败入未决；第 2 轮局部扫描重查 `xyz` 再次失败保持未决；第 3 轮 `xyz` 明确成功后真实从 `pending_dexs` 解除，系统完全恢复正常。

4. `test_short_circuit_unscanned_dex_tracking_and_recovery` (R2 闭环验证):
   - 模拟全量扫描中 `xyz` 发生 429 短路，剩余的 `flx` 与 `vntl` 被安全纳入 `pending_dexs`；
   - 第 2 轮局部扫描包含全部未决项；已尝试过的 `xyz` 恢复成功，但 `flx`/`vntl` 仍未成功，断言系统维持降级；
   - 第 3 轮 `flx` 和 `vntl` 自身明确成功后，系统方才解除降级并彻底清空 `pending_dexs`。

5. `test_mixed_bad_records_and_anti_dilution_invariants`:
   - 验证单 DEX 混合好坏记录时进 `hit_dexs` 但进 `pending_to_add`，不进 `pending_to_remove`，维持降级；
   - 验证多 DEX 间反稀释：其他 DEX 成功绝不冲刷已有的未决降级状态。

### 实测命令与退出码

在 WSL2 Ubuntu-24.04 环境下运行定向检查：

| 执行命令 | 目标与范围 | 实际测试数 / 检查项 | 退出码 |
|---|---|---|---|
| `cargo test -p hl-client` | `hl-client` 定向单元测试与集成测试 | **16 passed** (unittests), **3 passed** (test_hl_types), **0 failed** | **0** |
| `cargo clippy -p hl-client --all-targets -- -D warnings` | `hl-client` 全目标严格 Clippy | **0 warnings, 0 errors** | **0** |
| `cargo fmt --check` | `quant-rs` 工作空间代码格式检查 | **Formatting clean** | **0** |

---

## 五、真实调用位置与未验证事项

### 1. 真实调用位置
- 生产入口 `HlClient::get_positions()`: [client.rs#L870-L960](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L870-L960)
- 轮次累积与提交 `DexScanBatchOutcome`: [client.rs#L370-L450](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L370-L450)
- 纯解析函数 `parse_clearinghouse_positions`: [client.rs#L271-L343](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L271-L343)
- 扫描列表构建 `build_dex_scan_list`: [client.rs#L350-L370](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L350-L370)
- 鉴别力测试套件: [client.rs#L2040-L2365](file:///d:/XNLH-wt/agy-T-FIX-20261017-RS-POSITION-INPUT/quant-rs/crates/hl-client/src/client.rs#L2040-L2365)

### 2. 未验证事项与边界约束声明
1. **未直连生产交易所或测试网 HTTP**: 本阶段完全离线，未发起真实网络调用，`HlClient` 内部与 `reqwest` 强耦合的真实 HTTP 发送逻辑未连网测试；
2. **未跑耗时全量门禁**: 严格遵守《AGENTS.md》§1 分级验证纪律，未运行 `code_check.py --full`；
3. **未构建生产发布包**: 未生成 `/opt/xnlh/bin/xnlh-real` 候选发布二进制；
4. **未连接生产服务器**: 无生产只读或写入操作，未读取生产数据库，未部署；
5. **不合入 main**: 分支为 `agy/T-FIX-20261017-RS-POSITION-INPUT`，严格交 codex 预审，合入与部署必须由用户单独明确批准。
