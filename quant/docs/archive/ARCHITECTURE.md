# XNLH Architecture

> 最后更新: 2026-08-04 (V14)

## 系统定位

**Quantitative Trading Platform** — Alpha发现、验证、Shadow交易、实盘执行的一体化平台

## 当前架构

```
┌─────────────────────────────────────────────────────────────┐
│                    XNLH Trading Platform                      │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐                │
│  │ 数据层   │──→│ 因子层   │──→│ 信号层   │                │
│  │ alpha_os │   │ trading/ │   │ trading/ │                │
│  │ _db      │   │ alpha_   │   │ engine   │                │
│  └──────────┘   │ engine   │   └──────────┘                │
│       │         └──────────┘        │                        │
│       ▼              │              ▼                        │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐                │
│  │ 风控层   │   │ 执行层   │   │ 监控层   │                │
│  │ trading/ │   │ trading/ │   │ trading/ │                │
│  │ risk     │   │ exchange │   │ monitor  │                │
│  └──────────┘   └──────────┘   └──────────┘                │
│       │              │              │                        │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐                │
│  │ 回撤监控 │   │ 订单管理 │   │ 告警     │                │
│  │ drawdown │   │ order_   │   │ alert    │                │
│  │ _monitor │   │ manager  │   │ (Telegram)│                │
│  └──────────┘   └──────────┘   └──────────┘                │
│                                                               │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐                │
│  │ Dashboard│   │ Agent Hub│   │ Backup   │                │
│  │ :5002    │   │ 多Agent  │   │ 每天3点  │                │
│  └──────────┘   └──────────┘   └──────────┘                │
└─────────────────────────────────────────────────────────────┘
```

## 数据流

```
Binance API (每5分钟)
    │
    ▼
alpha_os.db (OI 1H + OHLCV 1H)
    │
    ▼
Alpha Engine (oiv_chg_6h, 20%分位阈值)
    │
    ▼  (永远返回真实信号 LONG/SHORT/FLAT)
    │
Trading Engine run_cycle() (每10秒)
    │
    ├─→ FLAT 信号 → 有持仓则平仓 (不被去重)
    ├─→ 反转信号 → 原子平仓+开新仓 (豁免去重)
    └─→ 新开仓   → 检查去重锁 → 下单 → 保存锁
    │
    ▼
Risk Controller (TP=5%, SL=5%, Trail=4%, MaxHold=24h)
    │
    ▼
Order Manager (防重复/防冲突/扫尾保证金)
    │
    ▼
Exchange Adapter (CCXT → Binance Futures, 1x杠杆全仓)
    │
    ▼
trading_log.db (信号/订单/交易/权益/事件日志)
    │
    ▼
Dashboard + Telegram
```

## 关键参数

| 参数 | 值 |
|------|-----|
| 因子 | oiv_chg_6h (OI 6小时变化率) |
| 信号阈值 | 20%分位 (80th=LONG, 20th=SHORT) |
| TP | 5% |
| Trail SL | 4% |
| Fixed SL | 5% |
| MaxHold | 24h |
| 杠杆 | 1x (全仓) |
| 交易所 | Binance Futures |
| Universe | BTC, HYPE, ZEC |
| 轮询间隔 | 10秒 |
| 信号周期 | 6H (UTC 00:00, 06:00, 12:00, 18:00) |

## 进程架构

| 进程 | 服务名 | 频率 | 功能 |
|------|--------|------|------|
| TradingEngine | xnlh-real | 10秒 | 实盘交易主循环 |
| DataCollector | xnlh-data | 5分钟 | OHLCV/OI/Funding 采集 |
| Dashboard | xnlh-dashboard | 持续 | Web面板 (端口5002) |
| DCA | dca | 持续 | DCA定投 (暂停) |

## 数据库

| 数据库 | 内容 | 路径 |
|--------|------|------|
| alpha_os.db | OI + OHLCV (1H) | /opt/xnlh/data/ |
| trading_log.db | 交易日志+状态 | /opt/xnlh/data/ |
| funding_binance.db | 资金费率 | /opt/xnlh/data/ |
