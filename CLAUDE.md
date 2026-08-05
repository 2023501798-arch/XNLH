# XNLH — Quantitative Trading Platform

> 最后更新: 2026-08-05 (V15)

---

## 项目定位

**Quantitative Trading Platform** — Alpha发现、验证、Shadow交易、实盘执行的一体化平台

---

## 当前状态

**实盘运行中 (Real Mode):**
- 服务器: 43.160.193.84
- 引擎: `xnlh-real` (每10秒轮询, systemd 管理)
- 因子: oiv_chg_6h (OI 6小时变化率)
- Universe: BTC, HYPE, ZEC
- 信号: 20%分位阈值 (80th=LONG, 20th=SHORT)
- 出场: TP=5%, Trail=4%, SL=5%, MaxHold=24h
- 起始资金: 547.4 USDT (2026-08-02 上线)
- 当前权益: ~532 USDT (回撤 ~2.8%)
- 交易所: Binance Futures (1x杠杆, 全仓)

**实盘统计 (截至 2026-08-05):**
- 已平仓交易: 66 笔 (33胜/33负, 胜率 50%)
- 累计已实现 PnL: -6.65 USDT (含早期bug磨损期)
- 8/5 已实现 PnL: -2.72 USDT (ZEC SHORT 平仓后重新 LONG)
- ZEC LONG 持仓中 (entry=499.74, TP=524.727, SL=474.753, 浮盈+2.62%)

**深度审计 (2026-08-05):**
- 累计修复 30 个 Bug (V11: 11个 + V12: 14个 + V13: 2个 + V14: 2个 + V15: 1个)
- V12 修复: API失败语义/熔断可靠性/peak_equity覆盖/UTC统一/配置版本检测/对账准确性
- V13 修复: sync_dashboard_state()双写DB/乱码注释修复
- V14 修复: P1-F 去重锁移到下单后(防止下单失败锁死周期) + P1-C check_exits独立try/except(防止run_cycle失败时TP/SL无人监控)
- V15 修复: /api/factors 缺少 sys.path.insert 导致重启后首次调用 500
- 涉及文件: exchange.py, engine.py, drawdown_monitor.py, models.py, health.py, strategy_config.py, shadow_exchange.py, dashboard/app.py
- 信号去重/日志合理化/面板显示修复 (P0-CRITICAL 系列)
- Agent Hub 清理: 重复 QUANT_ANALYST Agent 已退役, 每岗位保留1个 ACTIVE Agent

**面板 V5 (2026-08-05 上线):**
- 终端风格深色面板, 替换 V4
- 三级轮询: pollFast(5s) / pollMedium(10s) / pollSlow(60s)
- Toast 通知中文化 (开仓/平仓/面板折叠)
- 新增 API: /api/trade_stats (交易统计), /api/equity?limit=N (权益曲线)
- /api/position_monitor 扩展: 返回 tp_price/sl_price
- 模板: terminal_v5.html (同时部署到 /opt/xnlh/dashboard/ 和 /opt/xnlh/quant/dashboard/)

**回测结果 (2025.06.01 → 2026.07.31, 标准CLI复利):**
- 14个月复利终值: $174,730.96 (+31,843.50%)
- 总交易笔数: 1,177 笔
- 整体胜率: 70.6% (831胜 346负)
- 最大回撤: ~19% ($207,994 → ~$168K, 2026-06~07)
- 引擎: SLTPEngine (fee=0.05%, slippage=0.01%, 滑点作用于成交价)
- 注: 旧版回测($283K)因滑点模型不真实(固定扣费而非改变成交价)已废弃
- 注: 2026-08-03修复OI数据bug (7/12起oi_value存了代币数量而非USDT价值, 导致因子失效)

---

## 禁止事项

1. **禁止修改 archive 目录**
2. **禁止跳过验证直接上线策略**
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止用IC正负判断交易方向** — 用分位收益曲线验证

---

## 验证体系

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

## 架构

```
XNLH/
├── quant/
│   ├── backtest/        # 回测引擎 (SLTPEngine)
│   │   └── backtest_cli.py  # 标准回测CLI
│   ├── trading/         # 交易引擎 (实盘+Shadow)
│   │   ├── engine.py    # 主循环 (mode='real'/'shadow')
│   │   ├── alpha_engine.py  # 因子计算 (调用 build_signal)
│   │   ├── signal_builder.py # 信号生成 (物理同源, 唯一入口)
│   │   ├── portfolio.py     # IC加权分配
│   │   ├── risk.py          # 风控
│   │   ├── order_manager.py # 订单管理
│   │   ├── exchange.py      # 实盘交易所适配 (Binance)
│   │   ├── shadow_exchange.py # Shadow模拟交易所
│   │   ├── drawdown_monitor.py # 回撤监控+Kill Switch
│   │   ├── monitor.py       # 监控记录
│   │   ├── strategy_config.py # 策略参数配置
│   │   └── alert.py         # Telegram告警
│   ├── agent_hub/      # 多Agent轮换系统
│   │   ├── handoff.py     # 交接文档生成器
│   │   └── HANDOFF_GUIDE.md # Agent接管指南
│   ├── validation/      # 验证系统
│   ├── scripts/         # 运维脚本
│   ├── docs/handoffs/   # Agent交接文档
│   └── dashboard/       # Web面板
│       ├── app.py           # Flask API
│       └── templates/       # HTML模板
├── dca/                 # DCA定投系统 (暂停)
└── data/                # 数据库 (服务器)
```

---

## 信号生成时序

- 6H K线节点: UTC 00:00, 06:00, 12:00, 18:00
- 引擎每10秒轮询, 但信号只在6H bar闭合后变化
- 信号去重锁: `shadow_state.last_signal_hour_{SYMBOL}` 每个标的每个周期只开仓一次
- 数据采集器每5分钟拉取, bar闭合后约5-10分钟数据到位

---

## 面板部署 (重要)

```
面板服务: /opt/xnlh/dashboard/app.py (不是 /opt/xnlh/quant/dashboard/)
修改代码后必须:
  1. 同时更新 /opt/xnlh/dashboard/app.py 和 /opt/xnlh/quant/dashboard/app.py
  2. rm -rf /opt/xnlh/dashboard/__pycache__
  3. sudo systemctl restart xnlh-dashboard
```

---

## 数据

| 数据库 | 内容 | 路径 |
|--------|------|------|
| alpha_os.db | OI + OHLCV (1H) | /opt/xnlh/data/ |
| trading_log.db | 交易日志+状态 | /opt/xnlh/data/ |
| funding_binance.db | 资金费率 | /opt/xnlh/data/ |

---

## 服务器

```
地址: 43.160.193.84 (SSH: ~/.ssh/xnlh-new, user: ubuntu)
服务:
  xnlh-real       实盘交易引擎 (每10秒)
  xnlh-data       数据采集 (每5分钟)
  xnlh-dashboard  Web面板 (端口5002)
  dca             DCA定投 (暂停)

日志:
  /opt/xnlh/data/logs/trading.log     交易引擎
  /opt/xnlh/data/logs/dashboard.log   面板
  /opt/xnlh/data/logs/datacollect.log 数据采集

备份: 每天凌晨3点, 保留7天
告警: Telegram (信号/开仓/平仓/错误/每日报告)
```

---

## 当前计划

```
Phase E (当前): 实盘运行, 监控每个6H信号窗口
  - 验证实盘信号与回测一致性
  - 关注: 开仓/TP/SL/Trail 是否正常触发
  - V5 面板已上线, 实盘+面板运行正常
  - 8/5 起实盘运行3天, 66笔交易, 等待更多样本

Phase F: 实盘跑1个月后评估 (目标: 9月初)
  - 对比实盘 vs 回测信号匹配率
  - 评估实际 PnL vs 预期 PnL
  - 一致 -> 增加资金; 不一致 -> 暂停排查
```

---

## 工作原则

1. **先验证再改代码** — 不要临时脚本，用系统工具
2. **证伪比优化重要** — 先证明因子有效，再优化参数
3. **简单优于复杂** — 单因子+清晰规则 > 多因子+复杂逻辑
4. **不修补，重设计** — 关键节点重新写，不是一直patch
5. **信号物理同源** — 回测与实盘共享同一个 `build_signal()` 函数
6. **先本地后云端** — 先本地测试, 再 SCP 上传, 最后 MD5 校验
