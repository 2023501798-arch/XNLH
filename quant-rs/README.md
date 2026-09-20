---
doc_id: MOD-010
title: Rust 生产核心 — 实盘引擎、运维工具链与高性能计算层
type: module
status: active
owner: quant-team
created_utc: 2026-09-02T00:00:00Z
updated_utc: 2026-09-20T16:20:00Z
supersedes: null
related:
  - quant/README.md
  - quant/docs/RUST_ENGINE_CONTRACT.md
  - quant/docs/STATUS.md
---

# quant-rs — Rust 生产核心（实盘引擎 · 运维工具链 · 高性能计算层）

> **定位 (2026-09-20)**: XNLH 的**生产执行核心** —— 实盘交易引擎 (`xnlh-real`) 与运维工具链 (`xnlh-ops`)
> 均以编译二进制常驻云端；Python 侧退居选股、面板与研究。工作区共 **18,338 行 / 6 个二进制 / 7 个 crate / 89 项单测**。
> **核心铁律**: 回测/研究侧 crate 必须与 Python 蓝本**逐笔同源**（`compare_rust_py.py` / `compare_rolling_rust_py.py` 门禁）；
> 实盘侧 crate 服从 `quant/docs/RUST_ENGINE_CONTRACT.md` 的强类型契约（`rust_contract_audit.py` 自动审计）。

---

## 一、生产二进制（云端 systemd / cron 运行）

### `bins/xnlh-real` — 实盘交易引擎（3,604 行，常驻内存 ~20MB）

| 模块 | 规模 | 职责 |
|:---|---:|:---|
| `engine.rs` | 1,810 | 双轨事件驱动主循环：WS 毫秒级出场风控 + 1s REST 兜底轨；UTC 整点拉新池内 K 线 → 门禁 → 突破评估 → 入场/出场 |
| `db.rs` | 642 | 账本写入：equity / position_snapshots（空仓也写 `__FLAT__`）/ shadow_state / trades / signals / signal_context / event_log（含归档清理）|
| `breaker.rs` | 490 | 熔断状态机：MDD 10% / 日亏 5% / 连亏 6 笔 / 12h 冷却 / 未注资时代重置 |
| `market_calendar.rs` | 115 | NYSE/NASDAQ + KRX 休市门禁（crypto 24/7 豁免）|
| `gate.rs` | 65 | 面包度门禁读取与拦截（fail-closed）|
| `alert.rs` / `lock.rs` / `pool.rs` / `config.rs` | 251 | Telegram 告警 / 进程锁 / 池解析 / 参数常量（单一事实源）|

**入场**: BreakoutFactor 开盘真突破（3h / wick 0.38 / body 0.55 / 纯 Mode B）；双向（`signal==±1`，`ALLOW_SHORT` 可降级只做多）；多空限价 IOC；跳空穿 SL 放弃入场；日桶去重；EOD/休市/满仓/视图降级/熔断/门禁全链拦截。
**出场**: EOD 硬清仓 > 结构止损兜底（R1，仅无交易所 SL 时）> SLTP 规则（固定止损 / 三段式保本 / 跟踪 / 止盈 8% / 超时 3h）。
**交易所侧保护**: 建仓即挂条件止损单（触发价 `min(3%, 结构止损)`、2% 滑点缓冲、cloid 幂等）；换防"先挂新后撤旧"；挂前扫残留 + 孤儿单反向清扫（2 轮确认）。
**账户**: 10 个 DEX 持仓聚合（429 节流）；2x cross→isolated 回退；builder-dex Asset ID 公式注入；权益 = 主 DEX → 现货 USDC 兜底（官方口径）。

### `bins/xnlh-ops` — 运维工具链（5,839 行，15 子命令）

| 类别 | 命令 |
|:---|:---|
| 门禁 | `breadth`（判定+拉新+落库，1,019 行）|
| 巡检 | `heartbeat`(628，数据新鲜度+告警) · `doctor`（交易所实况 vs 引擎状态 5 项交叉体检）· `signals`(273，信号频次/去重/方向分布/静默与单边检测) |
| 对账 | `reconcile`(464，链上 vs 本地快照，方向/成本价/cloid) · `fills`（交易所成交回报对账） |
| 报告 | `report`（每日交易报告 + Telegram） |
| 数据 | `refresh`(872，选股 K 线库拉新) · `features`（ATR 等上下文特征） |
| 选股孪生 | `evaluate`（滚动评估）· `score`（AssetScore v2 评分）· `rotate`（14D 轮换 + 单事务写池；已撤出生产 cron，见 DEC-20260919-03） |
| 双端对账 | `signal-parity` · `sltp-parity` |
| 应急 | `cancel-all`（列出/撤销交易所全部挂单） |

---

## 二、研究 / 回测 CLI（1,487 行）

| 二进制 | 职责 |
|:---|:---|
| `backtest-cli` | 单/多标的 SLTP 回测（默认取 `presets.BREAKOUT_V20` 权威参数）+ `--equity-out` 逐 bar 权益导出 |
| `rolling-cli` | 14D 滚动选股闭环回测（benchmark / portfolio 双模式 + 面包度门禁）|
| `portfolio-cli` | 组合级共享保证金资金曲线推演 |
| `hl-sync` | Hyperliquid 历史数据同步 |

---

## 三、Crates（7 个，7,335 行）

| Crate | 规模 | 说明 |
|:---|---:|:---|
| `hl-client` | 1,678 | HL REST+WS 客户端：下单/撤单/触发单/杠杆/元数据/成交回报、多 DEX 聚合、429 节流、符号归一+别名、builder-dex Asset ID 公式 |
| `portfolio-engine` | 1,820 | 组合层共享保证金、日桶去重、滚动窗口切分 |
| `universe-engine` | 1,861 | AssetScore v2 三层打分 + 七态状态机 + 写池（Python 生产配置的孪生）|
| `sltp-engine` | 1,007 | 出场状态机：`run()` 逐 bar（回测）/ `evaluate_exit()` 逐 tick（实盘）两入口，7 种出场类型 |
| `quant-core` | 464 | 校验型领域类型（`Price` / `Quantity` / `Symbol` / `ClientOrderId` / `Timestamp`）|
| `signal-builder` | 403 | 开盘突破信号 + session 分类（含成交量指纹兜底）+ 符号候选 |
| `quant-pyo3` | 102 | PyO3 桥：向 Python 研究暴露 `quant_rs`（14D 滚动回测 ~200ms 级）|

---

## 四、验证与对账

```bash
# 双引擎逐笔同源（Python vs Rust 全量历史）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_rust_py.py"
# 滚动选股/回测双端逐期对账（含同源前置校验）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_rolling_rust_py.py"
# 实盘 vs 回测逐笔对账（需本地 K 线库新鲜）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_trades.py --limit 15"
# 契约审计（实盘域强类型契约）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/rust_contract_audit.py"
```

---

## 五、编译与测试（WSL 环境）

```bash
# 全量单测 (89 项)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH/quant-rs bash -l -c "cargo test --workspace"

# 发布版二进制（xnlh-real / xnlh-ops / 回测 CLI / PyO3）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH/quant-rs bash -l -c "cargo build --release"

# PyO3 桥更新后需手动安装到 venv（见 quant/core/rust_accel.py 说明）
```

> 部署：实盘二进制走 `python quant/scripts/deploy_rust_binary.py`（脏树拒绝 + 部署前强制重建）；
> 运维工具单独替换可只 scp `xnlh-ops`（cron 调用、无常驻进程，引擎零重启）。
