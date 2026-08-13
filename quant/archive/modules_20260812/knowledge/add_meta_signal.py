"""
录入 Meta Signal 概念和三层信息框架到 Knowledge Base
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/knowledge')
from base import (init_db, add_alpha, add_validation, add_lesson,
                  update_status, generate_report)

# === Depth Stability（弱信号，作为 Meta Signal 记录）===
add_alpha(
    alpha_id='ob_depth_stability',
    name='盘口深度稳定性 (Depth Stability)',
    hypothesis='盘口深度的持续性（CV）比快照值更能反映流动性真实性。',
    mechanism='用 rolling CV 衡量深度跳动程度。低CV=真实流动性，高CV=虚假挂单。'
              '但信号较弱，与 Depth Level 高度相关，边际收益有限。',
    category='ORDERBOOK',
    data_source='orderbook.db',
    features='depth_cv_10, depth_cv_30, depth_change',
    direction='meta',
    timeframe='20s~60s rolling',
    universe='all',
)

add_validation(
    alpha_id='ob_depth_stability',
    trades=350, pf=0, wr=0, sharpe=0, mdd=0,
    total_ret=0, avg_ret=0,
    notes='CV_30 Q5 (最跳动) PF=0.7 亏钱, Q1-Q4 都赚钱. Depth Change: TP+16.6% vs SL+27.3%. '
          '信号弱, 与 Depth Level 高度相关, 不适合单独使用.'
)

add_lesson('ob_depth_stability',
    '盘口信息分三层：1.方向信号(imbalance, wall_ratio) 2.质量信号(depth, spread, stability) '
    '3.结构性信号(wall持续时间, 撤单速度, Iceberg). 当前只有前两层。',
    category='mechanism')

add_lesson('ob_depth_stability',
    'Meta Signal: 描述信号质量而非方向。不是"做多还是做空"，而是"这个信号可信不可信"。'
    'Depth/Stability/Volatility 都是 Meta Signal。',
    category='mechanism')

add_lesson('ob_depth_stability',
    'Depth Change (10s变化) 是 TP/SL 最大差异因子：TP +16.6% vs SL +27.3%. '
    'depth 暴增时入场反而容易止损，可能是流动性事件尾声。',
    category='mechanism')

add_lesson('ob_depth_stability',
    '不要过早冻结。当前数据仅3天，每天结果可能受单一事件影响。'
    '目标：连续30天验证后再考虑冻结。',
    category='discipline')

# === 三层信息框架记录 ===
add_alpha(
    alpha_id='ob_framework',
    name='盘口三层信息框架',
    hypothesis='盘口数据包含三种不同性质的信息。',
    mechanism='第一层：方向信号(imbalance, wall_ratio, spread) — 预测价格方向。'
              '第二层：质量信号(depth, spread, stability) — 描述信号可信度。'
              '第三层：结构性信号(wall持续时间, 撤单速度, Iceberg, 盘口恢复速度) — 尚未开发。',
    category='FRAMEWORK',
    data_source='orderbook.db',
    features='all orderbook features',
    direction='framework',
    timeframe='2s',
    universe='all',
)

add_lesson('ob_framework',
    '系统架构: Market State → Liquidity → Signal → Execute. '
    'Regime Detector 和 Depth 同时描述流动性，但作用不同：'
    'Regime 决定"今天盘口可不可信"，Depth 决定"这一笔交易可不可信"。',
    category='architecture')

add_lesson('ob_framework',
    '当前系统：ask_pressure 只用了第一层（方向）和第二层的一部分（volatility, depth）。'
    '第三层（结构信号）是未来最重要的研究方向——盘口动态行为才是真正的微观结构 Alpha。',
    category='research')

add_lesson('ob_framework',
    '做多 Alpha 需要新思路：不要找 ask_pressure 的镜像。'
    '应该研究"上涨为什么发生"：买墙持续增加、卖墙撤单、Iceberg、主动扫单、OI增加但Funding不高。',
    category='research')

add_lesson('ob_framework',
    '深度 Sweet Spot 假设被推翻：Q5(最深) PF=2.0 最好，不存在"太深机构互相挂墙"的问题。'
    '深盘口 = 真实流动性，浅盘口 = 虚假挂单。3天数据，需继续验证。',
    category='liquidity')

# === 生成报告 ===
generate_report()
print('Done. Meta Signal framework recorded.')
