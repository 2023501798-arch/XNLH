# -*- coding: utf-8 -*-
"""
回测引擎陷阱审计 — 经典 + 新型 (2026-08-16 回炉)
====================================================
每个测试 = 一个独立微场景, 隔离一个特定陷阱。
断言失败 = 陷阱实锤 → 修引擎或明确记录为已知偏差。

经典陷阱: T1 前视 / T2 同bar双触优先级 / T3 跳空穿越拒入 / T4 止损劣价成交 /
          T6 空头盈亏符号 / T8 费用足额 / T11 重进刷单 / T12 超时
新型陷阱: T5 trailing 只紧不松 / T7 peak 用前bar(与实盘bar边界对齐) /
          T9 盯市账本收敛 / T10 入场bar即出场不计幻影MFE
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backtest.engine import SLTPEngine  # noqa: E402


def _mk(bars, start='2026-01-05'):  # start = 周一
    """bars: list of (open, high, low, close); 1H UTC index"""
    idx = pd.date_range(start, periods=len(bars), freq='1h', tz='UTC')
    df = pd.DataFrame(bars, columns=['open', 'high', 'low', 'close'], index=idx)
    return df


def _sig(df, vals):
    return pd.Series(vals, index=df.index, dtype=int)


def _sl(df, vals):
    return pd.Series(vals, index=df.index, dtype=float)


# ── T1 前视: 信号 bar 的下一根 open 才入场 ─────────────────────
def test_t1_no_lookahead_entry_next_bar_open():
    df = _mk([(100, 101, 99, 100.5)] * 6)
    sig = _sig(df, [0, 0, 1, 1, 0, 0])          # bar2 出信号
    eng = SLTPEngine(fixed_sl=0.05, trailing_sl=0, take_profit=0,
                     pos_size=1.0, fee_taker=0, fee_maker=0, slippage=0,
                     max_hold=2, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    assert len(trades) == 1
    assert trades[0]['entry_idx'] == 3, '必须在信号 bar (idx=2) 的下一根入场'
    assert trades[0]['entry_price'] == df['open'].iloc[3], '入场价 = 下一根 open'


# ── T2 同 bar SL/TP 双触: SL 优先 (保守) ──────────────────────
def test_t2_same_bar_sl_takes_priority_over_tp():
    # 入场 open=100 (bar1), bar1 内 low=94 触 SL(97) 且 high=116 触 TP(110)
    df = _mk([(100, 100, 100, 100), (100, 116, 94, 100), (100, 101, 99, 100)])
    sig = _sig(df, [1, 0, 0])
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0.10,
                     pos_size=1.0, fee_taker=0, fee_maker=0, slippage=0,
                     stop_slippage_mult=1.0, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    assert trades[0]['exit_type'].startswith('fixed_sl'), \
        '同 bar 双触必须 SL 优先 (保守方向), 不可先算 TP'


# ── T3 跳空穿越动态 SL: 放弃入场 ───────────────────────────────
def test_t3_gap_through_dynamic_sl_skips_entry():
    df = _mk([(100, 101, 99, 100), (98, 99, 97, 98), (98, 99, 97, 98)])
    sig = _sig(df, [1, 0, 0])
    sl = _sl(df, [99.0, np.nan, np.nan])       # 信号bar动态SL=99, 次bar open=98 已穿越
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig, sl_prices=sl)
    assert trades == [], '开盘已越过动态 SL 必须放弃入场 (不追)'


# ── T4 止损劣价成交 (bar 内 gap): 开盘劣于止损价按开盘成交 ──────
def test_t4_stop_fills_at_worse_price_on_intra_gap():
    # 入场 bar1 open=100; bar2 open=95 已低于 SL=97 → 按 open*(1-stop_slip) 成交
    df = _mk([(100, 101, 99, 100), (100, 100.5, 99.5, 100), (95, 96, 94, 95), (95, 96, 94, 95)])
    sig = _sig(df, [1, 1, 1, 1])   # bar0 信号, bar1 正常入场, bar2 跳空至 95 (<SL)
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0.001, stop_slippage_mult=3.0,
                     bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    t = trades[0]
    assert t['exit_type'] == 'fixed_sl'
    expected = 95 * (1 - 0.001 * 3)             # 开盘劣于止损 → 开盘价×止损滑点
    assert abs(t['exit_price'] - expected) < 1e-9, \
        f'bar内跳空止损必须按劣价成交: {t["exit_price"]} vs {expected}'


# ── T5 trailing 只紧不松 ──────────────────────────────────────
def test_t5_trailing_never_loosens():
    # 多头: 峰值抬到 110 → stop=110*0.985=108.35; 随后回落触发, 成交不应优于 stop
    bars = [(100, 100, 100, 100)]               # bar0 信号
    bars += [(100, 105, 99.5, 105)]             # bar1 入场, 收高
    bars += [(105, 110, 104, 109)]              # bar2 峰值抬升 (prev_h=110)
    bars += [(109, 109.5, 107, 107.5)]          # bar3 low 触 stop=108.35
    df = _mk(bars)
    sig = _sig(df, [1, 1, 1, 1])   # 持仓期信号持续
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0.015, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    t = trades[0]
    assert t['exit_type'] == 'trailing_sl'
    assert abs(t['exit_price'] - 110 * 0.985) < 1e-9, \
        'stop 必须锚定历史峰值 110 (只紧不松), 不得回看更早低点'


# ── T6 空头盈亏符号 ───────────────────────────────────────────
def test_t6_short_pnl_sign():
    # 空头 100 → 90: 毛利 +10%
    df = _mk([(100, 101, 99, 100), (100, 101, 89, 90), (90, 91, 89, 90)])
    sig = _sig(df, [-1, 0, 0])
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0,
                     stop_slippage_mult=1.0, max_hold=1, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    assert trades[0]['net_return'] > 0.09, f'空头 100→90 毛利应 ≈+10%, 实际 {trades[0]["net_return"]}'


# ── T7 trailing peak 用前一根已闭合 bar (实盘 bar 边界对齐) ────
def test_t7_peak_uses_prev_closed_bar():
    # bar3 自身 high=112 但 peak 只能用 bar2 的 high=110 (与实盘 1H bar 闭合更新一致)
    bars = [(100, 100, 100, 100), (100, 105, 99.5, 105), (105, 110, 104, 109),
            (109, 112, 107.8, 108)]             # bar3 high 112 不入 peak
    df = _mk(bars)
    sig = _sig(df, [1, 1, 1, 1])   # 持仓期信号持续
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0.015, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    assert trades[0]['exit_type'] == 'trailing_sl'
    assert abs(trades[0]['exit_price'] - 110 * 0.985) < 1e-9, \
        'peak 必须来自 prev bar (110), 不得用当前 bar 未闭合极值 (112)'


# ── T8 费用足额: 零波动往返净损 = 精确成本 ─────────────────────
def test_t8_costs_exact_on_flat_round_trip():
    df = _mk([(100, 100.5, 99.5, 100)] * 4)
    sig = _sig(df, [1, 0, 0, 0])
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0.0005, fee_maker=0.0002, slippage=0.0003,
                     stop_slippage_mult=3.0, max_hold=1, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    t = trades[0]
    expected = ((1 - 0.0003) / (1 + 0.0003) - 1) - (0.0005 + 0.0005)  # 双边滑点+双边费
    assert abs(t['net_return'] - expected) < 1e-9, \
        f'零波动往返净损必须精确等于成本: {t["net_return"]} vs {expected}'


# ── T9 双轨账本收敛 (盯市 vs 清算) ────────────────────────────
def test_t9_dual_ledger_converges():
    rng = np.random.default_rng(7)
    n = 300
    close = 100 * np.cumprod(1 + rng.normal(0, 0.01, n))
    open_ = np.roll(close, 1); open_[0] = 100
    high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.008, n))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.008, n))
    df = _mk(list(zip(open_, high, low, close)))
    sig = pd.Series(rng.choice([-1, 0, 1], n, p=[0.1, 0.8, 0.1]),
                    index=df.index, dtype=int)
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
                     pos_size=1.0, leverage=2.0, fee_taker=0.0005, fee_maker=0.0002,
                     slippage=0.0003, max_hold=3, bar_hours=1.0, reentry_block=True)
    stats, _, _ = eng.run(df, sig)
    # 容忍度 0.1% (严于 B5-3 的 0.5%): 出场 bar 存在乘法(账本A)/加法(账本B)桥接近似,
    # 杠杆放大单笔权益波动时偏差 ~0.03% 量级 — 交易记录本身精确 (见 T8), 此为交叉核对
    assert stats['discrepancy'] < 0.1, f'双轨账本必须收敛: {stats["discrepancy"]}%'


# ── T10 入场同 bar 出场: MAE/MFE 不计幻影 ─────────────────────
def test_t10_same_bar_exit_no_phantom_mfe():
    # 入场即触 SL → mfe 必须为 0 (不得把出场 bar 的反向极值算成机会)
    df = _mk([(100, 101, 99, 100), (100, 100.5, 96.9, 97), (97, 98, 96, 97)])
    sig = _sig(df, [1, 0, 0])
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0,
                     stop_slippage_mult=1.0, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    t = trades[0]
    assert t['exit_type'] == 'fixed_sl_same_bar'
    assert t['mfe'] == 0.0 and t['mae'] == 0.0


# ── T11 reentry_block: 信号连续 5 bar 只做 1 笔 ────────────────
def test_t11_reentry_block_one_trade_per_episode():
    df = _mk([(100, 101, 99, 100.5)] * 8)
    sig = _sig(df, [0, 0, 1, 1, 1, 1, 1, 0])
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0,
                     max_hold=1, bar_hours=1.0, reentry_block=True)
    stats, trades, _ = eng.run(df, sig)
    assert len(trades) == 1, f'同向信号延续只允许 1 笔 (日桶语义), 实际 {len(trades)}'


# ── T12 超时出场 bar 精确性 ───────────────────────────────────
def test_t12_timeout_exits_exactly_at_max_hold():
    df = _mk([(100, 100.5, 99.5, 100)] * 7)
    sig = _sig(df, [0, 1, 1, 1, 1, 1, 0])       # bar1 信号 → bar2 入场, 持仓期持续
    eng = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0,
                     max_hold=3, bar_hours=1.0)
    stats, trades, _ = eng.run(df, sig)
    t = trades[0]
    assert t['exit_type'] == 'timeout'
    assert t['exit_idx'] - t['entry_idx'] == 3, '持仓恰 max_hold 根后超时出场'
