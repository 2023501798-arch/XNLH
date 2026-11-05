---
doc_id: RUST-CONTRACT-001
title: XNLH Rust 实盘引擎 · 架构设计契约
type: standard
status: active
owner: quant-team
created_utc: 2026-09-16T05:40:00Z
updated_utc: 2026-09-21T06:10:00Z
supersedes: null
related:
  - quant/docs/DECISIONS.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/SYSTEM_MANUAL.md
---

# XNLH Rust 实盘引擎 · 架构设计契约

> **本文件的地位**
>
> 这不是「Python 遗留代码的修补清单」，而是 **Rust 实盘引擎的验收硬门禁**。
> 每一条契约对应 2026-09-16 全链路审计（11,540 行 / 29 模块）发现的一个
> **模式性缺陷**，其 Rust 表达必须由**编译器**或**CI 门禁**封死。
>
> **验收规则：违反任意一条契约 = 验收不通过。**
>
> **决策背景（DEC-20260916-01）**：不在 Python 侧修复这 5 类缺陷 —— 它们中
> 有 3 类仍在持续生成新缺陷（T-69 门禁读到空壳库即为 P1+P3 的产物），
> 逐个修补是打地鼠；Rust 类型系统可一次性消除整类。

---

## 一、十条契约总表

| ID | 契约 | 对应 Python 缺陷 | 封死手段 |
|---|---|---|---|
| **C-01** | 出场规则返回 `Result`，无效状态是 `Err` 而非 `None` | P0-1 脏值击穿（`exit_rules.py:74`） | 类型系统 + `#[must_use]` |
| **C-02** | 安全门返回 `Result<Decision, GateError>`，`Err` 一律 fail-closed | P0-2 安全门 fail-open（`state.py:68`） | 类型系统 + 穷尽 match |
| **C-03** | 订单必带确定性 `client_order_id`；**先挂成功再撤旧单** | P0-3 裸奔窗口 / 幽灵止损（`broker.py:675/800/877`） | 类型必填字段 + 状态机 |
| **C-04** | 熔断状态用严格 `enum`，带 `stopped_at`；无字符串编解码 | P0-4 熔断三失效（`drawdown_monitor.py:71/190`） | 代数数据类型 + serde |
| **C-05** | 全局唯一时间类型；整数时间戳字段必须带 `_ms`/`_ns` 后缀 | P0-5 秒/毫秒混淆（`exit_rules.py:20`） | newtype + 命名规范 + clippy lint |
| **C-06** | 价格/数量精度只来自 `AssetMeta`，取整函数唯一 | P1-1/2 三处取整 + banker's rounding | 单一函数 + 黄金向量 |
| **C-07** | 所有"缺失"用 `Option`，**禁止用 `0`/`NaN` 兼表缺失** | P1-3 缺失值语义坍塌 | newtype + 构造期校验 |
| **C-08** | 幂等键由业务键**确定性派生**，跨进程稳定 | P1-6 clientOrderId 依赖进程内 id | 纯函数 + 单测 |
| **C-09** | 参数单一事实源；启动时**校验并断言**参数哈希 | P2-4 参数三层事实源 | 编译期常量 + 启动断言 |
| **C-10** | 告警/日志失败必须可观测（落盘 + 计数 + 升级） | P1-7 告警静默丢弃 | `#[must_use]` + 通道健康检查 |

---

## 二、类型契约细则

### C-01 · 出场规则

```rust
/// 出场判定错误 —— 出现即代表"无法判定"，绝不允许静默放弃。
#[derive(Debug, thiserror::Error)]
pub enum RuleError {
    #[error("invalid peak price for {symbol}: {peak}")]
    InvalidPeak { symbol: Symbol, peak: f64 },
    #[error("invalid price for {symbol}: {price}")]
    InvalidPrice { symbol: Symbol, price: f64 },
    #[error("missing entry price for {symbol}")]
    MissingEntry { symbol: Symbol },
    #[error("asset meta not found: {0}")]
    MissingMeta(Symbol),
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum ExitKind { StopLoss, Trailing, TakeProfit, Timeout, Signal, EndOfDay }

#[derive(Debug, Clone)]
pub struct ExitSignal {
    pub kind: ExitKind,
    pub price: Price,
    pub reason: &'static str,
}

/// 契约: 任一类出场规则的输入无效 → Err(具体原因)，由调用方决定 fail-closed。
/// 禁止用 `Option::None` 兼表"无法判定"与"继续持有"。
#[must_use]
pub fn evaluate_exit(
    ctx: &ExitContext,
    meta: &AssetMeta,
    now: DateTime<Utc>,
) -> Result<Option<ExitSignal>, RuleError>;
```

**验收**：构造 `peak_price = 0.0 / NaN / None` 三组用例，必须**全部返回 `Err`**，且
`StopLoss / Trailing / TakeProfit / Timeout` 四类判定**不得被一并跳过** ——
即 peak 无效时仍须完成不依赖 peak 的判定（或明确返回 `Err` 由上层停机）。

### C-02 · 安全门

```rust
#[derive(Debug, thiserror::Error)]
pub enum GateError {
    #[error("gate state unavailable: {0}")]
    StateUnavailable(String),   // DB 锁 / IO / 反序列化失败
    #[error("gate data insufficient: {0}")]
    DataInsufficient(String),   // 覆盖率不足 / 合格标的不足
}

#[derive(Debug, Clone)]
pub enum GateDecision {
    Open,                       // 允许开仓
    Closed { reason: String, cycle: CycleId },
}

/// 契约: 返回值必须是 Result —— "查不到" 与 "查失败" 在类型上不可合并。
/// 调用方匹配到 Err 必须 fail-closed（禁止开仓），且该分支必须有告警。
#[must_use]
pub fn check_gates(ctx: &GateContext) -> Result<GateDecision, GateError>;
```

**反向契约（同样强制）**：任何形如 `fn get_state(...) -> Option<T>` 的持久化读取函数
**禁止**被安全门直接消费 —— 必须先经 `Result` 层转换，把 `None`（键缺失）
与 `Err`（读取失败）区分开。

### C-03 · 订单与幂等（移植风险最高的一条）

```rust
/// 客户端订单 ID —— newtype，构造即校验非零。
/// 由 (trade_id, purpose, attempt) 确定性派生，跨进程稳定、可复算。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ClientOrderId(u128);

impl ClientOrderId {
    /// 纯函数：同一输入必然得到同一输出（禁止 uuid / 时间戳 / 随机数）。
    pub fn derive(trade_id: TradeId, purpose: OrderPurpose, attempt: u8) -> Self;
}

#[derive(Debug, Clone, Copy)]
pub enum OrderPurpose { Entry, StopLoss, TakeProfit, Reduce }

pub struct Order {
    pub client_order_id: ClientOrderId,   // 必填，无 Option
    pub symbol: Symbol,
    pub side: Side,
    pub quantity: Quantity,
    pub price: Option<Price>,
    pub purpose: OrderPurpose,
    pub reduce_only: bool,
}
```

**条件单替换的原子性契约**：

```
1. 构造新 SL 单（带确定性 cloid）
2. 提交新单 → 必须确认 resting（或被拒）
3. 新单确认后，才撤销旧单（按 cloid 精确撤，禁止按 coin 扫描）
4. 任一步失败：保留旧单 + 告警；禁止出现"两单皆无"的中间态
```

**撤销结果三态契约**（禁止二元 bool）：

```rust
pub enum CancelOutcome { Cancelled, AlreadyGone, Failed(String) }
```

> Python 原缺陷：`cancel` 只看信封 `status == "ok"`，单笔 error 被当成功 →
> 账本认为止损已撤、交易所仍挂着（幽灵止损）。

### C-04 · 熔断状态机

```rust
#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum BreakerState {
    Normal,
    Tripped { reason: TripReason, stopped_at: DateTime<Utc> },
}

impl BreakerState {
    /// 契约: Tripped 必须携带 stopped_at（无此字段冷却逻辑永不生效 → 永久停摆）。
    /// 序列化走 serde（JSON），禁止字符串拼接 / 布尔白名单解析。
    pub fn is_tripped(&self) -> bool { matches!(self, Self::Tripped { .. }) }
}
```

**三条强制约束**：
1. **活跃权益 `<= 0` 不得无条件重置峰值基准** —— 必须连续 N 周期确认，且与
   入金/清零事件核对；重置必须发事件 + 告警。
2. **`NaN` 一律 fail-closed** —— 任何比较前必须 `is_finite()` 断言，NaN 视为
   "数据异常"停牌，不得视为"未触发"。
3. **冷却分支必须可达** —— `Tripped` 状态下 `stopped_at` 非空，冷却期后自动
   恢复或明确要求人工 reset（二选一，写进契约并有单测）。

### C-05 · 时间

```rust
/// 全局唯一时间类型。禁止裸 i64 参与业务比较。
pub type Timestamp = DateTime<Utc>;

/// 若必须保留整数时间戳（交易所 wire 格式），字段名强制带单位后缀。
pub struct WireOrder {
    pub open_time_ms: i64,     // ✅ 名字里带单位
    pub end_time_ms: i64,
}

/// 契约: 任何从 i64 构造 Timestamp 的路径必须显式声明单位。
pub fn from_ms(ms: i64) -> Timestamp;
pub fn from_s(s: i64) -> Timestamp;   // 两个函数都存在，调用方必须二选一 —— 禁止隐式转换
```

**CI 门禁**：clippy 自定义 lint —— 出现 `as i64` / `as f64` 的类型转换必须有
`#[allow]` 且附注释说明单位；`chrono::NaiveDateTime` 禁止进入领域层。

### C-06 · 精度（唯一取整函数 + 黄金向量）

```rust
#[derive(Debug, Clone, Copy)]
pub struct AssetMeta {
    pub sz_decimals: u8,
    pub price_decimals: u8,
    pub min_cost: f64,
    pub tick_size: f64,
}

/// 契约: 全仓只此一套取整实现。禁止第二处 floor/round 逻辑。
/// 使用定点整数域运算（或 rust_decimal），禁止在浮点域做 floor 后 round。
#[must_use]
pub fn round_size(meta: &AssetMeta, qty: f64) -> Option<Quantity>;
#[must_use]
pub fn round_price(meta: &AssetMeta, px: f64) -> Option<Price>;
```

**黄金测试向量**（必须逐位通过，写入 `tests/golden_vectors.json`）：

```json
[
  {"symbol": "SAMSUNG", "sz_decimals": 3, "qty_in": 112.99999999, "qty_out": 112.999},
  {"symbol": "SAMSUNG", "sz_decimals": 3, "qty_in": 0.0005,       "qty_out": 0.0},
  {"symbol": "SNDK",    "price_decimals": 1, "px_in": 1535.55,     "px_out": 1535.6},
  {"symbol": "SNDK",    "price_decimals": 1, "px_in": 1535.45,     "px_out": 1535.5},
  {"symbol": "XYZ-AAPL","sz_decimals": 4, "qty_in": 1e9 + 0.00005, "qty_out": 1000000000.0}
]
```

> 第 4 条专门锁定 **banker's rounding vs half-away-from-zero** 的分歧点
> （Python `round(1535.55, 1) = 1535.5`，多数语言 `= 1535.6`）—— 移植时
> **必须显式选定一种并写明**，两种语义都要有用例。
> 第 5 条锁定 Python 相对容差 `1e-9*max(1,|q|)` 在 `q ≥ 1e9` 时破坏 floor 语义的缺陷。

### C-07 · 缺失值

```rust
/// 契约: "缺失"只能用 Option 表示。禁止 0.0 / NaN / 空串兼表缺失。
/// 构造期校验，非法值不可表示。
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Price(f64);
impl Price {
    pub fn new(v: f64) -> Option<Self> {
        (v.is_finite() && v > 0.0).then_some(Self(v))
    }
}
```

**审计对应缺陷**：`broker` 用 `0.0` 表缺失、`client` 用 `None` 表缺失 —— 同一
交易所字段两种语义。Rust 侧统一为 `Option<Price>`。

### C-08 · 幂等键

```rust
/// 契约: 幂等键必须是业务键的纯函数 —— 禁止 uuid4 / 时间戳 / 随机。
/// 同一笔交易的同一用途，无论重启多少次，cloid 必须相同。
pub fn derive_client_order_id(trade_id: TradeId, purpose: OrderPurpose, attempt: u8) -> ClientOrderId;
```

**单测要求**：同一输入调用 1000 次、跨进程各 1000 次，**结果全等**。

### C-09 · 参数单一事实源

```
单一来源：config/engine_params.toml（或编译期常量模块）
  ├─ 启动时计算参数哈希并打印
  ├─ 与 expect_hash 比对，不一致 → 拒绝启动（fail-closed，非静默覆盖）
  └─ 回测/实盘共用同一份（禁止双写）
```

**必须覆盖的参数**（Python 侧 `param_audit` 的盲区）：
`leverage` / `fee_taker` / `fee_maker` / `slippage` / `stop_slippage_mult` /
`funding_rate_per_8h` / 熔断阈值（MDD / 日亏 / health / cooldown / 连亏）/
`reentry_block`。

### C-10 · 可观测性

```rust
/// 契约: 告警发送失败必须返回 Err 并被调用方处理（禁止静默 bool）。
#[must_use]
pub fn send_alert(alert: &Alert) -> Result<(), AlertError>;

pub struct AlertChannelHealth { pub last_success: Option<DateTime<Utc>>, pub consecutive_failures: u32 }
```

**要求**：
1. `CRITICAL` 级告警发送失败 → **落盘重投队列** + 下次启动重放
2. 告警通道健康纳入健康检查（`last_success` 超时即告警升级）
3. 长消息（Telegram 4096 上限）必须自动切分

---

## 三、禁止事项（CI 门禁逐条拦截）

| 禁止 | 检测方式 |
|---|---|
| `except` 后静默 `pass` / 返回默认值 | ❌ Rust 无此形态；但 **`let _ = result;` 丢弃 `#[must_use]`** 需 lint |
| 安全门/出场规则返回裸 `Option` | clippy lint: 特定模块禁止 `Option` 返回类型 |
| 用 `0.0` / `NaN` 表缺失 | newtype 构造期校验 + 单测 |
| 浮点做金额/数量取整 | clippy `float_cmp` + 自定义 lint |
| 裸 `i64` 作时间比较 | 自定义 lint：领域层禁止 `i64` 时间字段 |
| 条件单"先撤后挂" | 代码评审 + 契约测试（模拟网络失败验证无裸奔窗口） |
| 按 coin 扫描撤单 | 类型上无法表达（撤销必须传 `ClientOrderId`） |
| 启动时静默覆写配置 | 契约测试：篡改 config 后启动必须失败 |

---

## 三·五、契约作用域（2026-09-16 补充，实测修正）

**契约不是无差别适用的** —— 首次自动审计（47 处命中）暴露出必须区分两个域：

| 域 | 成员 | 验收标准 | 契约 |
|---|---|---|---|
| **实盘域** | `hl-client` / `live-core` / `engine` | **本契约**（强类型 + Result 语义） | **强制**，违反即验收不通过 |
| **回测孪生域** | `quant-core` / `sltp-engine` / `signal-builder` / `portfolio-engine` / `universe-engine` / `bins/*` | **与 Python 基线逐位一致**（`compare_equity_curves` / `compare_rolling_rust_py`） | **不适用** —— 改其类型/结构会破坏对账 |

**关于"实盘领域类型放哪"—— 实测已定案（2026-09-16）**：

> 初版审计曾建议"新建 `crates/live-core/` 与回测隔离"，**该建议已被实测推翻并作废**。
>
> 实际采用方案：**直接硬化 `quant-core/src/types.rs`** —— 以 newtype 包装（`Price(f64)` /
> `Quantity(f64)` / `Symbol(String)` / `ClientOrderId(u128)` / `Timestamp`）并在构造期校验
> （`(v.is_finite() && v > 0.0).then_some(Self(v))`），**同时保留 `as_f64()` 访问器**，
> 使回测孪生的数值语义**逐位不变**（对账工具不受影响）。
>
> **评价：该方案优于分离方案** —— 回测与实盘共享同一套领域类型，从根上消除了
> "两套类型定义漂移"的风险（这正是 Python 侧 P3"多事实源"缺陷的形态）。
> 契约文档接受此方案，作用域表述相应更新为：**`quant-core` 的领域类型部分受契约约束**，
> 其承载回测孪生的既有结构（`lib.rs` 的 `Trade` 等）豁免。

**自动检查器**：`quant/scripts/rust_contract_audit.py`（本契约的可执行形式）
- 按作用域分级：实盘域违规 → `ERROR`（退出码 1，阻塞 CI）；回测域命中 → 仅记录
- 每条规则显式标注契约 ID，违规输出可回溯到本文件对应条文
- **建议接入 `code_check`**，使每次提交都被自动盯住

**首次运行结果（2026-09-16）**：

```
实盘域 (hl-client/models.rs)  ERROR 7 处 —— 必须修复
  cloid: Option<Uuid>   ×3   → 契约要求必填 ClientOrderId（C-03）
  status: String        ×1   → 契约要求三态 enum（C-03）
  （其余为 pub 字段重复计数）

回测域                        记录 40 处 —— 豁免（改它会破坏与 Python 的对账）
```

---

## 三·六、交易方向范围（2026-09-20 补充，T-72）

**实盘引擎必须双向交易 —— `signal == 1` 开多，`signal == -1` 开空。**

`BreakoutFactor` 本身产出 `-1`（`signal-builder`：`momentum_breakout_short`），
`quant-core` 亦有 `Direction::Short`；**回测口径双向都交易**
（Python `trading/engine.py` 走 portfolio→risk→order_manager 通用链路，
`rolling-cli` 同样处理空头；`DECISIONS.md` 记载 2026-09-14 三笔做空
ARM/MRVL/SNDK 实际成交）。故**生产若只做多即与回测口径分叉**。

**历史缺陷（已于 T-72 修复）**：`xnlh-real/src/engine.rs` 的 `evaluate_entries`
原判定为 `if factor_out.signal != 1 { …记 FLAT…; continue; }` ——
`-1` 被当作无信号丢弃，**生产实际只开多仓**。该收窄未记录于任何 Decision，
属**静默改变策略**。整条链路的其余部分（出场 `evaluate_exits`、
交易所 SL `ensure_exchange_sls`、`sltp-engine` 的空头分支）早已方向感知，
唯独入场被收窄 —— 这是它被长期忽略的原因。

**连带约束（易错点）**：极值锚点 `k_peak` **必须随方向** ——
多头取 `.max()`（锚定最高价），空头取 `.min()`（锚定最低价）。
`sltp-engine` 内部虽按方向再收敛一次，但它只能基于**传入的 peak** 计算；
若调用方一律传 `.max()`，空头的"谷值"会退化成当前价 →
跟踪止损贴在现价上方 → 稍有反弹即被打掉（等价于给空头装了发丝级止损）。

**验收**：改动入场方向相关代码时，必须同时核对
① 下单 `is_buy`、② 限价滑点方向（多 `×1.01` / 空 `×0.99`）、
③ 极值锚点方向、④ 信号日志 `direction` 字段，四处一致。

**降级开关 `ALLOW_SHORT`**（默认 `1`，即允许做空）：
设为 `0` / `false` / `no` / `off` 可**免编译**退回只做多 —— 空头异常时的快速降级手段，
比回滚二进制快得多。语义边界：**只拦新开空仓**，已持有的空仓不受影响，
仍按既有规则正常出场、补挂 SL。引擎启动时会打印当前方向范围，
被拦截的空头信号在 `signals.reason` 中标记 `SHORT disabled (ALLOW_SHORT=0)`。

## 四、模块划分建议

```
crates/
  quant-core/          # 领域类型（C-05/C-07）+ 纯函数规则（C-01/C-06/C-08）
    src/
      time.rs          #   Timestamp, from_ms/from_s
      money.rs         #   Price / Quantity / Notional (newtype + 构造期校验)
      symbol.rs        #   Symbol + 归一化（单一实现）
      meta.rs          #   AssetMeta
      exit_rules.rs    #   evaluate_exit -> Result<Option<ExitSignal>, RuleError>
      gates.rs         #   check_gates  -> Result<GateDecision, GateError>
      breaker.rs       #   BreakerState (C-04)
  hl-client/           # 交易所接口（C-03/C-08/C-10）
    src/
      order.rs         #   Order / ClientOrderId / CancelOutcome
      submit.rs        #   place_then_cancel 原子替换
      sign.rs          #   唯一签名实现（禁止双栈）
      feed.rs          #   仅写入已收盘 bar（C-06 of feed: is_closed 校验）
  engine/              # 主循环（编排，不含规则）
  config/              # C-09 参数单一事实源
```

**移植原则**：**不翻译，重写** —— 按本契约的类型定义从零写，只在行为等价性上
用黄金向量与对账工具回归。

---

## 五、验收门禁（CI 必跑）

```
1. cargo clippy -- -D warnings          （含自定义 lint）
2. cargo test --all                     （含黄金向量逐位比对）
3. 契约测试：每个 C-xx 至少一个"违反即失败"的负向用例
4. 双引擎对账回归：
     · 单标的逐 bar 三序列（信号/止损价/权益）零偏差
     · 滚动组合层 100% PASS（+17.63% / MDD −8.73% / Sharpe 2.911 / 125 笔）
   ↑ 已有工具：quant/scripts/compare_equity_curves.py, compare_rolling_rust_py.py
5. 契约静态审计（2026-09-21 接入）：`python quant/scripts/rust_contract_audit.py`
   —— 已并入 `code_check.py`（RUST_CONTRACT 门禁）；实盘域 ERROR>0 即失败。
   行内 `@contract-exempt:...` 为人工复核豁免（理由在代码中可查，全量登记见第六节）。
```

**第 4 条是本契约的最终裁判**：任何"更干净"的 Rust 实现，必须在行为上与
已验证的 Python 基线**逐位一致** —— 否则要么 Rust 有 bug，要么 Python 的
既有行为被误解。

---

## 六、任务编号

| ID | 内容 |
|---|---|
| **T-72** | Rust 实盘引擎强类型契约化落地（本文件 = 验收硬门禁） |
| T-72a | `quant-core`：领域类型 + 纯函数规则（C-01/05/06/07/08） |
| T-72b | `hl-client`：报单/撤单/查仓 + 原子替换（C-03/10） |
| T-72c | `engine`：主循环编排 + 熔断状态机（C-04） |
| T-72d | 双引擎对账回归接入 CI（第 5 节第 4 条） |

---

## 六、契约执行现状对账（2026-09-21，审计器首次实跑后）

> 方式：`rust_contract_audit.py` 首跑 → 实盘域 4 ERROR 逐条人工复核 → 全部判定为"设计本意/非目标域"
> → 代码内加 `@contract-exempt` 豁免标记 → 现 **实盘域 ERROR 0 / WARN 12**（WARN 为 DTO 边界与时间戳
> 疑似级，不阻塞）。审计器同日接入 `code_check` 第 11 道门禁。

| 契约 | 现行执行锚点 | 状态 |
|---|---|---|
| C-01 出场 Result | `sltp-engine::RuleError` + `evaluate_exit -> Result<Option<ExitSignal>, RuleError>`（实盘唯一调用签名）| ✅ 类型锁死 |
| C-02 安全门 | `gate.rs::GateError{StateUnavailable, DataInsufficient}` + Err→fail-closed 分支 | ✅ 类型锁死 |
| C-03 订单幂等/先挂后撤 | `ClientOrderId::derive`（Entry/SLD/Reduce 全链）；SL 换防=先挂新成功后清旧（`cancel_other_sl_orders`）；`CancelOutcome` 三态 | ✅ + 2026-09-21 判据修复后实证 |
| C-04 熔断 enum | `breaker.rs::BreakerState` + `stopped_at` 持久化 + 冷却恢复单测 | ✅ |
| C-05 时间 | `quant-core::Timestamp` + `from_ms/from_s`；NaiveDateTime 仅 2 处解析中间态（豁免标注）| ✅（豁免 ×2）|
| C-06 精度 | 唯一取整实现 `hl-client::{round_px_5_sig_figs, round_size}`（内部豁免标注）+ 单测覆盖 | ⚠ 部分：`golden_vectors.json` 文件未落地 —— 语义由单测等价覆盖，**文件形式显式降级为远期** |
| C-07 缺失值 | `Price/Quantity/Symbol` newtype 构造期校验（领域层）；DB/DTO 边界裸 f64 为 WARN 疑似 | ✅（领域层）|
| C-08 幂等键 | `ClientOrderId::derive` 纯函数；审计 WARN 命中均为非幂等键场景（测试临时目录/时间窗计算）| ✅ |
| C-09 参数单一事实源 | **2026-09-21 补完**：`EXPECTED_PARAM_HASH` 常量 + 启动 fail-closed 断言（`assert_params_hash`）+ 单测守护 | ✅（此前仅打印不校验）|
| C-10 可观测性 | 告警失败落 trading.log + **2026-09-21 补纯文本降级重发**；重投队列/4096 切分未实现 | ⚠ 部分：按当前体量**显式降级为远期**（不再计为验收缺口）|

**豁免登记（代码内 `@contract-exempt` 全量 8 处）**：
C-03 ×4 —— `HlOpenOrder.cloid` 只读 DTO（外部订单本可无 cloid）/ `HlFill.cloid` 只读 DTO（交易所成交回报 `userFills` 外部成交本可无 cloid，不放宽发单或恢复身份校验）/ 信号日志 `status` 报表字段（非订单状态机）/
`cancel_all_orders` 紧急清场设计本意；C-05 ×2 —— `parse_any_datetime` 解析中间态；
C-06 ×2 —— 唯一取整实现内部。

**审计器同日修复**：① 增加行内豁免机制（此前 4 个实盘域 ERROR 全为已复核误报，不豁免则门禁永远红）；
② 修 C-05 整数时间戳规则误报（`time_ms: i64` 已带单位仍被报——正则无法表达"单位后缀合法性"，改为二次判定）。


### 2026-11-05 测试夹具目录补充登记

- C-08：`xnlh-real/src/entry_recovery_tests.rs::entry_recovery_setup` 的随机 UUID 仅用于 `cfg(test)` 私有夹具目录，避免并发用例互相覆盖；不进入订单号、持仓身份或运行状态。沿用现有测试目录行内豁免，不修改审计规则。上方“全量8处”为原历史登记时点，不代表当前仓库计数。
