# XNLH 系统报告

> 更新: 2026-08-04 (V14)

## 系统状态

```
实盘交易: 运行中 (Real Mode)
服务器: 43.160.193.84
引擎: xnlh-real (每10秒轮询, systemd 管理)
交易所: Binance Futures (1x杠杆, 全仓)
Universe: BTC, HYPE, ZEC
因子: oiv_chg_6h (OI 6小时变化率)
```

## 实盘统计 (截至 2026-08-04)

| 指标 | 值 |
|------|-----|
| 起始资金 | 547.4 USDT (2026-08-02) |
| 当前权益 | ~528 USDT |
| 回撤 | ~3.4% |
| 已平仓交易 | ~72 笔 |
| 胜率 | ~45% |
| 累计已实现 PnL | +1.40 USDT (8/3: +3.91, 8/4: -2.51) |
| Kill Switch | 未触发 |
| Peak Equity | 532.54 USDT |

## 回测结果 (2025.06.01 → 2026.07.31, 标准CLI复利)

| 指标 | 值 |
|------|-----|
| 14个月复利终值 | $174,730.96 (+31,843.50%) |
| 总交易笔数 | 1,177 笔 |
| 整体胜率 | 70.6% (831胜 346负) |
| 最大回撤 | ~19% ($207,994 → ~$168K) |
| 引擎 | SLTPEngine (fee=0.05%, slippage=0.01%) |

## Bug 修复历程

| 版本 | 数量 | 关键修复 |
|------|------|----------|
| V11 | 11 | 基础架构修复 |
| V12 | 14 | API失败语义/熔断可靠性/peak_equity覆盖/UTC统一 |
| V13 | 2 | sync_dashboard_state双写/乱码注释 + P0-CRITICAL信号/日志/面板检修 |
| V14 | 2 | P1-F去重锁时序 + P1-C check_exits独立异常 |
| **总计** | **29** | |

## 服务器状态

```
xnlh-real: active (每10秒)
xnlh-data: active (每5分钟)
xnlh-dashboard: active (端口5002)
dca: active (暂停)

日志:
  /opt/xnlh/data/logs/trading.log
  /opt/xnlh/data/logs/dashboard.log
  /opt/xnlh/data/logs/datacollect.log

备份: 每天凌晨3点, 保留7天
告警: Telegram (信号/开仓/平仓/错误/每日报告)
```

## 当前持仓

```
ZEC SHORT (entry=482.74, SL=506.88, TP=458.60)
```

## 下一步

```
Phase E (当前): 实盘运行, 监控每个6H信号窗口
Phase F: 实盘跑2-4周后评估
  - 对比实盘 vs 回测信号匹配率
  - 评估实际 PnL vs 预期 PnL
  - 一致 → 增加资金; 不一致 → 暂停排查
```
