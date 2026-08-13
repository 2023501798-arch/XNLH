"""
冻结 ask_pressure<-0.3 做空因子，录入冻结参数
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/knowledge')
from base import (init_db, add_validation, add_lesson, update_status, generate_report)

# 冻结状态
update_status('ob_ask_pressure_short', 'frozen')

# 录入冻结参数
add_validation(
    alpha_id='ob_ask_pressure_short',
    trades=76, pf=1.68, wr=77.6, sharpe=0, mdd=-0.49,
    total_ret=1.53, avg_ret=0,
    notes='FROZEN. 全量3天数据. Parameters: ask_pressure<-0.3, SHORT, TP0.5%, SL1%, Hold4h, '
          'US hours 22:00~04:00, Slippage 2bps, Fee maker 0.02% taker 0.05%, '
          '20% position per coin, 1x leverage. '
          'Regime filter: Normal Vol only (High Vol -> no trade). '
          'Regime Detector 3天连续验证: 7/6 PF1.65>1.21, 7/7 PF2.51>1.03, 7/8 PF1.01>0.61.'
)

add_lesson('ob_ask_pressure_short',
    'FROZEN: ask_pressure<-0.3 SHORT. 不再调整参数。'
    '三层条件: Regime(Normal Vol) × Liquidity(Deep Depth) × Signal(ask_pressure<-0.3). '
    'Regime Detector 过滤 High Vol 挡住了7/8的 -14.5% 亏损。',
    category='frozen')

add_lesson('ob_ask_pressure_short',
    '冻结后任务: 1) Regime Detector 跑满30天确认稳定性 '
    '2) 找第二个独立Alpha(做多方向或不同机制) '
    '3) 数据继续积累',
    category='next')

generate_report()
print('Frozen. Parameters locked.')
