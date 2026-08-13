# Alpha Knowledge Base

*Updated: 2026-07-08 19:46*

## Summary

- **archived**: 1
- **candidate**: 7
- **frozen**: 1
- **rejected**: 7
- **research**: 6
- **Total**: 22

## FRAMEWORK

### ob_framework — 盘口三层信息框架
- **Status**: research
- **Hypothesis**: 盘口数据包含三种不同性质的信息。
- **Mechanism**: 第一层：方向信号(imbalance, wall_ratio, spread) — 预测价格方向。第二层：质量信号(depth, spread, stability) — 描述信号可信度。第三层：结构性信号(wall持续时间, 撤单速度, Iceberg, 盘口恢复速度) — 尚未开发。
- **Direction**: framework | **Timeframe**: 2s | **Universe**: all
- **Data**: orderbook.db | **Features**: all orderbook features
- **Lessons**:
  - [architecture] 系统架构: Market State → Liquidity → Signal → Execute. Regime Detector 和 Depth 同时描述流动性，但作用不同：Regime 决定"今天盘口可不可信"，Depth 决定"这一笔交易可不可信"。
  - [research] 当前系统：ask_pressure 只用了第一层（方向）和第二层的一部分（volatility, depth）。第三层（结构信号）是未来最重要的研究方向——盘口动态行为才是真正的微观结构 Alpha。
  - [research] 做多 Alpha 需要新思路：不要找 ask_pressure 的镜像。应该研究"上涨为什么发生"：买墙持续增加、卖墙撤单、Iceberg、主动扫单、OI增加但Funding不高。
  - [liquidity] 深度 Sweet Spot 假设被推翻：Q5(最深) PF=2.0 最好，不存在"太深机构互相挂墙"的问题。深盘口 = 真实流动性，浅盘口 = 虚假挂单。3天数据，需继续验证。

## ORDERBOOK

### ob_ask_pressure_short — 盘口卖压做空 (Liquidity-Conditional Supply)
- **Status**: frozen
- **Hypothesis**: 盘口卖压大（imbalance<-0.3）时价格继续下跌。但需要流动性条件支持。
- **Mechanism**: 三层条件 Alpha：Regime(Normal Vol) × Liquidity(Deep Depth) × Signal(ask_pressure<-0.3)。卖压是触发器，流动性和波动率决定信号是否可信。
- **Direction**: short | **Timeframe**: 2s (hold ~22min avg) | **Universe**: 11 altcoins (BTC/ETH/SOL/SNDK/MU/HYPE/SKHYNIX/ZEC/SPCX/XAU/SOXL)
- **Data**: orderbook.db (2s snapshots) | **Features**: imbalance, bid_wall_20, ask_wall_20, spread, total_depth
- **Latest Validation** (2026-07-08):
  - Trades: 76 | PF: 1.68 | WR: 78%
  - Sharpe: 0.000 | MDD: -0.5% | Return: 1.5%
- **Lessons**:
  - [mechanism] ask_pressure 不是纯卖压因子，是 Liquidity Rich + Supply Dominance 的组合。TP 交易的 bid_wall 和 ask_wall 都比 SL 大2倍，说明整个盘口深度才是关键。
  - [regime] Volatility 是最强过滤器，不是趋势。Normal Vol 下所有趋势方向都赚钱，High Vol 下所有方向都亏钱。波动率衡量的是盘口可靠性。
  - [liquidity] Depth Sweet Spot: 越深越好（Q5 PF=2.0），不存在"太深"的问题。深盘口 = 真实流动性，浅盘口 = 虚假挂单。
  - [liquidity] 高波动时盘口深度不可信：挂单秒撤，depth 再深也是假的。这是 High Vol 亏钱的根本原因。
  - [execution] TP avg hold 22min, SL avg hold 13min。亏损来得快，盈利需要时间。
  - [timing] ret_15m: TP=-0.18% vs SL=+0.12%。微跌时入场更准，微涨时容易止损。
  - [mechanism] Alpha 数学形式: α = f(Regime) × g(Liquidity) × h(Imbalance)。三个角色完全分开：Regime 决定能不能交易，Liquidity 决定盘口可信度，Imbalance 决定入场时机。
  - [frozen] FROZEN: ask_pressure<-0.3 SHORT. 不再调整参数。三层条件: Regime(Normal Vol) × Liquidity(Deep Depth) × Signal(ask_pressure<-0.3). Regime Detector 过滤 High Vol 挡住了7/8的 -14.5% 亏损。
  - [next] 冻结后任务: 1) Regime Detector 跑满30天确认稳定性 2) 找第二个独立Alpha(做多方向或不同机制) 3) 数据继续积累

### ob_depth_stability — 盘口深度稳定性 (Depth Stability)
- **Status**: research
- **Hypothesis**: 盘口深度的持续性（CV）比快照值更能反映流动性真实性。
- **Mechanism**: 用 rolling CV 衡量深度跳动程度。低CV=真实流动性，高CV=虚假挂单。但信号较弱，与 Depth Level 高度相关，边际收益有限。
- **Direction**: meta | **Timeframe**: 20s~60s rolling | **Universe**: all
- **Data**: orderbook.db | **Features**: depth_cv_10, depth_cv_30, depth_change
- **Latest Validation** (2026-07-08):
  - Trades: 350 | PF: 0.00 | WR: 0%
  - Sharpe: 0.000 | MDD: 0.0% | Return: 0.0%
- **Lessons**:
  - [mechanism] 盘口信息分三层：1.方向信号(imbalance, wall_ratio) 2.质量信号(depth, spread, stability) 3.结构性信号(wall持续时间, 撤单速度, Iceberg). 当前只有前两层。
  - [mechanism] Meta Signal: 描述信号质量而非方向。不是"做多还是做空"，而是"这个信号可信不可信"。Depth/Stability/Volatility 都是 Meta Signal。
  - [mechanism] Depth Change (10s变化) 是 TP/SL 最大差异因子：TP +16.6% vs SL +27.3%. depth 暴增时入场反而容易止损，可能是流动性事件尾声。
  - [discipline] 不要过早冻结。当前数据仅3天，每天结果可能受单一事件影响。目标：连续30天验证后再考虑冻结。

### ob_dual_direction — 盘口多空双方向
- **Status**: rejected
- **Hypothesis**: ask_pressure 做空 + imb 做多 = 两个独立 Alpha。
- **Mechanism**: 多空对冲，共享资金池。
- **Direction**: both | **Timeframe**: 2s | **Universe**: 11 altcoins
- **Data**: orderbook.db | **Features**: imbalance
- **Latest Validation** (2026-07-08):
  - Trades: 0 | PF: 0.00 | WR: 0%
  - Sharpe: 0.000 | MDD: 0.0% | Return: 0.0%
- **Lessons**:
  - [validation] 盘口 imbalance 是一个方向因子，不是两个独立的多空 Alpha。Long 和 Short 信号本质是同一条轨迹的不同位置。合并后互相对冲，没意义。

### ob_funding_short — 资金费率做空
- **Status**: rejected
- **Hypothesis**: 信号太稀少（去重后仅3-10笔）
- **Mechanism**: 
- **Direction**: short | **Timeframe**: 4H | **Universe**: BTC
- **Data**: ws_realtime.db | **Features**: 
- **Lessons**:
  - [validation] 排除: 信号太稀少（去重后仅3-10笔）

### ob_imb_long — 盘口买压做多 (Mean Reversion Long)
- **Status**: rejected
- **Hypothesis**: 盘口卖压大（imbalance<-0.5）时价格反弹上涨。
- **Mechanism**: 均值回归：卖压极端→超卖→反弹。
- **Direction**: long | **Timeframe**: 2s (hold 1h) | **Universe**: 11 altcoins
- **Data**: orderbook.db | **Features**: imbalance
- **Latest Validation** (2026-07-08):
  - Trades: 292 | PF: 0.71 | WR: 54%
  - Sharpe: 0.000 | MDD: 0.0% | Return: -32.4%
- **Lessons**:
  - [validation] 做多因子全面证伪。所有 Regime 下 PF<1（除 uptrend_high_vol PF=1.3 但样本少）。前两天赚钱是因为市场在涨，不是因子有 edge。
  - [mechanism] 市场不是对称的。做多和做空的微观结构不同，镜像因子未必存在。不要为了"多空对称"硬找做多因子。

### ob_oi_short — OI变化做空
- **Status**: rejected
- **Hypothesis**: 信号太稀少（37次spike）
- **Mechanism**: 
- **Direction**: short | **Timeframe**: 4H | **Universe**: BTC
- **Data**: ws_realtime.db | **Features**: 
- **Lessons**:
  - [validation] 排除: 信号太稀少（37次spike）

### ob_trade_flow — 成交流
- **Status**: rejected
- **Hypothesis**: IC≈0，无预测力
- **Mechanism**: 
- **Direction**: short | **Timeframe**: 4H | **Universe**: BTC
- **Data**: ws_realtime.db | **Features**: 
- **Lessons**:
  - [validation] 排除: IC≈0，无预测力

## REGIME

### ob_regime_detector — Regime Detector (波动率过滤器)
- **Status**: research
- **Hypothesis**: 市场波动率决定盘口 Alpha 是否有效。
- **Mechanism**: 15min 价格波动率 > 2x 中位数 → High Vol → 不交易。High Vol 时盘口深度不可信（挂单秒撤），Alpha 失效。
- **Direction**: filter | **Timeframe**: 15min rolling | **Universe**: all
- **Data**: orderbook.db | **Features**: range_15m (15min high-low range)
- **Latest Validation** (2026-07-08):
  - Trades: 0 | PF: 0.00 | WR: 0%
  - Sharpe: 0.000 | MDD: 0.0% | Return: 0.0%
- **Lessons**:
  - [validation] Normal Vol 每天都比 High Vol 赚钱。3天连续验证通过。但还需更多数据确认（目标30天）。
  - [mechanism] 波动率不是过滤器，是盘口可靠性的指标。高波动时挂单秒撤，盘口开始失真。

## CROSS_ASSET

### aave_recovery — AAVE BTC Recovery
- **Status**: rejected
- **Hypothesis**: AAVE暴跌后BTC会反弹
- **Mechanism**: DeFi panic → BTC oversold → bounce
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV | **Features**: aave_ret
- **Latest Validation** (2026-07-05):
  - Trades: 33 | PF: 0.42 | WR: 0%
  - Sharpe: 0.000 | MDD: -44.0% | Return: -44.0%

### eth_lead — ETH Crash → BTC Rebound
- **Status**: candidate
- **Hypothesis**: ETH暴跌4%后BTC短期反弹
- **Mechanism**: Cross-asset panic → oversold bounce
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV | **Features**: eth_ret_1h
- **Latest Validation** (2026-07-05):
  - Trades: 29 | PF: 3.18 | WR: 74%
  - Sharpe: 0.830 | MDD: -46.1% | Return: 159.5%

### nvda_lead — NVDA Crash → BTC Lead
- **Status**: candidate
- **Hypothesis**: NVDA暴跌→风险偏好下降→BTC跟跌后反弹
- **Mechanism**: Cross-asset risk-off cascade with lag
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV | **Features**: nvda_ret_1h
- **Latest Validation** (2026-07-05):
  - Trades: 19 | PF: 3.38 | WR: 79%
  - Sharpe: 0.000 | MDD: -16.4% | Return: 0.0%
- **Lessons**:
  - [statistics] Only 19 trades - small sample
  - [data_quality] NVDA data only from 2023 (OKX listing)

### xau_short — Gold Surge → BTC Short
- **Status**: candidate
- **Hypothesis**: 黄金急涨=避险情绪→BTC承压
- **Mechanism**: Risk-off rotation: gold up → crypto down
- **Direction**: short | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV | **Features**: xau_ret_1h
- **Latest Validation** (2026-07-05):
  - Trades: 30 | PF: 1.88 | WR: 50%
  - Sharpe: 0.000 | MDD: -27.8% | Return: 0.0%
- **Lessons**:
  - [data_quality] 2023 only 1 trade - data starts late

## MEAN_REVERSION

### h7 — FNG Panic + Crash
- **Status**: candidate
- **Hypothesis**: FNG<25 + BTC跌3% = 极端恐慌后反弹
- **Mechanism**: Sentiment extreme + price oversold
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV+FNG | **Features**: fng, ret_4h
- **Latest Validation** (2026-07-05):
  - Trades: 63 | PF: 2.05 | WR: 68%
  - Sharpe: 0.690 | MDD: -50.5% | Return: 232.9%
- **Lessons**:
  - [data_quality] FNG has look-ahead bias if shift(0)
  - [engineering] FNG shift(1) required for live trading

### ret_6h — BTC 6H Ret Mean Reversion
- **Status**: candidate
- **Hypothesis**: BTC 4H跌3%后会短期反弹
- **Mechanism**: 短期过度反应+空头回补+流动性恢复
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV | **Features**: ret_6h
- **Latest Validation** (2026-07-05):
  - Trades: 17 | PF: 2.82 | WR: 65%
  - Sharpe: 0.000 | MDD: -15.1% | Return: 30.0%
- **Lessons**:
  - [engineering] cooldown=5bars reduced re-entries from 47 to 4
  - [risk] Stop loss 3% cuts returns from +503% to +66%
  - [risk] Take profit 10% gives best risk-adjusted return
  - [regime] 2020 was -52% due to COVID crash + sustained bear

## MICROSTRUCTURE

### ob_short_imb — Orderbook Imbalance Short
- **Status**: research
- **Hypothesis**: 高imbalance(>0.5)预测短期下跌，做空获利
- **Mechanism**: 买压耗尽→均值回归→价格回落
- **Direction**: short | **Timeframe**: 1H | **Universe**: 9 coins (BTC/ETH/SNDK/MU/HYPE/SKHYNIX/XAU/ZEC/SOXL)
- **Data**: orderbook | **Features**: imbalance > 0.5
- **Latest Validation** (2026-07-06):
  - Trades: 40 | PF: 0.00 | WR: 72%
  - Sharpe: 0.000 | MDD: 0.0% | Return: 0.9%
- **Lessons**:
  - [risk] TP0.5% SL1% 4h: 72%WR, 65%止盈触发率. 低止盈高频率比高止盈更有效
  - [universe] 小币(SNDK/MU/ZEC)更容易触发止盈, BTC/ETH波动小多为时间退出
  - [risk] 5%硬止损太紧, 被假突破打掉. 1%止损更合适
  - [mechanism] 信号强度是反向指标: 强信号=拉盘尾声, 应该做空不是做多

### ob_spread — Orderbook Spread Signal
- **Status**: research
- **Hypothesis**: 盘口价差大=流动性差→少量买盘推高价格
- **Mechanism**: Low liquidity amplifies buying pressure
- **Direction**: long | **Timeframe**: 1H | **Universe**: BTC
- **Data**: orderbook | **Features**: spread_bps
- **Latest Validation** (2026-07-05):
  - Trades: 9 | PF: 69.39 | WR: 89%
  - Sharpe: 0.000 | MDD: 0.0% | Return: 1.5%
- **Lessons**:
  - [mechanism] Spread is stronger signal than imbalance at 1H horizon
  - [mechanism] Imbalance significant at 10s but not at 1H — time scale matters
  - [statistics] 9 trades too few for production — need 50+
  - [mechanism] Feature Engineering can improve signal quality (61%->67% WR), but cannot break through the price volatility ceiling determined by market microstructure. 94% of 5-min price moves are <0.1%.
  - [data_quality] Current data is 2-second snapshots (discrete sampling), not real L2 flow. Real HFT uses tick-by-tick order/cancel/trade data. Conclusion: 2s snapshots insufficient for market making/HFT, but useful as execution enhancement.
  - [mechanism] Orderbook value is NOT standalone alpha. It is execution enhancement: tells WHEN to execute existing alpha signals. Example: BTC drops 3% AND orderbook shows bid recovery -> execute. BTC drops 3% AND orderbook shows further deterioration -> skip.

## MOMENTUM

### pump_chaser — Altcoin Pump Chaser
- **Status**: candidate
- **Hypothesis**: 山寨币拉盘时追涨，trailing stop让利润跑
- **Mechanism**: Momentum continuation in altcoin pumps
- **Direction**: long | **Timeframe**: 1H | **Universe**: Altcoins
- **Data**: OHLCV | **Features**: ret_24h, ret_6h, ema20_dist, vol_ratio, green_ratio
- **Latest Validation** (2026-07-05):
  - Trades: 167 | PF: 0.00 | WR: 46%
  - Sharpe: 0.000 | MDD: -38.4% | Return: 51.6%
- **Lessons**:
  - [mechanism] W/L ratio 1.66: avg win +14.1% vs avg loss -8.5%
  - [risk] Trailing stop exits avg +20.78% - where money is made
  - [regime] Only works in altcoin season (Apr-May), not bear (Jun-Jul)
  - [universe] NEAR, ALLO, BEAT are strongest pump coins
  - [universe] OP has too many false signals - blacklisted

## SENTIMENT

### fng_mom — FNG Momentum
- **Status**: rejected
- **Hypothesis**: FNG从极端值回升→动量延续
- **Mechanism**: Sentiment recovery → price follow-through
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: FNG | **Features**: fng
- **Latest Validation** (2026-07-05):
  - Trades: 154 | PF: 0.79 | WR: 0%
  - Sharpe: 0.000 | MDD: 0.0% | Return: -78.7%
- **Lessons**:
  - [data_quality] FNG daily index has massive look-ahead bias
  - [data_quality] shift(0) gave +150% fake alpha

### fr_long — BTC Funding Rate Long
- **Status**: candidate
- **Hypothesis**: 负费率=空头付费→被迫平仓→买压增加
- **Mechanism**: Funding Rate squeeze + short liquidation cascade
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: FR | **Features**: funding_rate
- **Latest Validation** (2026-07-05):
  - Trades: 45 | PF: 2.86 | WR: 67%
  - Sharpe: 0.000 | MDD: -38.8% | Return: 0.0%
- **Lessons**:
  - [data_quality] shift(0)=+389%, shift(1)=+372% - small look-ahead bias
  - [mechanism] FR<-0.15% reverses (extreme panic fails)

## SYSTEM

### af_discovery — Alpha Factory Auto-Discovery
- **Status**: research
- **Hypothesis**: 系统自动从数据中发现异常模式
- **Mechanism**: Feature extraction → anomaly detection → IC testing
- **Direction**: varies | **Timeframe**: 1H | **Universe**: 302 coins
- **Data**: OHLCV | **Features**: 59 auto-extracted features
- **Latest Validation** (2026-07-05):
  - Trades: 173948 | PF: 0.00 | WR: 0%
  - Sharpe: 0.000 | MDD: 0.0% | Return: 0.0%
- **Lessons**:
  - [mechanism] All significant signals are mean-reversion (IC negative)
  - [mechanism] EMA extreme: IC=-0.51, 139 coins, 48h avg -3.19%
  - [mechanism] Volume climax: IC=-0.45, 53 coins, 48h avg -1.55%
  - [mechanism] No momentum continuation signals passed

## TREND

### btc_trend — BTC Trend Following
- **Status**: archived
- **Hypothesis**: BTC突破+成交量→趋势延续
- **Mechanism**: Momentum continuation after breakout
- **Direction**: long | **Timeframe**: 4H | **Universe**: BTC
- **Data**: OHLCV | **Features**: new_high, ma_aligned, macd_cross
- **Latest Validation** (2026-07-05):
  - Trades: 574 | PF: 1.36 | WR: 45%
  - Sharpe: 0.536 | MDD: -74.2% | Return: 159.4%
- **Lessons**:
  - [mechanism] BTC 4H is mean-reverting, not trending
  - [risk] Trailing stop kills trend profits on BTC
  - [regime] Only works in 2020 bull market
