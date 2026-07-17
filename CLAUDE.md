# XNLH — Quantitative Trading Platform

> 最后更新: 2026-07-16

---

## 项目定位

**Quantitative Trading Platform** — Alpha发现、验证、Shadow交易、实盘执行的一体化平台

---

## 当前状态

**Shadow交易运行中:**
- 服务器: 43.160.193.84
- 因子: oi_val_chg_24h (OI 24小时变化率)
- Universe: BTC, HYPE, ZEC
- 信号: 20%分位阈值 (80th=LONG, 20th=SHORT)
- 出场: TP=5%, Trail=4%, SL=5%, MaxHold=24h
- 分配: IC加权 (BTC 49.6%, HYPE 27.1%, ZEC 23.3%)

**回测结果 (2026-01-01 → 2026-07-15):**
- 收益: +131.94% (500→1159 USDT)
- 最大回撤: -2.80%
- Sharpe: 10.99
- 月度均匀: Feb+12.7%, Mar+18.4%, Apr+15.5%, May+11.6%, Jun+15.0%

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

### 分位收益验证
```
横轴: 因子分位 (0-10%, 10-20%, ..., 90-100%)
纵轴: 未来收益
要求: 严格单调递增
验证: 跨年份、跨资产
```

---

## 架构

```
XNLH/
├── quant/
│   ├── backtest/        # 回测引擎 (SLTPEngine)
│   ├── trading/         # 交易引擎 (Shadow)
│   │   ├── engine.py    # 主循环
│   │   ├── alpha_engine.py  # 因子计算
│   │   ├── portfolio.py     # IC加权分配
│   │   ├── risk.py          # 风控
│   │   ├── order_manager.py # 订单管理
│   │   ├── exchange.py      # 交易所适配
│   │   ├── monitor.py       # 监控记录
│   │   └── alert.py         # Telegram告警
│   ├── alpha_os/        # Alpha操作系统
│   │   ├── live_data.py     # 实时数据采集
│   │   ├── live_feature.py  # 因子计算
│   │   └── live_alpha.py    # 信号生成
│   ├── validation/      # 验证系统
│   │   ├── pipeline.py      # 5-Gate因子验证
│   │   └── strategy/        # 9-Gate回测审计
│   ├── strategies/      # 策略基类
│   │   └── base.py          # Signal/Lifecycle接口
│   ├── scripts/         # 运维脚本
│   │   ├── backup.py        # 自动备份
│   │   ├── ic_monitor.py    # IC衰减监控
│   │   └── sync.py          # 代码同步
│   └── dashboard/       # Web面板
│       ├── app.py           # Flask API
│       └── templates/       # HTML模板
├── dca/                 # DCA定投系统 (暂停)
└── data/                # 数据库 (服务器)
```

---

## 数据

| 数据库 | 内容 | 大小 |
|--------|------|------|
| alpha_os.db | OI + OHLCV (1H) | 24MB |
| trading_log.db | 交易日志 | 112KB |
| funding_binance.db | 资金费率 | 2MB |

---

## 服务器

```
地址: 43.160.193.84
服务:
  xnlh-shadow    Shadow交易引擎 (每5分钟)
  xnlh-data      数据采集 (每5分钟)
  xnlh-dashboard Web面板 (端口5002)
  dca            DCA定投 (暂停)

备份: 每天凌晨3点, 保留7天
告警: Telegram (信号/开仓/平仓/错误/每日报告)
```

---

## 下一步计划

```
Phase A (现在): Shadow跑2-4周, 验证Alpha
Phase B: Production Engine v2 全部重写
Phase C: Shadow信号Replay验证一致性
Phase D: Paper跑一周
Phase E: Real 100 USDT
```

---

## 工作原则

1. **先验证再改代码** — 不要临时脚本，用系统工具
2. **证伪比优化重要** — 先证明因子有效，再优化参数
3. **简单优于复杂** — 单因子+清晰规则 > 多因子+复杂逻辑
4. **不修补，重设计** — 关键节点重新写，不是一直patch
