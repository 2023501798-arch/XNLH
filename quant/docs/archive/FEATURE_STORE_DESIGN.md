# Feature Store 设计

## 目标
所有因子统一计算、统一存储、统一查询。任何策略直接读Feature，不重复计算。

## 数据流

```
Raw Data (OHLCV, Orderbook, FR, OI)
    ↓
Feature Pipeline (统一计算)
    ↓
Feature Store (SQLite)
    ↓
Consumers (Strategy, IC Scanner, Alpha Factory, Dashboard)
```

## 存储设计

### 表1: feature_values (核心表)
```
ts          TIMESTAMP   -- 时间戳
symbol      TEXT        -- BTC-USDT-SWAP
feature     TEXT        -- ret_6h, imbalance, spread_bps, ...
value       REAL        -- 特征值
timeframe   TEXT        -- 1H, 4H, 1D
```

索引: (symbol, feature, ts)

### 表2: feature_metadata (特征定义)
```
name        TEXT        -- 特征名 (PRIMARY KEY)
category    TEXT        -- price, volume, orderbook, cross, macro
description TEXT        -- 人类可读描述
formula     TEXT        -- 计算公式/逻辑
data_source TEXT        -- klines, orderbook, fr, oi
lookback    INTEGER     -- 需要多少根K线才能计算
created_at  TIMESTAMP
```

### 表3: feature_quality (特征质量)
```
name        TEXT        -- 特征名
ts          TIMESTAMP   -- 评估时间
ic_mean     REAL        -- 平均IC
ic_std      REAL        -- IC标准差
n_samples   INTEGER     -- 样本数
p_value     REAL        -- 显著性
status      TEXT        -- active, decayed, rejected
```

## 特征分类

### A. Price (来自OHLCV)
- ret_3h, ret_6h, ret_12h, ret_24h, ret_48h
- vol_3h, vol_6h, vol_12h, vol_24h (波动率)
- dd_6h, dd_12h, dd_24h (回撤)
- gain_6h, gain_12h, gain_24h (涨幅)
- green_3h, green_6h, green_12h (阳线比例)

### B. Trend (来自OHLCV)
- ema_10_dist, ema_20_dist, ema_50_dist (EMA偏离)
- ema_10_20, ema_20_50, ema_10_50 (EMA间距)
- ema20_slope, ema50_slope (EMA斜率)
- rsi (RSI)
- streak (连续方向)

### C. Volume (来自OHLCV)
- vol_ratio_3h, vol_ratio_6h, vol_ratio_12h, vol_ratio_24h
- vol_z (成交量Z-score)
- vol_accel (成交量加速度)
- vol_change (成交量变化率)

### D. Orderbook (来自盘口快照)
- imbalance (买卖不平衡)
- spread_bps (价差)
- depth_ratio (深度比)
- buy_ratio (成交买卖比)
- imb_chg_1, imb_chg_3 (不平衡变化)
- dc_total (总深度变化)
- OI, FR (如果有的话)

### E. Cross (跨标的)
- eth_ret_1h (ETH 1h收益)
- sol_ret_1h (SOL 1h收益)
- eth_imb (ETH盘口不平衡)
- btc_vs_eth (BTC/ETH比价)

### F. Regime (市场状态)
- trend_regime (趋势/震荡)
- vol_regime (高/低波动)
- pump_signal (拉盘信号)
- crash_signal (暴跌信号)

## 实现计划

Phase 1: 建表 + 价格特征计算 (今天)
Phase 2: 盘口特征计算 (明天)
Phase 3: 跨标的特征 (本周)
Phase 4: 每日自动更新 (定时任务)
Phase 5: Dashboard展示 (下周)
