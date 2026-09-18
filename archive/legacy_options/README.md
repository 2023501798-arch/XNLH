---
doc_id: MOD-011
title: 欧式期权量化子项目手册
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-08-20T00:00:00Z
supersedes: null
related:
  - options/STRATEGY_GUIDE.md
---

# XNLH Options — 币安欧式期权量化子项目

> Phase 2 完成 | 数据管道 + IV 分析 + BS 定价 + 回测引擎 (纯本地开发, 无实盘)

---

## 一、项目定位

XNLH 主项目的期权量化子项目，专注 **币安欧式期权** (eapi.binance.com)。

- **标的**: BTC, ETH, BNB, SOL, XRP, DOGE, XAU(黄金), XAG(白银)
- **结算**: USDT (线性，与主项目永续合约一致)
- **数据**: 公开 API 无需认证，交易需币安期权权限

---

## 二、与主项目 (quant/) 的关系

| 维度 | quant/ (永续合约) | options/ (欧式期权) |
|------|-------------------|---------------------|
| 标的 | universe 选股池 (DRAM/KORU/LITE/ORCL/SAMSUNG) | BTC, ETH 期权 |
| 回测引擎 | `SLTPEngine` (线性盈亏) | `OptionsBacktestEngine` (非线性, BS) |
| 信号 | -1/0/1 方向信号 | `OptionPosition` 多腿组合 |
| 定价 | 直接用 OHLCV | BS 模型 + IV 曲面 |
| 状态 | 阿里云生产运行 (2x 杠杆) | 纯本地开发中, 无服务器实盘 |
| 共享 | `.env` API Key | `.env` API Key |

两个系统**完全独立**，回测引擎不共用，信号函数不共用。唯一共享的是 `.env` 中的币安 API Key。

---

## 三、模块架构 (标准 Package)

```text
options/
├── config.py              # 全局配置 (API, 数据路径, 默认参数)
├── client/                # 币安期权 API 客户端 (公开+认证端点)
├── pricing/               # Black-Scholes 定价 + Greeks + IV 反推
├── analysis/              # IV 分析 (Smile/Skew/Term/Rank)
├── backtest/              # 逐日事件驱动回测引擎 (7 种多腿策略)
│   ├── engine.py          # 回测循环
│   ├── position.py        # 多腿持仓管理 (OptionLeg + OptionPosition)
│   ├── iv_surface.py      # IV 曲面模拟 (FLAT/HV_PREMIUM/SMILE)
│   ├── margin.py          # 保证金计算 (币安规则)
│   ├── stats.py           # 统计报告 (Sharpe/MaxDD/Greeks 分解)
│   ├── strategies.py      # 7 种内置策略信号 (回测/实盘共用)
│   └── verify.py          # 引擎验证脚本
├── data/                  # 数据存储 (options.db)
├── scripts/               # 辅助脚本
└── archive/               # 历史归档
```

---

## 四、快速上手与回测示例

```python
from options.backtest import OptionsBacktestEngine
from options.backtest.strategies import signal_long_call, signal_short_strangle

# 1. 初始化引擎
engine = OptionsBacktestEngine(initial_capital=10000)

# 2. 运行回测 (详见 backtest/verify.py)
```

---

## 五、铁律与注意事项

1. **策略信号回测/实盘同一函数** — `strategies.py` 是唯一事实源
2. **时区全 UTC** — 数据库字段严禁出现 +08:00
3. **关键状态写 DB** — 变更后下一行代码持久化
4. **实盘第一行获取进程锁**
5. **本地开发受限应对** — `fapi.binance.com` 本地受限需开梯子或使用 DB 存储历史数据
