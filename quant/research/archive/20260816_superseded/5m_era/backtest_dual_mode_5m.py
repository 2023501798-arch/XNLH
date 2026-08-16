"""
双模态开盘狙击系统 — 规格正统版 A/B 颗粒度对比测试
====================================================
规格 (用户冻结版, 逐条对应):
  锚定    : 美股开盘首小时 13:00~14:00 UTC 的 RangeHigh / RangeLow, 该时段绝不开仓
  趋势    : 1H 级别 EMA9 (超短动量) / EMA21 (日内多空分水岭)
  窗口    : 14:00~16:00 UTC, 遍历当前 Bar 与前一 Bar
  模态 A  : 插针洗盘 — 下/上影线占比 > 38% (当前或前一Bar) + 收盘站回 EMA21 对侧 + 阳线/阴线确认
  模态 B  : 放量真突破 — Close 击穿 RangeHigh/Low + 实体占比 > 55% + 顺 EMA9 + 阳线/阴线确认
  止损    : A: min(Low_t, Low_{t-1})×0.997 (多) / max(High_t,High_{t-1})×1.003 (空)
            B: Open_t×0.997 (多) / Open_t×1.003 (空)
  时效锁  : SNDK 1h, SPCX 3h; 其余测试 1h
  移动止盈: 峰值回撤 1.5% (SLTPEngine trailing_sl)
  EOD     : 20:00 UTC 强制归零, 绝不过夜
  约束    : 一天最多一仓 | 仅工作日 | 2.0x 杠杆 | Taker 0.05% | 滑点 0.03% (止损腿3x)

A/B 设计 (唯一变量 = 形态识别颗粒度):
  [5m]  5m 原生 K 线形态 + 1H 重采样 EMA 对齐到 5m (毫秒级因果, merge_asof 前向填充)
  [1h]  全 1H K 线形态 (signal_builder.build_dual_mode_opening_signal 正统实现)
"""
import sys, os, sqlite3, json
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal

DB_5M = 'd:/XNLH/data/semiconductor_5m_data.db'
DB_1H = 'd:/XNLH/data/semiconductor_data.db'
CLEAN_START = '2026-07-01'
CLEAN_END = '2026-08-14 21:00'

TARGETS = {
    # sym: (hold_hours, 起始日)  — SPCX 8/10 上市, 全量纳入
    'SNDK': (1, CLEAN_START),
    'MU':   (1, CLEAN_START),
    'SOXL': (1, CLEAN_START),
    'SPCX': (3, '2026-08-10'),
}

COMMON_ENGINE = dict(
    fixed_sl=0.03,           # 3.0% 硬止损兜底
    trailing_sl=0.015,       # 峰值回撤 1.5% 移动止盈
    take_profit=0.99,        # 不设固定止盈, 靠时效锁+移动止盈
    pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
)


def load_5m(sym):
    con = sqlite3.connect(DB_5M)
    df = pd.read_sql(
        'SELECT ts, open, high, low, close, volume FROM ohlcv_5m '
        'WHERE symbol=? AND ts >= ? AND ts <= ? ORDER BY ts',
        con, params=(sym, TARGETS[sym][1], CLEAN_END))
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.drop_duplicates(subset='ts', keep='last').sort_values('ts').reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    return df


def build_dual_mode_5m(sym, df5, hold_hours, wick_threshold=0.38, body_threshold=0.55):
    """规格正统逻辑, 5m 原生形态 + 1H 级别 EMA (merge_asof 因果对齐)"""
    hold_bars = hold_hours * 12

    df = df5.copy()
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date

    # 1H 级别 EMA9/EMA21 (1H 收盘价计算, 只在 1H 收盘后才更新 → 因果)
    h1 = df.set_index('ts')['close'].resample('1h').last().dropna()
    ema9_1h = h1.ewm(span=9, adjust=False).mean()
    ema21_1h = h1.ewm(span=21, adjust=False).mean()
    ref = pd.DataFrame({'ema_9': ema9_1h.shift(1), 'ema_21': ema21_1h.shift(1)})  # shift: 1H收盘后才可用
    ref = ref.dropna()
    df = pd.merge_asof(df, ref.reset_index().rename(columns={'ts': 'ref_ts'}), left_on='ts', right_on='ref_ts')
    df = df.dropna(subset=['ema_9', 'ema_21']).reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date

    df['range_len'] = df['high'] - df['low'] + 1e-9
    df['body_ratio'] = (df['close'] - df['open']).abs() / df['range_len']
    df['lower_wick'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    for cur_date in sorted(df['date_utc'].unique()):
        if cur_date.weekday() >= 5:
            continue
        day = df[df['date_utc'] == cur_date]
        if day.empty:
            continue

        # 锚定区间: 13:00~14:00 UTC 首小时 (12根5m bar); 不足则回退 13:30~14:00
        or_bars = day[(day['hour_utc'] == 13) & (day['ts'].dt.minute < 60)]
        if len(or_bars) < 3:
            or_bars = day[(day['hour_utc'] == 13) & (day['ts'].dt.minute >= 30)]
        if or_bars.empty:
            continue
        range_high = or_bars['high'].max()
        range_low = or_bars['low'].min()

        window = day[day['hour_utc'].isin([14, 15, 16])]
        entered = False
        prev_idx = None

        for idx in window.index:
            if entered or idx < 1:
                prev_idx = idx
                continue
            cur = df.loc[idx]
            prev = df.loc[idx - 1] if idx - 1 in df.index else None
            if prev is None:
                prev_idx = idx
                continue

            wick_lo = max(cur['lower_wick'], prev['lower_wick'])
            wick_hi = max(cur['upper_wick'], prev['upper_wick'])

            bull_sweep = wick_lo > wick_threshold and cur['close'] > cur['ema_21'] and cur['close'] > cur['open']
            bear_sweep = wick_hi > wick_threshold and cur['close'] < cur['ema_21'] and cur['close'] < cur['open']
            bull_break = cur['close'] > range_high and cur['body_ratio'] > body_threshold and cur['close'] > cur['ema_9'] and cur['close'] > cur['open']
            bear_break = cur['close'] < range_low and cur['body_ratio'] > body_threshold and cur['close'] < cur['ema_9'] and cur['close'] < cur['open']

            if bull_sweep or bull_break:
                direction = 1
                sl_val = min(cur['low'], prev['low']) * 0.997 if bull_sweep else cur['open'] * 0.997
            elif bear_sweep or bear_break:
                direction = -1
                sl_val = max(cur['high'], prev['high']) * 1.003 if bear_sweep else cur['open'] * 1.003
            else:
                prev_idx = idx
                continue

            for k in range(hold_bars):
                t_idx = idx + k
                if t_idx < len(df) and df.loc[t_idx, 'date_utc'] == cur_date and df.loc[t_idx, 'hour_utc'] < 20:
                    sig.loc[t_idx] = direction
                    sl_prices.loc[t_idx] = sl_val
            entered = True

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


def run_engine(df_sig, hold_bars, bar_hours):
    engine = SLTPEngine(max_hold=hold_bars + 2, bar_hours=bar_hours,
                        bars_per_year=105120 if bar_hours < 1 else 8760, **COMMON_ENGINE)
    idx_df = df_sig.set_index('ts')
    stats, trades, eq = engine.run(idx_df, idx_df['signal'], sl_prices=idx_df['sl_price'])
    return stats, trades


def mode_breakdown(trades, df_sig):
    rows = []
    for t in trades:
        ei = t['entry_idx']
        bar = df_sig.iloc[ei]
        mode = 'A_sweep' if (t['direction'] == 1 and abs(bar['sl_price'] - min(bar['low'], df_sig.iloc[ei-1]['low']) * 0.997) < 1e-9) or \
                          (t['direction'] == -1 and abs(bar['sl_price'] - max(bar['high'], df_sig.iloc[ei-1]['high']) * 1.003) < 1e-9) else 'B_breakout'
        rows.append({'mode': mode, 'dir': 'LONG' if t['direction'] == 1 else 'SHORT',
                     'ret': t['return'] * 100, 'exit': t['exit_type']})
    return pd.DataFrame(rows)


def main():
    print('=' * 110)
    print('  双模态开盘狙击系统 — 规格正统版 | A/B 颗粒度对比 | 窗口 2026-07-01..08-14 | 2.0x | Taker0.05%+滑点0.03%')
    print('=' * 110)

    summary = []
    for sym, (hold_hours, start) in TARGETS.items():
        df5 = load_5m(sym)
        if len(df5) < 500:
            print(f'\n  [{sym}] 数据不足 ({len(df5)} bars), 跳过')
            continue
        days = df5['date_utc'].nunique()

        for grain in ['5m', '1h']:
            if grain == '5m':
                df_sig = build_dual_mode_5m(sym, df5, hold_hours)
                bar_hours = 1 / 12
                hold_bars = hold_hours * 12
            else:
                con = sqlite3.connect(DB_1H)
                raw = pd.read_sql(
                    'SELECT * FROM ohlcv_1h WHERE symbol=? AND ts >= ? AND ts <= ? ORDER BY ts',
                    con, params=(sym, start, CLEAN_END))
                con.close()
                if len(raw) < 100:
                    continue
                df_sig = build_dual_mode_opening_signal(sym, raw, hold_hours=hold_hours)
                if df_sig is None:
                    continue
                bar_hours = 1.0
                hold_bars = hold_hours

            stats, trades = run_engine(df_sig, hold_bars, bar_hours)
            n_days = df_sig['date_utc'].nunique()
            label = f'{sym}/{grain}'
            print(f'\n  [{label}]  days={n_days}  BuyHold={df5["close"].iloc[-1]/df5["close"].iloc[0]-1:+.1%}')
            for k in ['Trades', 'WR%', 'PF', 'TotalRet%', 'MDD%', 'Sharpe', 'Calmar', 'AvgWin%', 'AvgLoss%', 'discrepancy']:
                print(f'    {k:14s}: {stats[k]}')
            print(f'    ExitTypes     : {stats["ExitTypes"]}')
            mb = mode_breakdown(trades, df_sig)
            if len(mb):
                g = mb.groupby(['mode', 'dir'])['ret'].agg(['count', 'mean', 'sum']).round(2)
                print(g.to_string())
            summary.append({'sym': sym, 'grain': grain, 'days': n_days, **{k: stats[k] for k in
                         ['Trades', 'WR%', 'PF', 'TotalRet%', 'MDD%', 'Sharpe']}})

    print('\n' + '=' * 110)
    s = pd.DataFrame(summary)
    print(s.to_string(index=False))
    out = r'd:\XNLH\data\dual_mode_ab_result.json'
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2, ensure_ascii=False, default=str)
    print(f'\n  saved -> {out}')


if __name__ == '__main__':
    main()
