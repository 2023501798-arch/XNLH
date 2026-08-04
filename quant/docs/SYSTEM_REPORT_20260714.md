# XNLH 系统全景报告 (历史快照)

> 最后更新: 2026-07-14
> **注意: 本文档为历史快照, 反映 V4 时期的系统状态。当前系统请参阅 SYSTEM_REPORT.md (V14)**

---

## 一、系统定位 (V4 时期)

**Alpha Research Platform** — 持续发现、验证、维护 Alpha 的量化研究平台

- 资金: 470 USDT
- 交易所: OKX (后迁移至 Binance Futures)
- 标的: 加密货币 (BTC/ETH/SOL/HYPE/ZEC) + 美股代币 (后精简为 BTC/HYPE/ZEC)

---

## 二、数据资产 (V4 时期)

| 数据库 | 大小 | 内容 | 频率 | 时间跨度 |
|--------|------|------|------|----------|
| `binance_metrics.db` | 279MB | OI、大户多空比、Taker买卖比 | 5min | BTC/ETH 4.5年, 11币种 |
| `features.db` | 228MB | 预计算特征 (50+列) | 1H | BTC/ETH 56k小时 |
| `clean_data.db` | 20MB | OHLCV K线 | 1H | 17标的 |
| `orderbook*.db` | 4x330MB | 盘口快照 | 10s | 5天 |
| `funding_binance.db` | 2MB | 资金费率 | 8H | BTC/ETH/SOL 6.5年 |
| `fng.db` | 0.1MB | 恐贪指数 | 日线 | 5.5年 |
| `alpha_registry.db` | 0.1MB | Alpha注册表 | - | 185个alpha |

---

## 三、V4 → V14 演进历程

| 版本 | 时期 | 关键变化 |
|------|------|----------|
| V4 | 2026-07 | OKX, Shadow模式, 多标的, 多策略 |
| V11 | 2026-08 | Binance Futures, 实盘准备, 11个基础bug修复 |
| V12 | 2026-08 | 14个深度审计修复 |
| V13 | 2026-08 | 信号/日志/面板全面检修 |
| V14 | 2026-08 | P1-F去重锁 + P1-C异常隔离, 实盘运行中 |

---

## 四、历史模块清单 (V4 时期, 部分已归档)

### 已归档/重构
- `quant/execution/` → 已重构为 `trading/exchange.py` + `trading/order_manager.py`
- `quant/shadow/` → 已重构为 `trading/shadow_exchange.py`
- `quant/strategies/btc_trend/` → 已废弃, 当前使用 oiv_chg_6h 因子
- `quant/research/alpha_factory/` → 部分归档

### 当前活跃模块 (V14)
- `quant/trading/` — 实盘交易引擎 (engine, alpha_engine, risk, exchange, monitor 等)
- `quant/alpha_os/` — 数据采集与特征计算
- `quant/backtest/` — 回测引擎 (SLTPEngine)
- `quant/dashboard/` — Web面板 (Flask)
- `quant/config/` — 集中配置
- `quant/agent_hub/` — 多Agent通信系统

---

## 五、历史 4-Gate 验证标准 (已升级为 5-Gate + 9-Gate)

### 因子验证 (5-Gate)
```
Gate 1: 统计显著性 (IC, 置换检验, ICIR)
Gate 2: 经济意义 (分位收益, PF, 胜率)
Gate 3: 稳健性 (Walk-Forward, 费用敏感性)
Gate 4: 衰减 (IC半衰期)
Gate 5: 独立性 (相关性, 增量IC)
```

### 回测审计 (9-Gate)
```
Gate 1-4: 数据/信号/执行/PnL完整性
Gate 5-6: 随机审计/压力测试
Gate 7-9: 双轨回放/基准/参数稳定性
```

---

> 本文档作为历史参考保留。当前系统状态请参阅 `SYSTEM_REPORT.md`。
