# XNLH Architecture

> 最后更新: 2026-07-16

## 系统定位

Shadow交易验证平台 → Production实盘系统

## 当前架构

```
┌─────────────────────────────────────────────────────────┐
│                    XNLH Trading Platform                  │
├─────────────────────────────────────────────────────────┤
│                                                           │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐            │
│  │ 数据层   │──→│ 因子层   │──→│ 信号层   │            │
│  │ alpha_os │   │ trading/ │   │ trading/ │            │
│  │ _db      │   │ alpha_   │   │ engine   │            │
│  └──────────┘   │ engine   │   └──────────┘            │
│       │         └──────────┘        │                   │
│       ▼              │              ▼                   │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐            │
│  │ 风控层   │   │ 执行层   │   │ 监控层   │            │
│  │ trading/ │   │ trading/ │   │ trading/ │            │
│  │ risk     │   │ exchange │   │ monitor  │            │
│  └──────────┘   └──────────┘   └──────────┘            │
│                                                           │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐            │
│  │ Dashboard│   │ Telegram │   │ Backup   │            │
│  │ :5002    │   │ Alert    │   │ 每天3点  │            │
│  └──────────┘   └──────────┘   └──────────┘            │
└─────────────────────────────────────────────────────────┘
```

## 数据流

```
Binance API (每5分钟)
    │
    ▼
alpha_os.db (OI 1H + OHLCV 1H)
    │
    ▼
Alpha Engine (oi_val_chg_24h, 20%分位阈值)
    │
    ▼
Portfolio Manager (IC加权)
    │
    ▼
Risk Controller (TP/SL/Trail/MaxHold)
    │
    ▼
Order Manager (防重复/防冲突)
    │
    ▼
Shadow Exchange (虚拟成交)
    │
    ▼
trading_log.db (信号/意图/订单/交易/权益)
    │
    ▼
Dashboard + Telegram
```

## 关键参数

| 参数 | 值 |
|------|-----|
| 因子 | oi_val_chg_24h |
| 信号阈值 | 20%分位 |
| TP | 5% |
| Trail SL | 4% |
| Fixed SL | 5% |
| MaxHold | 24h |
| 分配 | IC加权 |
| 手续费 | 0.07% |
