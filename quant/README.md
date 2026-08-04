# XNLH AlphaOS — Quantitative Trading Platform

> Version: V14 (Live Trading)  
> Last Updated: 2026-08-04  
> Factor: oiv_chg_6h (OI 6-Hour Change Rate)  
> Universe: BTC, HYPE, ZEC  
> Exchange: Binance Futures (1x Leverage, Cross Margin)  

---

## 项目概述

XNLH 是一个面向机构级加密货币永续合约交易的量化平台，提供从数据采集、因子计算、信号生成、订单执行到监控与回测的完整闭环。

**当前状态:** 实盘运行中 (Real Mode), 起始资金 547.4 USDT (2026-08-02 上线)

---

## 项目结构

```text
d:\XNLH\
├── CLAUDE.md                           # 项目宪法 (V14)
├── quant/
│   ├── trading/                        # 实盘交易引擎
│   │   ├── engine.py                   # 主循环 (mode='real'/'shadow')
│   │   ├── alpha_engine.py             # 因子计算 (调用 build_signal)
│   │   ├── signal_builder.py           # 信号生成 (物理同源, 唯一入口)
│   │   ├── portfolio.py                # IC加权分配
│   │   ├── risk.py                     # 风控 (TP/SL/Trail/MaxHold)
│   │   ├── order_manager.py            # 订单管理
│   │   ├── exchange.py                 # 实盘交易所适配 (Binance)
│   │   ├── shadow_exchange.py          # Shadow模拟交易所
│   │   ├── drawdown_monitor.py         # 回撤监控 + Kill Switch
│   │   ├── monitor.py                  # 监控记录
│   │   ├── strategy_config.py          # 策略参数配置
│   │   └── alert.py                    # Telegram告警
│   ├── alpha_os/                       # 数据采集与特征计算
│   │   ├── run.py                      # 主入口
│   │   ├── live_data.py                # OHLCV/OI/Funding 采集
│   │   ├── live_feature.py             # 特征计算
│   │   └── live_alpha.py               # Alpha信号
│   ├── backtest/                       # 回测引擎
│   │   ├── engine.py                   # SLTPEngine
│   │   └── backtest_cli.py             # 标准回测CLI
│   ├── dashboard/                      # Web面板 (Flask)
│   │   ├── app.py                      # API
│   │   └── templates/                  # HTML模板
│   ├── config/settings.py              # 集中配置
│   ├── agent_hub/                      # 多Agent通信系统
│   ├── docs/                           # 文档
│   └── control.py                      # 中央控制台
├── dca/                                # DCA定投系统 (暂停)
└── data/                               # 数据库 (服务器)
```

---

## 核心参数

| 参数 | 值 |
|------|-----|
| 因子 | oiv_chg_6h (OI 6小时变化率) |
| 信号阈值 | 20%分位 (80th=LONG, 20th=SHORT) |
| TP | 5% |
| SL | 5% |
| Trail | 4% |
| MaxHold | 24h |
| 杠杆 | 1x (全仓) |
| 轮询间隔 | 10秒 |
| 信号周期 | 6H (UTC 00:00, 06:00, 12:00, 18:00) |

---

## 快速开始

```bash
# 安装依赖
cd quant && pip install -r requirements.txt

# 准备 .env 文件
# BINANCE_API_KEY=xxx
# BINANCE_API_SECRET=xxx
# DASHBOARD_USER=xxx
# DASHBOARD_PASS=xxx

# 全量回测
python backtest/backtest_cli.py --start 2025-06-01 --end 2026-07-31 --mode both

# 启动数据采集
python alpha_os/run.py --live

# 启动实盘引擎 (服务器)
sudo systemctl start xnlh-real

# 启动面板
sudo systemctl start xnlh-dashboard
```

---

## 关键文档

- [CLAUDE.md](../../CLAUDE.md) — 项目宪法与工作原则
- [docs/SYSTEM_REPORT.md](docs/SYSTEM_REPORT.md) — 系统状态报告
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 架构设计
- [docs/strategy_spec.md](docs/strategy_spec.md) — 策略规格
- [docs/deployment.md](docs/deployment.md) — 部署指南
- [docs/handoffs/](docs/handoffs/) — Agent交接文档

---

## Bug 修复历程

| 版本 | 数量 | 关键修复 |
|------|------|----------|
| V11 | 11 | 基础架构修复 |
| V12 | 14 | API失败语义/熔断/peak_equity/UTC统一 |
| V13 | 2+P0 | sync双写/乱码 + 信号/日志/面板全面检修 |
| V14 | 2 | 去重锁时序 + check_exits异常隔离 |
| **总计** | **29** | |

---

> **Status**: LIVE TRADING — xnlh-real active on 43.160.193.84
