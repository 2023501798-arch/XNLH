# XNLH — Quantitative Trading Platform

> V21.0 | 2026-08-20 | 面板 Freshness 过滤 + 拆单 PnL 修复 + 选股子项目

## 项目概述

美股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。

**当前状态:** Real 引擎运行中 (525 USDT, 2x 杠杆, SNDK 75% + SPCX 25%)

**策略版本:** v2.0 (dual_mode_1h)，冻结参数 2026-08-15

**选股子项目:** selection/ (板块轮动) + quant/selection/ (v3.0 选股雷达) — 独立于引擎，研究阶段，参数未冻结。

---

## 项目结构

```text
XNLH/
├── quant/
│   ├── trading/               # 核心交易引擎 (21 模块)
│   ├── backtest/              # 永续合约回测引擎 (SLTPEngine)
│   ├── research/              # 策略研究 (2 个 v2.0 基准脚本)
│   ├── selection/             # v3.0 选股雷达模块 (研究阶段)
│   ├── dashboard/             # Web 面板 (Flask + terminal_v6.html)
│   ├── scripts/               # 运维脚本 (3 个)
│   ├── data/                  # 数据工具 + DB
│   ├── docs/                  # 文档 (6 个活跃)
│   ├── config/                # 配置
│   ├── tests/                 # 测试
│   └── requirements.txt
├── selection/                 # 板块轮动选股子项目 (研究阶段)
├── options/                   # 币安欧式期权子项目 (已封存)
├── dca/                       # DCA 定投系统 (独立项目)
└── CLAUDE.md                  # 项目宪法
```

---

## 核心参数

| 参数 | 值 |
|------|-----|
| 策略 | dual_mode_1h (Mode A: 扫荡 + Mode B: 突破) |
| 标的 | SNDK (75%) + SPCX (25%) |
| 杠杆 | 2x (全仓) |
| 资金 | 525 USDT |
| 轮询间隔 | 10 秒 |
| 入场窗口 | UTC 14:00-16:00 (美股开盘) |
| 日桶去重 | 每标的每日一笔 |

---

## 快速开始

```bash
# 安装依赖
cd quant && pip install -r requirements.txt

# 准备 .env 文件
# BINANCE_API_KEY=xxx
# BINANCE_API_SECRET=xxx
# TELEGRAM_BOT_TOKEN=xxx
# TELEGRAM_CHAT_ID=xxx

# 启动实盘引擎 (服务器)
sudo systemctl start xnlh-real

# 启动面板
sudo systemctl start xnlh-dashboard
```

---

## 关键文档

- [CLAUDE.md](../CLAUDE.md) — 项目宪法与工作原则
- [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) — 策略参数、信号逻辑、服务管理
- [docs/DECISIONS.md](docs/DECISIONS.md) — 设计决策记录
- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — 回测方法论
- [docs/ROADMAP.md](docs/ROADMAP.md) — 路线图
- [docs/HYGIENE.md](docs/HYGIENE.md) — 仓库卫生规范

---

> **Status**: LIVE TRADING — xnlh-real active on 8.219.7.110 (阿里云新加坡, 2026-08-29 迁入; 腾讯旧机已退役)
> **面板**: 旧版 terminal_v6.html, Data Freshness 只看交易标的 (SNDK/SPCX)
