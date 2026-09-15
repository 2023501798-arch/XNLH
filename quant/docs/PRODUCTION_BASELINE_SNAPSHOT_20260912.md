---
doc_id: REP-008
title: 生产基线清单快照 (已由 STATUS.md 接管)
type: log
status: deprecated
owner: quant-team
created_utc: 2026-09-10T00:00:00Z
updated_utc: 2026-09-11T06:58:00Z
supersedes: null
related:
  - quant/docs/STATUS.md
---

# XNLH 生产基线清单快照 (Production Baseline Snapshot)

> **状态说明**: 割接前冻结副本，已由 [STATUS.md](STATUS.md) 接管，本文档不维护。  
> **归档日期**: 2026-09-10 (周六迁移前最终冻结)  

---

## 一、系统配置矩阵

| 模块 | 参数 / 规则 | 事实源文件 | 说明与备注 |
|---|---|---|---|
| **代码版本** | Commit `3b74c254b0` + HL 迁移适配补丁 | `git rev-parse HEAD` | Python 3.12, WSL Ubuntu-24.04 |
| **选股轮动** | **AssetScore v2** (LongTerm rank + Recent eliminate + ATR chain reorder) | `quant/universe/config.py` | 14 天滚动重排，Top 5 动态池 |
| **流动性门禁** | Spread <= 20 bps, 前 5 档深度 >= \$2,000, 1000U 吃单滑点 <= 0.15% | `quant/scripts/audit_hl_liquidity.py` | 割接日现测，人工核准入池 |
| **市场宽度门控** | 纯股票雷达 (排除 Crypto)，MA20 站上比例 >= 30% | `quant/scripts/check_breadth.py` | 冰点区拦截开仓 |
| **信号逻辑** | **纯 Mode B 实体真突破 (Mode A 扫荡已下线停用: enable_sweep=False)** | `quant/trading/signal_builder.py` | 回测与实盘共用同源函数 |
| - Mode A 参数 | `wick_threshold = 0.38` (已停用: enable_sweep=False, 实证拉大回撤且低胜率) | 同上 | 默认不触发 |
| - Mode B 参数 | `body_threshold = 0.55`, 突破开盘首根 Range High/Low, 顺 EMA9 | 同上 | 初始 SL: 信号 bar 开盘价 ±0.3% |
| **交易时钟** | **美股**: UTC 13-20 (入场 14/15/16, EOD 20:00 强制清仓)<br>**韩股**: UTC 00-06 (入场 01/02/03, EOD 06:00 强制清仓) | 同上 | 全程使用 UTC，周末休市前全平仓 |
| **退出风控** | 三段式保本状态机 + 固定硬止损 | `quant/trading/exit_rules.py` | |
| - 保本启动 | `be_threshold = 0.015` (浮盈峰值曾达 +1.5% 时启动) | `quant/trading/strategy_config.py` | 锁定在成本 +0.2% 覆盖费用 |
| - 移动止损 | `trailing_sl = 0.015` (回撤 1.5% 触发) | 同上 | |
| - 最大持仓 | `max_hold = 3` (3 根 1H Bar 超时平仓) | `quant/backtest/presets.py` | |
| **仓位与杠杆** | 账户固定杠杆 `LEVERAGE = 2.0x` | `quant/trading/strategy_config.py` | |
| - 单标的权重 | `weight = 0.20` (保证金预算占比 20%) | `quant/trading/portfolio_manager.py` | 单标的名义敞口 = 20% × 2.0 = 40% |
| - 组合约束 | `max_portfolio_exposure = 1.0`, 最大并发 5 只 (满额并发) | 同上 | 全组合名义敞口上限 200% (5 × 20% × 2.0x) |
| **交易成本** | Taker: 0.05%, Maker: 0.02%, 单边滑点: 0.03% | `quant/backtest/presets.py` | 单次往返保底摩擦按 0.16% 估算 |

---

## 二、回测与实盘已知待确认项 (明确记录在案，不擅自“修改”)

1. **峰值更新时差 (Peak Price Lag)**:
   - **回测**: `peak_price` 仅在每根 1H Bar 闭合时根据上一根 Bar 更新 (`df['high'].iloc[i-1]`)。
   - **实盘**: 盘中 Tick 级实时更新 `peak_price`。
   - **处理原则**: 保持当前现状，严禁为了让回测好看而篡改实盘，也严禁未经多版本检验直接调整实盘保本线。

2. **同一 Bar 内冲突处理**:
   - **回测**: 强制先判定止损（`l <= stop_price`），未命中才判定止盈（最差路径假定）。
   - **实盘**: 由交易所撮合与秒级心跳决定。
