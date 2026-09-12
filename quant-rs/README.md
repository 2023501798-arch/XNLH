---
doc_id: MOD-010
title: Rust 孪生高性能量化超算核心
type: module
status: active
owner: quant-team
created_utc: 2026-09-02T00:00:00Z
updated_utc: 2026-09-11T06:30:00Z
supersedes: null
related:
  - quant/README.md
---

# quant-rs — Rust 孪生高性能量化超算核心

> **版本定位**: XNLH 平台的纯 Rust 高性能并行回测与信号计算核心，负责微秒级信号推演、大规模走步盲测加速与 PyO3 原生 Python 绑定。  
> **核心铁律**: 必须与 Python 主引擎（`quant/backtest/` 与 `quant/trading/`）保持 100% 逐笔浮盈浮亏与净值同源（通过 `compare_rust_py.py` 严格校验）。

---

## 🏛️ 一、架构设计与提速效果

```
                           Python 顶层环境 (XNLH CLI / 研究脚本)
                                             │
                                             ▼
                               ┌───────────────────────────┐
                               │  quant-pyo3 (PyO3 桥接层)  │
                               └─────────────┬─────────────┘
                                             │
      ┌──────────────────────────────────────┼──────────────────────────────────────┐
      ▼                                      ▼                                      ▼
┌──────────────┐                       ┌──────────────┐                       ┌──────────────┐
│signal-builder│                       │ sltp-engine  │                       │universe-engine
│(双模态与因子)│                       │(状态机与费率)│                       │(走步滚动切片)│
└──────┬───────┘                       └──────┬───────┘                       └──────┬───────┘
       │                                      │                                      │
       └──────────────────────────────────────┼──────────────────────────────────────┘
                                              │
                                       ┌──────▼───────┐
                                       │  quant-core  │  (统一数据结构、K线模型、UTC对齐)
                                       └──────────────┘
```

- **回测性能飞跃**: 14 天滚动走步回测总耗时由 Python 端约 20~40 秒**大幅压缩至 163 毫秒（提速 80x 以上）**，使得百组参数平原扫描与多因子截面分析可在秒级完成。
- **内存零开销**: 采用纯栈内存与紧凑连续切片存储，消除 Python 频繁 GC 与对象包装开销。

---

## 📦 二、工作空间与 Crates 架构

| Crate 目录 | 功能说明与依赖关系 |
|:---|:---|
| **`crates/quant-core`** | 核心数据模型：`OhlcvBar`、`TradeEvent`、`ExitType`、`Direction` 与时间戳统一解析。 |
| **`crates/signal-builder`** | 纯 Rust 编写的开盘双模态脉冲因子与通用技术特征计算引擎（无前视时序对齐）。 |
| **`crates/sltp-engine`** | 高保真永续合约回测引擎：支持动态保本损 (Plan C 1.5%)、硬止损 (3%)、超时出场与多档滑点手续费。 |
| **`crates/universe-engine`** | 自适应资产池切片与 14D 走步盲测驱动器，支持 Breadth Gate 动态开仓拦截。 |
| **`crates/portfolio-engine`** | 投资组合级多标的共享保证金资金曲线推演。 |
| **`crates/quant-pyo3`** | PyO3 扩展模块：向 Python 暴露原生绑定模块 `quant_rs`，供 Python 脚本无缝直调。 |
| **`bins/`** | 独立 CLI 工具集 (`backtest-cli`, `rolling-cli`, `portfolio-cli`, `hl-sync`)。 |

---

## 🔍 三、同源一致性对账验证

Rust 引擎并非独立策略，而是 Python 引擎的超算镜像。系统提供自动化对账工具：
```bash
# 验证 Python vs Rust 双引擎在全量历史 K 线上的每笔交易方向、成交价与 PnL 完全一致
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_rust_py.py"
```

---

## 💻 四、编译与测试标准命令 (WSL 环境)

```bash
# 1. 运行 Rust 工作空间全量单测 (13 tests)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH/quant-rs bash -l -c "cargo test --workspace"

# 2. 编译发布版二进制与 PyO3 动态链接库
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH/quant-rs bash -l -c "cargo build --release"

# 3. 运行 Rust 独立回测 CLI 验证基线
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH/quant-rs bash -l -c "cargo run --release -p rolling-cli"
```
