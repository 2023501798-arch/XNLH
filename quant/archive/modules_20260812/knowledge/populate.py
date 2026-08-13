"""
Populate Alpha Knowledge Base with existing research results.
Run once to initialize.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
from knowledge.base import init_db, add_alpha, add_validation, add_lesson, add_lifecycle

init_db()

# ============================================================
# 1. BTC ret_6h Mean Reversion
# ============================================================
add_alpha(
    'ret_6h', 'BTC 6H Ret Mean Reversion',
    hypothesis='BTC 4H跌3%后会短期反弹',
    mechanism='短期过度反应+空头回补+流动性恢复',
    category='mean_reversion',
    data_source='OHLCV',
    features='ret_6h',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('ret_6h', trades=156, pf=1.45, wr=59, sharpe=0.509, mdd=-45.9,
               total_ret=125.1, avg_ret=0.8, notes='cooldown=5bars, 2020-2026')
add_validation('ret_6h', trades=28, pf=0.73, wr=64, sharpe=0, mdd=-72.7,
               total_ret=-52.4, notes='2020 only - worst year')
add_validation('ret_6h', trades=17, pf=2.82, wr=65, sharpe=0, mdd=-15.1,
               total_ret=30.0, notes='2025 - best year')
add_lesson('ret_6h', 'cooldown=5bars reduced re-entries from 47 to 4', 'engineering')
add_lesson('ret_6h', 'Stop loss 3% cuts returns from +503% to +66%', 'risk')
add_lesson('ret_6h', 'Take profit 10% gives best risk-adjusted return', 'risk')
add_lesson('ret_6h', '2020 was -52% due to COVID crash + sustained bear', 'regime')
add_lifecycle('ret_6h', 'status:candidate', 'Passed Protocol v1.1, 4-item audit')

# ============================================================
# 2. BTC Funding Rate Long
# ============================================================
add_alpha(
    'fr_long', 'BTC Funding Rate Long',
    hypothesis='负费率=空头付费→被迫平仓→买压增加',
    mechanism='Funding Rate squeeze + short liquidation cascade',
    category='sentiment',
    data_source='FR',
    features='funding_rate',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('fr_long', trades=45, pf=2.86, wr=67, sharpe=0, mdd=-38.8,
               total_ret=0, notes='FR<-0.03%, 2020-2023')
add_lesson('fr_long', 'shift(0)=+389%, shift(1)=+372% - small look-ahead bias', 'data_quality')
add_lesson('fr_long', 'FR<-0.15% reverses (extreme panic fails)', 'mechanism')
add_lifecycle('fr_long', 'status:candidate', 'Passed audit, 4 years positive')

# ============================================================
# 3. NVDA Crash Lead
# ============================================================
add_alpha(
    'nvda_lead', 'NVDA Crash → BTC Lead',
    hypothesis='NVDA暴跌→风险偏好下降→BTC跟跌后反弹',
    mechanism='Cross-asset risk-off cascade with lag',
    category='cross_asset',
    data_source='OHLCV',
    features='nvda_ret_1h',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('nvda_lead', trades=19, pf=3.38, wr=79, sharpe=0, mdd=-16.4,
               total_ret=0, notes='NVDA<-2% lag4h, 2023-2026')
add_lesson('nvda_lead', 'Only 19 trades - small sample', 'statistics')
add_lesson('nvda_lead', 'NVDA data only from 2023 (OKX listing)', 'data_quality')
add_lifecycle('nvda_lead', 'status:candidate', 'High PF but small N')

# ============================================================
# 4. XAU Surge Short
# ============================================================
add_alpha(
    'xau_short', 'Gold Surge → BTC Short',
    hypothesis='黄金急涨=避险情绪→BTC承压',
    mechanism='Risk-off rotation: gold up → crypto down',
    category='cross_asset',
    data_source='OHLCV',
    features='xau_ret_1h',
    direction='short', timeframe='4H', universe='BTC'
)
add_validation('xau_short', trades=30, pf=1.88, wr=50, sharpe=0, mdd=-27.8,
               total_ret=0, notes='XAU>+1%, 2023-2026')
add_lesson('xau_short', '2023 only 1 trade - data starts late', 'data_quality')
add_lifecycle('xau_short', 'status:candidate', 'Consistent 2024-2026')

# ============================================================
# 5. ETH Crash Lead
# ============================================================
add_alpha(
    'eth_lead', 'ETH Crash → BTC Rebound',
    hypothesis='ETH暴跌4%后BTC短期反弹',
    mechanism='Cross-asset panic → oversold bounce',
    category='cross_asset',
    data_source='OHLCV',
    features='eth_ret_1h',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('eth_lead', trades=29, pf=3.18, wr=74, sharpe=0.83, mdd=-46.1,
               total_ret=159.5, notes='ETH<-4% lag1h, 2020-2026')
add_lifecycle('eth_lead', 'status:candidate', 'Best single factor by Sharpe')

# ============================================================
# 6. H7 (FNG + Crash)
# ============================================================
add_alpha(
    'h7', 'FNG Panic + Crash',
    hypothesis='FNG<25 + BTC跌3% = 极端恐慌后反弹',
    mechanism='Sentiment extreme + price oversold',
    category='mean_reversion',
    data_source='OHLCV+FNG',
    features='fng, ret_4h',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('h7', trades=63, pf=2.05, wr=68, sharpe=0.69, mdd=-50.5,
               total_ret=232.9, notes='2020-2026')
add_lesson('h7', 'FNG has look-ahead bias if shift(0)', 'data_quality')
add_lesson('h7', 'FNG shift(1) required for live trading', 'engineering')

# ============================================================
# 7. FNG Momentum (REJECTED)
# ============================================================
add_alpha(
    'fng_mom', 'FNG Momentum',
    hypothesis='FNG从极端值回升→动量延续',
    mechanism='Sentiment recovery → price follow-through',
    category='sentiment',
    data_source='FNG',
    features='fng',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('fng_mom', trades=154, pf=0.79, wr=0, sharpe=0, mdd=0,
               total_ret=-78.7, notes='shift(1) - FAILED')
add_lifecycle('fng_mom', 'status:rejected', 'Look-ahead bias: shift(0)=+150%, shift(1)=-79%')
add_lesson('fng_mom', 'FNG daily index has massive look-ahead bias', 'data_quality')
add_lesson('fng_mom', 'shift(0) gave +150% fake alpha', 'data_quality')

# ============================================================
# 8. AAVE BTC Recovery (REJECTED)
# ============================================================
add_alpha(
    'aave_recovery', 'AAVE BTC Recovery',
    hypothesis='AAVE暴跌后BTC会反弹',
    mechanism='DeFi panic → BTC oversold → bounce',
    category='cross_asset',
    data_source='OHLCV',
    features='aave_ret',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('aave_recovery', trades=33, pf=0.42, wr=0, sharpe=0, mdd=-44.0,
               total_ret=-44.0, notes='FAILED')
add_lifecycle('aave_recovery', 'status:rejected', 'Protocol audit failed')

# ============================================================
# 9. Pump Chaser (Altcoin)
# ============================================================
add_alpha(
    'pump_chaser', 'Altcoin Pump Chaser',
    hypothesis='山寨币拉盘时追涨，trailing stop让利润跑',
    mechanism='Momentum continuation in altcoin pumps',
    category='momentum',
    data_source='OHLCV',
    features='ret_24h, ret_6h, ema20_dist, vol_ratio, green_ratio',
    direction='long', timeframe='1H', universe='Altcoins'
)
add_validation('pump_chaser', trades=167, pf=0, wr=46.1, sharpe=0, mdd=-38.4,
               total_ret=51.6, avg_ret=0, notes='Walk-forward: Apr-May +49%, Jun-Jul +2.4%')
add_lesson('pump_chaser', 'W/L ratio 1.66: avg win +14.1% vs avg loss -8.5%', 'mechanism')
add_lesson('pump_chaser', 'Trailing stop exits avg +20.78% - where money is made', 'risk')
add_lesson('pump_chaser', 'Only works in altcoin season (Apr-May), not bear (Jun-Jul)', 'regime')
add_lesson('pump_chaser', 'NEAR, ALLO, BEAT are strongest pump coins', 'universe')
add_lesson('pump_chaser', 'OP has too many false signals - blacklisted', 'universe')
add_lifecycle('pump_chaser', 'status:candidate', 'Walk-forward validated, regime-dependent')

# ============================================================
# 10. Alpha Factory Self-Discovery
# ============================================================
add_alpha(
    'af_discovery', 'Alpha Factory Auto-Discovery',
    hypothesis='系统自动从数据中发现异常模式',
    mechanism='Feature extraction → anomaly detection → IC testing',
    category='system',
    data_source='OHLCV',
    features='59 auto-extracted features',
    direction='varies', timeframe='1H', universe='302 coins'
)
add_validation('af_discovery', trades=173948, pf=0, wr=0, sharpe=0, mdd=0,
               total_ret=0, notes='173,948 tests, 48,850 significant (p<0.01)')
add_lesson('af_discovery', 'All significant signals are mean-reversion (IC negative)', 'mechanism')
add_lesson('af_discovery', 'EMA extreme: IC=-0.51, 139 coins, 48h avg -3.19%', 'mechanism')
add_lesson('af_discovery', 'Volume climax: IC=-0.45, 53 coins, 48h avg -1.55%', 'mechanism')
add_lesson('af_discovery', 'No momentum continuation signals passed', 'mechanism')

# ============================================================
# 11. BTC Trend (FAILED)
# ============================================================
add_alpha(
    'btc_trend', 'BTC Trend Following',
    hypothesis='BTC突破+成交量→趋势延续',
    mechanism='Momentum continuation after breakout',
    category='trend',
    data_source='OHLCV',
    features='new_high, ma_aligned, macd_cross',
    direction='long', timeframe='4H', universe='BTC'
)
add_validation('btc_trend', trades=346, pf=1.46, wr=49, sharpe=0.409, mdd=-49.9,
               total_ret=68.6, notes='T1 new_high_vol - best trend factor')
add_validation('btc_trend', trades=574, pf=1.36, wr=45, sharpe=0.536, mdd=-74.2,
               total_ret=159.4, notes='T4 ma_aligned - but MDD -74%')
add_lifecycle('btc_trend', 'status:archived', 'Trailing stop worse than fixed hold on BTC 4H')
add_lesson('btc_trend', 'BTC 4H is mean-reverting, not trending', 'mechanism')
add_lesson('btc_trend', 'Trailing stop kills trend profits on BTC', 'risk')
add_lesson('btc_trend', 'Only works in 2020 bull market', 'regime')

print('\nKnowledge Base populated with 11 alphas.')
