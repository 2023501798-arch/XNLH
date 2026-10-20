"""
Universe Engine 配置
======================
Frozen Strategy + Adaptive Universe

v2.0 策略冻结，资产池慢速轮换。
"""
import os

# ===== 路径 =====
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)
_DB_PATH = os.path.join(_HERE, 'universe.db')


def _valid_db(p):
    """>1KB 才算有效库 —— 0 字节桩文件 (sqlite 静默建空库的产物) 会让纯 exists()
    判定选中空库, 数据静默变空 (2026-09-20 实测: 本地门禁假红根因)。"""
    try:
        return os.path.exists(p) and os.path.getsize(p) > 1024
    except OSError:
        return False


_explicit_data_dir = os.environ.get('XNLH_DATA_DIR')
if _explicit_data_dir:
    # 指定目录是输入边界；缺库交由消费者报告，不能混入旧布局的数据。
    _HL_1H_DB_PATH = os.path.abspath(os.path.join(_explicit_data_dir, 'hyperliquid_1h.db'))
else:
    try:
        from quant.config.paths import get_db_path
        _HL_1H_DB_PATH = get_db_path('hyperliquid_1h.db')
        if not _valid_db(_HL_1H_DB_PATH):
            _fallback = os.path.join(_QUANT_DIR, 'data', 'hyperliquid_1h.db')
            if _valid_db(_fallback):
                _HL_1H_DB_PATH = _fallback
    except Exception:
        _HL_1H_DB_PATH = os.path.join(_QUANT_DIR, 'data', 'hyperliquid_1h.db')
_STOCK_PERP_DB_PATH = _HL_1H_DB_PATH  # 统一收口至 Hyperliquid 官方 1H 历史库

# ===== Hyperliquid API =====
HL_INFO_URL = 'https://api.hyperliquid.xyz/info'

# ===== 滚动评估窗口 =====
ROLLING_WINDOWS = ['30D', '60D', '90D']

# ===== Asset Quality Score 权重 =====
# Score = 25%*PF + 20%*Expectancy + 20%*Stability + 15%*RecentAlpha + 10%*MFEMAE + 10%*Diversification
SCORE_WEIGHTS = {
    'pf': 0.25,            # 盈利因子 — 交易质量
    'expectancy': 0.20,    # 每笔交易长期赚多少钱
    'stability': 0.20,     # 30/60/90D 一致性
    'recent_alpha': 0.15,  # 最近是否衰减/改善
    'mfe_mae': 0.10,       # 信号有没有"走对"
    'diversification': 0.10,  # 和现有组合是否重复
}

# 各因子归一化范围 (用于 0~100 映射)
SCORE_RANGES = {
    'pf':       (0.5, 2.5),     # PF 0.5~2.5 → 0~100
    'expectancy': (-0.5, 2.0),  # % per trade
    'stability': (0.0, 1.0),    # 3 窗口一致度
    'recent_alpha': (-1.0, 1.0),  # decay score
    'mfe_mae': (0.0, 3.0),      # MFE/MAE ratio
    'diversification': (0.0, 1.0),  # 1=完全独立, 0=完全重复
}

# ===== 状态机门槛 =====
GATES = {
    # 入选: 快
    'unseen_to_qualified': {
        'min_bars': 720,       # 30 天 * 24h
        'min_signals': 5,
    },
    'qualified_to_shadow': {
        'min_quality_score': 50,
        'min_trades': 10,
        'sustained_evals': 2,  # 连续 2 次评估达标
    },
    'shadow_to_production': {
        'min_quality_score': 65,
        'sustained_evals': 3,  # 连续 3 次评估达标
        'no_major_decay': True,
    },
    # 出选: 慢
    'production_to_decay': {
        'quality_score_below': 45,       # 连续 2 次低于 45
        'consecutive_low_evals': 2,
        'multiple_windows_degrade': True,  # 30D + 60D 同时恶化
    },
    'decay_to_quarantine': {
        'sustained_decay_evals': 3,  # 连续 3 次评估仍 DECAY
    },
    'quarantine_to_qualified': {
        'min_quality_score': 55,
        'sustained_evals': 2,
    },
}

# ===== Quality Trend (质量变化趋势) =====
# G_t = slope(Q_{t-k:t})  — 过去 K 次评估的质量分线性回归斜率
TREND_LOOKBACK = 5       # 用最近 5 次评估计算趋势
#
# 设计说明: 区间不对称 (positive=1.0, negative=-3.0)
#   - "上升"需要每次评估至少 +1 分才算 (过滤噪声)
#   - "下降"容忍每次评估 -2.9 分仍算 MATURE (避免一两次波动就判 DECAYING)
#   - 这是设计意图: V2.0 策略期望值低 (~0%), 质量分波动大, 需要容忍小幅下降
TREND_THRESHOLDS = {
    'strong_positive': 3.0,   # 每次评估平均 +3 分 = 强上升
    'positive': 1.0,          # 每次评估至少 +1 分 = 弱上升 (原 0.5, 调高过滤噪声)
    'flat': -0.5,             # 平坦 (内部使用, 实际 is_flat 区间是 (negative, positive))
    'negative': -3.0,         # 每次评估 -3 分以下 = 下降
}

# ===== Lifecycle 7 状态体系 =====
# 二维: Quality Score (绝对水平) × Quality Trend (变化方向)
#
#                Quality Score
#                  高
#                  ↑
#        ① 高分下降       ② 高分上升
#           DECAYING         MATURE/RISING
#
#        ③ 中分下降       ④ 中分上升
#           DECAYING/WEAK     ⭐ EMERGING/RISING
#                  ↓
#                  低
#
# 第七状态: NEW — 数据不足, 无法判断趋势
#
# 生命周期定义 (不是"预测涨跌", 而是"v2.0 条件交易优势"):
#   NEW       — 历史评估不足, 无法计算 Trend (新标的或数据不够)
#   EMERGING  — 质量还一般, 但明显在改善 (低分+上升)
#   RISING    — 质量较高且继续改善 (中高分+上升) ⭐
#   MATURE    — 质量高且稳定 (高分+平坦)
#   DECAYING  — 质量开始恶化 (高/中高分+下降)
#   WEAK      — 质量低 (低分+下降/平坦)
#   QUARANTINE — 明确不适合 v2.0, 短期禁止重新进入
#
# 核心数学定义:
#   Selection 的目标是 E[T | S=selected] > 0 且 E[T | high_score] > E[T | low_score]
#   Lifecycle 不是"预测涨跌", 而是"v2.0 条件交易优势正在增强/减弱"

LIFECYCLE_THRESHOLDS = {
    'high_score': 65,         # Q >= 65 = 高分
    'mid_score': 45,          # 45 <= Q < 65 = 中分
    'low_score': 45,          # Q < 45 = 低分
}

# NEW 状态: 历史评估次数不足此值 → NEW (无法算 Trend)
MIN_EVALS_FOR_TREND = 2      # 至少 2 次评估才能算趋势

# ===== 滞后轮换机制 =====
ROTATION = {
    'eval_frequency': 'weekly',        # 每周评估一次
    'replacement_margin': 10,          # 新标的分数 > 当前最低 + 10 才候选替换
    'consecutive_confirm': 2,          # 连续 2 次评估都满足才执行替换
    'production_pool_size': 5,         # 生产池上限 (2026-08-22 冻结: Top 5, 14D 轮换)
    'shadow_pool_size': 10,            # 影子池上限
    'exit_score_floor': 45,            # 低于此分进入 DECAY
    'exit_consecutive_evals': 2,        # 连续 N 次低于 floor 才踢出
    # 生命周期优先级 (7 状态):
    #   进场偏好: RISING > MATURE > EMERGING
    #   出场偏好: WEAK > DECAYING
    #   NEW 只进 Shadow, 不进 Production
    #   QUARANTINE 禁止重新进入
    'lifecycle_priority': [
        'RISING', 'MATURE', 'EMERGING', 'NEW', 'DECAYING', 'WEAK', 'QUARANTINE',
    ],
    # 生产池准入: 只有这些状态可以进 Production
    'production_eligible': ['RISING', 'MATURE', 'EMERGING'],
    # Shadow 准入: NEW 也可以进 Shadow 积累数据
    'shadow_eligible': ['RISING', 'MATURE', 'EMERGING', 'NEW'],
    # Cluster Exposure: 仅做监控展示, 不做约束
    # 市场资金集中某个方向 = 信号, 不应人为压制
    'max_per_cluster': 99,           # 不限制
    'cluster_strict': False,          # 不强制
    # 动量选股参数
    'momentum_min_evals': 2,         # 至少 2 次评估才能入选生产池
    'momentum_pool_size': 5,        # 动量选股 Top 5
    # P# 修复 (2026-08-22 回炉): 显式补上缺失键 momentum_min_score — registry.py 引用该键但
    #   ROTATION 段从未定义, 此前一直走 .get 兜底; 数值取原兜底默认 0.1, 行为不变。
    'momentum_min_score': 0.1,
}

# ===== Cluster Exposure (经济因子簇分类) =====
# 不是所有标的都是独立的 Alpha 来源
# NBIS + CRWV + VRT + SMCI = 4 个标的但只有 1 个经济因子 (AI 数据中心)
# 系统流程:
#   Universe → Lifecycle 过滤 → FinalScore 排序 → Cluster Exposure 约束 → Portfolio
#
# 分类定义在 taxonomy.py:
#   AI_SEMI / AI_DATACENTER / OPTICAL / STORAGE / FINANCE / CRYPTO
#   CONSUMER / SOFTWARE / MACRO_ETF / KOREA / AUTO_EV / SPACE
#   HEALTHCARE / ENERGY / INDUSTRIAL / SOCIAL_MEDIA / RATE_SENSITIVE / BEAR_HEDGE / MISC

# ===== 评分置信度 (Confidence) =====
# Confidence = f(交易数量, 有效天数, 数据覆盖率, PF是否inf, 异常交易)
# 最终 FinalScore = f(Q, G, Confidence)
CONFIDENCE = {
    'min_trades': 10,          # 少于 10 笔 → 低置信
    'good_trades': 30,         # 30+ 笔 → 高置信
    'min_days': 30,            # 数据至少覆盖 30 天
    'inf_pf_penalty': 0.3,     # PF=inf 时置信度扣 0.3 (可能只有几笔全赢)
    'single_trade_threshold': 0.5,  # 单笔交易占比 > 50% 总盈亏 → 低置信
}

# 置信度权重 (0~1): 最终乘到 quality_score 上做 final_score
# final_score = quality_score * confidence
# confidence = min(trade_confidence, data_confidence, stability_confidence)

# ===== 预测性验证配置 =====
# T 日 Lifecycle → 未来 5D/10D/20D v2.0 实际交易结果
PREDICTION_HORIZONS = [5, 10, 20]  # 天
PREDICTION_MIN_TRADES = 3          # 未来窗口至少 3 笔交易才有意义

# ===== v2.0 冻结参数 (只读引用) =====
import sys
sys.path.insert(0, _QUANT_DIR)
from backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL

# ===== 数据间隔 =====
INTERVALS = ['1h', '1d', '15m']

# ===== AssetScore v2 — 三层架构 (2026-08-21) =====
#
# 核心理念: "选最强的，而不是追最近最强的。"
#
# 不是找"过去最赚钱的10个股票"，
# 而是找"截至今天，v2.0 对它形成的有效交易统计最强的 10 个资产"。
#
# 三层各自职责清晰，不揉成一个神秘 Score:
#
# ① LongTerm Strength — 主排序键
#    全历史 (上线~T-1): PF + Expectancy + WinRate + Stability + 交易数 + MDD
#    问题: v2.0 在这个标的上有没有长期结构性优势?
#    输出: 0~100 percentile rank, 用于排序
#
# ② Recent Health — 只负责淘汰坏掉的
#    30D/60D/90D: Exp + PF + Trend
#    问题: 过去很强，但最近是不是已经坏了?
#    输出: PASS / FAIL (不参与排名, 只踢人)
#
# ③ Current Context — ATR 链式重排层
#    ATR 已通过 OOS 验证 (Z>3)。
#    L_score 相近的标的归为同档, 同档内按 ATR 链式重排 (pct_diff 门槛)。
#
# 最终流程:
#   Universe 144
#       ↓
#   全历史质量排名 (LongTerm percentile rank)
#       ↓
#   取强者池 Top 30
#       ↓
#   Recent Health 淘汰正在坏掉的 (PASS/FAIL)
#       ↓
#   剩下的按 L_score 排序, ATR 链式重排 (同档内链式交换, pct_diff 门槛)
#       ↓
#   Top 5 (滞后换血 + No-Trade 断崖截断)

ASSET_SCORE_V2 = {
    # ① LongTerm 子指标 (全历史, 用于主排序)
    # 全部做横截面 percentile rank (0~100)
    'long_term_metrics': {
        'pf': 0.25,            # 全历史 PF (中位数, 抗异常)
        'expectancy': 0.30,    # 全历史平均期望 (最核心)
        'win_rate': 0.15,      # 全历史胜率
        'stability': 0.15,     # 正期望率 (n_positive / n_evals)
        'sample_size': 0.10,   # 评估次数 (样本置信度)
        'mdd': 0.05,           # 全历史 MDD (越小越好 → 取反)
    },

    # 强者池大小: 先取 LongTerm Top N 作为候选 (扩大至 50 确保不漏掉近期爆发的黑马如 DRAM)
    'strong_pool_size': 50,

    # ② Recent Health & Liquidity 淘汰门槛
    # 只踢人, 不抬人。低于这些门槛 = FAIL
    'recent_health': {
        'min_exp_30d': 0.0,        # 近 30D 期望必须 >= 0 (绝不选亏钱标的)
        'min_pf_30d': 1.0,         # 近 30D PF 必须 >= 1.0 (总盈利必须大于总亏损)
        'max_decay_trend': -0.15,  # 近期趋势斜率 (< -0.15 = 持续恶化)
        'min_volume_percentile': 50.0, # 排除 24H 成交额后 50% 标的 (保留前 50% 活跃资产，消灭僵尸标的与滑点陷阱)
        # T-74 (2026-09-20): 30D 评估的**最小交易笔数**。低于此数时 exp/pf 是噪声,
        # 不得用作淘汰判据 —— 否则 6~7 笔里输两把就把标的判死 (KORU 09-19 实测:
        # 8 笔 / 胜率 25% / exp=-1.00%, 属样本不足而非标的真实劣化)。
        # 背景: 09-15 Mode A(插针)退役后信号数腰斩, 30D 窗口内交易数由 ~20 笔降至 ~7 笔;
        # 且窗口按自然日滚动, 周末无新交易补入会进一步萎缩样本。
        'min_trades_30d': 8,
    },

    # ③ Context: ATR 链式重排层
    # L_score 差 <= tie_range 的标的归为同档, 同档内按 ATR 百分位链式交换
    # context_reorder_range: LongTerm 分差 <= 此值时, 归为同档 (严格设为 5.0, 杜绝垃圾小盘股跨档逆袭挤掉稳健龙头)
    'context_reorder_range': 5.0,
    'context_pct_diff': 20.0,

    # No-Trade: 不强制选满 N 个
    'no_trade_gap': 15.0,        # U-5 语义澄清: 比较对象是 L_score (六因子加权百分位综合分, 0~100),
    'min_long_term_rank': 40.0,  # 非"名次"。L_score < 40 = 综合百分位太低, 不选。键名保留冻结不改。

    # 最低样本量门槛
    'min_evals': 2,

    # 生产池上限 + 轮换周期 (2026-08-22 冻结: Top 5, 14D 轮换)
    # 链式重排 (恢复): +27.57%, MDD -6.41%, Sharpe 5.842, Calmar 23.04, 5胜2负/7期
    #   — U-1 去重叠口径 (2026-08-22); 旧数字 +42.08% 系窗口重叠复利高估, 作废
    # ATR 敏感性: reorder_range sweep std=4.2 — STABLE
    'pool_size': 5,
    'rotation_days': 14,  # 每 14 天轮换一次选股
    # NOTE: hysteresis_in/out 已移除 — 未在 compute_asset_scores 中实现
}

# ===== 韩股标的 (用 KR session) =====
from trading.signal_builder import KR_STOCK_CODES
