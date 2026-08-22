# METHODOLOGY.md — 方法论与设计规范

> 最后更新: 2026-08-15 (V19, dual_mode_1h)

---

## 一、回测方法论

### dual_mode_1h 回测规范

| 项目 | 要求 |
|------|------|
| 数据 | alpha_os.db ohlcv_1h 表, 时间戳格式 `YYYY-MM-DD HH:MM:SS` (UTC) |
| 标的 | SNDK + SPCX (当前 Universe) |
| 数据验证 | 回测前必须运行 `python data/data_cleaner.py check` 确认无异常 |
| 信号函数 | `trading/signal_builder.build_dual_mode_opening_signal()` (物理同源) |
| 费率 | Taker 0.05% (开仓+平仓均市价) |
| 滑点 | 0.03% 单边 (止损腿 ×3 劣价放大) — 与 backtest/presets.py 冻结值一致 |
| 费用口径适用范围 | perp 主链 (presets/engine/exchange/shadow) = 0.0005 taker + 0.0003 滑点; selection 股票永续链 (backtest_v30*) = 0.0010/止损腿 0.0016。两套成本模型各自链内自洽, 勿跨链混用 |
| 杠杆 | 2.0x |
| 初始资金 | 1000 USDT |
| 持仓 | hold_hours=3 (信号持续 3 根 1H bar) |
| EOD | 20:00 UTC 硬清仓 |
| 去重 | 日桶: 每日每标的仅限一笔, 反转豁免 |

### 关键审计点

| ID | 检查项 | 要求 |
|----|--------|------|
| M1 | 时间戳正确性 | 必须为 UTC, 不能有 +8h 偏移 (历史血坑) |
| M2 | 信号因果性 | 不能用未来数据计算当前 bar 信号 |
| M3 | 逐 bar 盯市 | 权益曲线按每根 1H bar 更新, 非仅平仓时刻 |
| M4 | 费率分腿 | 开仓 Taker 0.05% + 平仓 Taker 0.05% |
| M5 | EOD 执行 | 20:00 UTC 必须硬平仓, 不能跨夜 |
| M6 | 动态 SL | 极值±0.3%, 不能用固定百分比替代 |
| M7 | 日桶去重 | 同一日同一标的不能重复开仓 (反转除外) |

### 历史教训: 时间戳偏移 (2026-08-14)

> **血坑**: `live_data.py` 的 `pd.to_datetime` 未指定 `utc=True`, 导致 UTC+8 服务器时间被当作 UTC 存储, 所有 K 线时间戳偏移 +8 小时。
>
> **后果**: 用偏移数据回测 OI 策略得到 74.9% 胜率, 用正确数据重测只有 40.4%。所有基于错误数据的回测结论作废。
>
> **修复**: 指定 `utc=True`, 从 Binance Vision 重新下载全量数据, 运行 `data_cleaner.py clean` 统一时间戳格式。

---

## 二、验证体系

### 策略验证流程

```
假设 → 回测 (全量) → 参数扫描 (108组) → 交叉验证 (MU/BTC/ETH) → Shadow → 实盘
```

### 参数稳健性扫描

- 在冻结参数周围 ±20% 范围内网格扫描
- 要求: 参数平原 (非尖峰), 邻近参数绩效不低于最优的 70%
- 当前冻结参数: hold=3, wick=0.38, body=0.55 (108 组扫描确认平原中心)

### 交叉验证

| 验证 | 方法 | 要求 |
|------|------|------|
| 标的泛化 | MU (同类美股代币) | PF > 1.5, 胜率 > 55% |
| 负对照 | BTC/ETH (5 年数据) | 期望收益 ≤ 0 (证明策略非万能) |
| 时段泛化 | 开盘外时段 | 期望收益 ≤ 0 (证明时段选择性) |

### 铁律

1. 回测前必须验证数据质量 (`data_cleaner.py check`)
2. 信号必须走 `build_dual_mode_opening_signal()`, 不能另写一份
3. 参数变更必须重新跑 108 组扫描
4. 新标的必须独立回测 + 交叉验证
5. Shadow 阶段不少于 30 笔交易才能评估

---

## 三、数据治理

### 数据清洗 (data_cleaner.py)

7 项质量检查:
1. 重复时间戳 (DUP)
2. 时间单调性 (ORDER)
3. 缺口 >72h (GAP, 允许周末停盘)
4. 零/负价格 (PRICE)
5. 价格突变 >30% (SPLIT, 拆股预警)
6. OHLC 逻辑 (high >= low >= open/close)
7. 时间戳格式 (统一 `YYYY-MM-DD HH:MM:SS`)

### 数据源

| 数据 | 来源 | 频率 |
|------|------|------|
| OHLCV 1H | Binance Vision (月度+日度 zip) | 按需拉取 |
| 实时行情 | Binance API (云端) | 每 5 分钟 |

### 时间戳规范

- 所有时间戳必须为 **UTC**
- 格式: `YYYY-MM-DD HH:MM:SS` (空格分隔, 非 `T` 分隔)
- `pd.to_datetime` 必须指定 `utc=True`
