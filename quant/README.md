# XNLH — Quantitative Trading Platform

> V26.4.11 | 2026-09-04 | 市场休市日历防御门禁 (Holiday Guard: NYSE/NASDAQ + KRX 官方休市日开仓拦截, 存量止盈止损照跑) + 废弃归档清理 (archive 移出工作区全量封存于 Git 提交库, 瘦身 252MB) + 门禁与测试用例同步 (101 tests 全绿)

## 项目概述

美股/韩股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。

**当前状态:** Real 引擎运行中 (阿里云新加坡 8.219.7.110, 权益 507.97 USDT, 2x 杠杆, Breadth Gate ON 拦新开仓中)

**策略版本:** v2.0 (dual_mode_1h)，冻结参数 2026-08-15

**选股子项目:** `quant/universe/` (AssetScore v2 三层选股, 已冻结: Top 5 + 14D 轮换)。官方唯一全自动盲测基线: **+9.07% ($500 → $545.34)**。

**历史弃用 (勿恢复):** OI 因子策略、LLM 交易引擎、v3.0 金字塔选股、板块轮动选股、terminal 终端 — 均已永久封存于 Git 历史提交。

---

## 项目结构

```text
XNLH/
├── quant/
│   ├── run_real.py            # 实盘引擎入口 (flock 锁 + 池 fail-closed 装载 + BarWatch 哨兵)
│   ├── trading/               # 核心交易引擎 (24 模块: engine/signal_builder/alpha_engine/
│   │                          #   risk/order_manager/pool_bridge/state/drawdown_monitor/exit_rules ...)
│   ├── universe/              # AssetScore v2 选股引擎 (已冻结, universe.db, 14D 轮换)
│   ├── backtest/              # SLTPEngine 回测引擎 + presets.py (冻结参数唯一事实源)
│   ├── research/              # 策略研究基准脚本
│   ├── dashboard/             # Web 面板 (Flask :5002, terminal_v6.html)
│   ├── scripts/               # 18 个标准化运维与检验脚本 (deploy/healthcheck/compare_trades ...)
│   ├── data/                  # 数据工具 + 生产库 (alpha_os 206标的 / stock_perp / trading_log)
│   ├── config/                # paths / settings / session_detect / symbol_pool / market_calendar
│   ├── tests/                 # 单元与集成测试套件 (101 tests, 2026-09-04 全绿)
│   └── docs/                  # 6 份核心活文档 + reports/ 历史报告归档
├── quant-rs/                  # Rust 孪生引擎 (signal-builder + sltp-engine, 80x 提速, 逐笔同源对账)
├── options/ + options-rs/     # 期权子系统 (已封存, 未验收, 勿引用其结论)
├── dca/                       # DCA 定投系统 (独立项目, 休眠, 未随腾讯机迁移)
├── CLAUDE.md / AGENTS.md      # 项目宪法 + WSL 执行铁律
```

---

## 核心参数 (权威源: trading/strategy_config.py + backtest/presets.py)

| 参数 | 值 |
|------|-----|
| 策略 | dual_mode_1h v2.0 (模态A: 影线扫荡>38% / 模态B: 实体突破>55%) |
| 标的 | 选股桥接驱动, 当前池 DRAM/KORU/LITE/ORCL/SAMSUNG 各 20% (14D 轮换) |
| 杠杆 | 2x (CROSS 全仓) |
| 出场 | 动态SL=极值±0.3% (优先) / 固定SL 3% / Trail 1.5% / TP 15% / 超时 3h / EOD 硬清仓 |
| 时段 | 美股 13-20 UTC (入场窗 14-16) / 韩股 0-6 UTC (入场窗 1-3, EOD 06:00) |
| 去重 | 日桶: 每标的每日一笔, 反转豁免 |
| 并发 | max_positions=5 (池内信号全接) |
| 熔断 | MDD 10% / 日亏 5% / 连亏 6 笔 / 健康分<40, 冷却 12h |
| 门禁 | Preflight (每日 13:30) + Breadth Gate (周二判定) + Holiday Guard (法定休市拦截) |

---

## 运行环境 (铁律)

所有测试/回测/脚本必须在 **WSL (Ubuntu-24.04)** 执行，禁止 Windows PowerShell/CMD 裸跑：

```bash
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "<命令>"
```

```bash
# 官方唯一标准滚动回测
python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14

# 全系统体检 / 代码门禁
python quant/scripts/healthcheck.py
python quant/scripts/code_check.py
```

---

## 关键文档

- [CLAUDE.md](../CLAUDE.md) — 项目宪法、更新日志、上下文地图
- [AGENTS.md](../AGENTS.md) — WSL 执行铁律与标准命令
- [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) — 服务器、服务管理、策略参数、信号流程、应急
- [docs/DECISIONS.md](docs/DECISIONS.md) — 架构决策台账 (DEC-001 ~) + 故障复盘
- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — 回测方法论、验证体系、工程卫生
- [docs/ROADMAP.md](docs/ROADMAP.md) — 路线图、观察期评审点 (09-23)
- [docs/BACKTEST_ARCHITECTURE.md](docs/BACKTEST_ARCHITECTURE.md) — 回测架构与物理同源规范
- [universe/README.md](universe/README.md) — AssetScore v2 模块清单 + 盲测基线

---

> **Status**: LIVE TRADING — xnlh-real active on 8.219.7.110 (阿里云新加坡, 2026-08-29 迁入; 腾讯旧机已退役)
> **面板**: terminal_v6 @ :5002 (唯一作战面板; 含服务区 Breadth Gate 状态行)
