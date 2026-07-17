"""
录入盘口做空 Alpha 到 Knowledge Base
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/knowledge')
from base import (init_db, add_alpha, add_validation, add_lesson,
                  add_lifecycle, update_status, generate_report)

# === 1. 录入 ask_pressure 做空 Alpha ===
add_alpha(
    alpha_id='ob_ask_pressure_short',
    name='盘口卖压做空 (Liquidity-Conditional Supply)',
    hypothesis='盘口卖压大（imbalance<-0.3）时价格继续下跌。但需要流动性条件支持。',
    mechanism='三层条件 Alpha：Regime(Normal Vol) × Liquidity(Deep Depth) × Signal(ask_pressure<-0.3)。'
              '卖压是触发器，流动性和波动率决定信号是否可信。',
    category='ORDERBOOK',
    data_source='orderbook.db (2s snapshots)',
    features='imbalance, bid_wall_20, ask_wall_20, spread, total_depth',
    direction='short',
    timeframe='2s (hold ~22min avg)',
    universe='11 altcoins (BTC/ETH/SOL/SNDK/MU/HYPE/SKHYNIX/ZEC/SPCX/XAU/SOXL)',
)

# === 2. 录入验证结果 ===
# 全量数据验证
add_validation(
    alpha_id='ob_ask_pressure_short',
    trades=350, pf=1.68, wr=77.6, sharpe=0, mdd=-0.57,
    total_ret=1.65, avg_ret=0, notes='全量数据, US hours, TP0.5/SL1, 4h hold'
)

# Regime 矩阵验证
add_validation(
    alpha_id='ob_ask_pressure_short',
    trades=252, pf=1.53, wr=74.2, sharpe=0, mdd=0,
    total_ret=30.05, avg_ret=0,
    notes='Normal Vol only (排除 high_vol). downtrend PF=1.37, ranging PF=1.83, uptrend PF=1.66'
)

# 昨晚美股数据
add_validation(
    alpha_id='ob_ask_pressure_short',
    trades=71, pf=2.02, wr=80.3, sharpe=0, mdd=-0.49,
    total_ret=1.83, avg_ret=0,
    notes='2026-07-07 美股开盘后. TP55笔 avg+0.532%, SL12笔 avg-1.059%'
)

# === 3. 录入 Lessons ===
add_lesson('ob_ask_pressure_short',
    'ask_pressure 不是纯卖压因子，是 Liquidity Rich + Supply Dominance 的组合。'
    'TP 交易的 bid_wall 和 ask_wall 都比 SL 大2倍，说明整个盘口深度才是关键。',
    category='mechanism')

add_lesson('ob_ask_pressure_short',
    'Volatility 是最强过滤器，不是趋势。Normal Vol 下所有趋势方向都赚钱，'
    'High Vol 下所有方向都亏钱。波动率衡量的是盘口可靠性。',
    category='regime')

add_lesson('ob_ask_pressure_short',
    'Depth Sweet Spot: 越深越好（Q5 PF=2.0），不存在"太深"的问题。'
    '深盘口 = 真实流动性，浅盘口 = 虚假挂单。',
    category='liquidity')

add_lesson('ob_ask_pressure_short',
    '高波动时盘口深度不可信：挂单秒撤，depth 再深也是假的。'
    '这是 High Vol 亏钱的根本原因。',
    category='liquidity')

add_lesson('ob_ask_pressure_short',
    'TP avg hold 22min, SL avg hold 13min。亏损来得快，盈利需要时间。',
    category='execution')

add_lesson('ob_ask_pressure_short',
    'ret_15m: TP=-0.18% vs SL=+0.12%。微跌时入场更准，微涨时容易止损。',
    category='timing')

add_lesson('ob_ask_pressure_short',
    'Alpha 数学形式: α = f(Regime) × g(Liquidity) × h(Imbalance)。'
    '三个角色完全分开：Regime 决定能不能交易，Liquidity 决定盘口可信度，Imbalance 决定入场时机。',
    category='mechanism')

# === 4. 淘汰的 Alpha ===
add_alpha(
    alpha_id='ob_imb_long',
    name='盘口买压做多 (Mean Reversion Long)',
    hypothesis='盘口卖压大（imbalance<-0.5）时价格反弹上涨。',
    mechanism='均值回归：卖压极端→超卖→反弹。',
    category='ORDERBOOK',
    data_source='orderbook.db',
    features='imbalance',
    direction='long',
    timeframe='2s (hold 1h)',
    universe='11 altcoins',
)
update_status('ob_imb_long', 'rejected')

add_validation(
    alpha_id='ob_imb_long',
    trades=292, pf=0.71, wr=54.5, sharpe=0, mdd=0,
    total_ret=-32.36, avg_ret=0,
    notes='冻结参数 imb>0.5 LONG, TP0.5/SL1/1h. 6个Regime中5个亏钱.'
)

add_lesson('ob_imb_long',
    '做多因子全面证伪。所有 Regime 下 PF<1（除 uptrend_high_vol PF=1.3 但样本少）。'
    '前两天赚钱是因为市场在涨，不是因子有 edge。',
    category='validation')

add_lesson('ob_imb_long',
    '市场不是对称的。做多和做空的微观结构不同，镜像因子未必存在。'
    '不要为了"多空对称"硬找做多因子。',
    category='mechanism')

# === 5. Long+Short 双 Alpha 证伪 ===
add_alpha(
    alpha_id='ob_dual_direction',
    name='盘口多空双方向',
    hypothesis='ask_pressure 做空 + imb 做多 = 两个独立 Alpha。',
    mechanism='多空对冲，共享资金池。',
    category='ORDERBOOK',
    data_source='orderbook.db',
    features='imbalance',
    direction='both',
    timeframe='2s',
    universe='11 altcoins',
)
update_status('ob_dual_direction', 'rejected')

add_validation(
    alpha_id='ob_dual_direction',
    trades=0, pf=0, wr=0, sharpe=0, mdd=0,
    total_ret=0, avg_ret=0,
    notes='Long/Short PnL相关 -0.877, 信号重叠0%, Long→Short间隔0.4min. 同一个连续体的两端.'
)

add_lesson('ob_dual_direction',
    '盘口 imbalance 是一个方向因子，不是两个独立的多空 Alpha。'
    'Long 和 Short 信号本质是同一条轨迹的不同位置。合并后互相对冲，没意义。',
    category='validation')

# === 6. Regime Detector ===
add_alpha(
    alpha_id='ob_regime_detector',
    name='Regime Detector (波动率过滤器)',
    hypothesis='市场波动率决定盘口 Alpha 是否有效。',
    mechanism='15min 价格波动率 > 2x 中位数 → High Vol → 不交易。'
              'High Vol 时盘口深度不可信（挂单秒撤），Alpha 失效。',
    category='REGIME',
    data_source='orderbook.db',
    features='range_15m (15min high-low range)',
    direction='filter',
    timeframe='15min rolling',
    universe='all',
)

add_validation(
    alpha_id='ob_regime_detector',
    trades=0, pf=0, wr=0, sharpe=0, mdd=0,
    total_ret=0, avg_ret=0,
    notes='3天连续验证: 7/6 Normal PF=1.65 > High PF=1.21, '
          '7/7 Normal PF=2.51 > High PF=1.03, 7/8 Normal PF=1.01 > High PF=0.61'
)

add_lesson('ob_regime_detector',
    'Normal Vol 每天都比 High Vol 赚钱。3天连续验证通过。'
    '但还需更多数据确认（目标30天）。',
    category='validation')

add_lesson('ob_regime_detector',
    '波动率不是过滤器，是盘口可靠性的指标。高波动时挂单秒撤，盘口开始失真。',
    category='mechanism')

# === 7. 排除的研究方向 ===
for alpha_id, name, reason in [
    ('ob_trade_flow', '成交流', 'IC≈0，无预测力'),
    ('ob_funding_short', '资金费率做空', '信号太稀少（去重后仅3-10笔）'),
    ('ob_oi_short', 'OI变化做空', '信号太稀少（37次spike）'),
]:
    add_alpha(alpha_id=alpha_id, name=name, hypothesis=reason,
              category='ORDERBOOK', direction='short', data_source='ws_realtime.db')
    update_status(alpha_id, 'rejected')
    add_lesson(alpha_id, f'排除: {reason}', category='validation')

# === 8. 生成报告 ===
generate_report()
print('\nDone. All alphas and lessons recorded.')
