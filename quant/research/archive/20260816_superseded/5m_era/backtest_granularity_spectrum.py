"""
双模态开盘系统 — 颗粒度光谱实验 (两条正交线)
=============================================
线 1 原生形态颗粒度: wick/body/OR 在原生 bar 上识别 (5m/15m/30m/1H)
    EMA9/EMA21 固定 1H 级别 (因果 shift, merge_asof) — 唯一变量 = 形态颗粒度
线 2 执行触发精度:   形态固定 1H 定义, 触发在盘中聚合 bar 上 (15m聚合/5m聚合)
    "进行中的 1H bar" = 当小时开始至当前 exec bar 收盘的聚合 OHLC (只用已收盘 bar)
    prev bar = 上一根完整 1H bar; EMA = 1H 级别, 仅含已完整收盘的 1H

统一规格: OR=13:00-14:00 | 窗口=14:00~17:00 (label hour 14/15/16) | wick>38% body>55%
SL: A=针尖外侧0.3% B=起涨点Open外侧0.3% | hold: SNDK/MU/SOXL 1h, SPCX 3h
引擎: SLTPEngine 2.0x | Taker0.05% 滑点0.03%(止损3x) 资金费0.01%/8h | trailing1.5% 硬止3%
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
CLEAN_END = '2026-08-14 21:00'
TARGETS = {'SNDK': 1, 'MU': 1, 'SOXL': 1, 'SPCX': 3}
STARTS = {'SNDK': '2026-07-01', 'MU': '2026-07-01', 'SOXL': '2026-07-01', 'SPCX': '2026-08-10'}

COMMON_ENGINE = dict(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.99,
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
        con, params=(sym, STARTS[sym], CLEAN_END))
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.drop_duplicates(subset='ts', keep='last').sort_values('ts').reset_index(drop=True)
    return df


def resample(df5, rule):
    d = df5.set_index('ts')[['open', 'high', 'low', 'close', 'volume']].resample(rule).agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
    return d.reset_index()


def attach_ema_1h(df_exec):
    """1H 级别 EMA9/21, 因果: 仅用已完整收盘的 1H bar (shift 后 merge_asof)"""
    h1 = df_exec.set_index('ts')['close'].resample('1h').last().dropna()
    ref = pd.DataFrame({
        'ema_9': h1.ewm(span=9, adjust=False).mean().shift(1),
        'ema_21': h1.ewm(span=21, adjust=False).mean().shift(1),
    }).dropna().reset_index().rename(columns={'ts': 'ref_ts'})
    out = pd.merge_asof(df_exec, ref, left_on='ts', right_on='ref_ts')
    return out.dropna(subset=['ema_9', 'ema_21']).reset_index(drop=True)


def bar_anatomy(o, h, l, c):
    rng = h - l + 1e-9
    body = abs(c - o) / rng
    lower = (min(o, c) - l) / rng
    upper = (h - max(o, c)) / rng
    return body, lower, upper


def build_native(sym, df_exec, bars_per_hour, hold_hours):
    """线1: 原生 bar 形态 (wick/body/OR 全在原生颗粒度), EMA 固定 1H 因果"""
    hold_bars = hold_hours * bars_per_hour
    df = attach_ema_1h(df_exec)
    df['hour'] = df['ts'].dt.hour
    df['date'] = df['ts'].dt.date

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    for cur_date in sorted(df['date'].unique()):
        if cur_date.weekday() >= 5:
            continue
        day = df[df['date'] == cur_date]
        or_bars = day[day['hour'] == 13]
        if len(or_bars) < 3:
            or_bars = day[(day['hour'] == 13) & (day['ts'].dt.minute >= 30)]
        if or_bars.empty:
            continue
        rh, rl = or_bars['high'].max(), or_bars['low'].min()

        window = day[day['hour'].isin([14, 15, 16])]
        entered = False
        for idx in window.index:
            if entered or idx < 1:
                continue
            cur, prev = df.loc[idx], df.loc[idx - 1]
            body_c, lo_c, up_c = bar_anatomy(cur['open'], cur['high'], cur['low'], cur['close'])
            body_p, lo_p, up_p = bar_anatomy(prev['open'], prev['high'], prev['low'], prev['close'])
            bull = bear = None
            if (max(lo_c, lo_p) > 0.38 and cur['close'] > cur['ema_21'] and cur['close'] > cur['open']):
                bull = ('A', min(cur['low'], prev['low']) * 0.997)
            elif (cur['close'] > rh and body_c > 0.55 and cur['close'] > cur['ema_9'] and cur['close'] > cur['open']):
                bull = ('B', cur['open'] * 0.997)
            if bull is None:
                if (max(up_c, up_p) > 0.38 and cur['close'] < cur['ema_21'] and cur['close'] < cur['open']):
                    bear = ('A', max(cur['high'], prev['high']) * 1.003)
                elif (cur['close'] < rl and body_c > 0.55 and cur['close'] < cur['ema_9'] and cur['close'] < cur['open']):
                    bear = ('B', cur['open'] * 1.003)
            pick = bull or bear
            if pick is None:
                continue
            direction = 1 if bull else -1
            for k in range(hold_bars):
                t = idx + k
                if t < len(df) and df.loc[t, 'date'] == cur_date and df.loc[t, 'hour'] < 20:
                    sig.loc[t] = direction
                    sl_prices.loc[t] = pick[1]
            entered = True

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


def build_agg(sym, df_exec, bars_per_hour, hold_hours):
    """线2: 形态固定 1H 定义, exec bar (5m/15m) 盘中聚合触发"""
    hold_bars = hold_hours * bars_per_hour
    df = attach_ema_1h(df_exec)
    df['hour'] = df['ts'].dt.hour
    df['date'] = df['ts'].dt.date

    # 进行中的 1H bar (当小时开盘至当前 exec bar 收盘)
    hb = df['ts'].dt.floor('1h')
    df['f_open'] = df.groupby(hb)['open'].transform('first')
    df['f_high'] = df.groupby(hb)['high'].transform(lambda s: s.cummax())
    df['f_low'] = df.groupby(hb)['low'].transform(lambda s: s.cummin())

    # 上一根完整 1H bar
    h1 = df.set_index('ts')[['open', 'high', 'low', 'close']].resample('1h').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna().shift(1)
    h1 = h1.reset_index().rename(columns={'ts': 'ref_ts',
                                          'open': 'p_open', 'high': 'p_high',
                                          'low': 'p_low', 'close': 'p_close'})
    df = pd.merge_asof(df, h1, left_on='ts', right_on='ref_ts').dropna(
        subset=['p_open', 'ema_9']).reset_index(drop=True)
    df['hour'] = df['ts'].dt.hour
    df['date'] = df['ts'].dt.date

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)
    triggers = []

    for cur_date in sorted(df['date'].unique()):
        if cur_date.weekday() >= 5:
            continue
        day = df[df['date'] == cur_date]
        or_bars = day[day['hour'] == 13]
        if len(or_bars) < 3:
            or_bars = day[(day['hour'] == 13) & (day['ts'].dt.minute >= 30)]
        if or_bars.empty:
            continue
        rh, rl = or_bars['high'].max(), or_bars['low'].min()

        window = day[day['hour'].isin([14, 15, 16])]
        entered = False
        for idx in window.index:
            if entered:
                continue
            cur = df.loc[idx]
            o, h, l, c = cur['f_open'], cur['f_high'], cur['f_low'], cur['close']
            po, ph, pl = cur['p_open'], cur['p_high'], cur['p_low']
            body_c, lo_c, up_c = bar_anatomy(o, h, l, c)
            _, lo_p, up_p = bar_anatomy(po, ph, pl, cur['p_close'])

            pick = None
            if (max(lo_c, lo_p) > 0.38 and c > cur['ema_21'] and c > o):
                pick = (1, 'A', min(l, pl) * 0.997)
            elif (c > rh and body_c > 0.55 and c > cur['ema_9'] and c > o):
                pick = (1, 'B', o * 0.997)
            elif (max(up_c, up_p) > 0.38 and c < cur['ema_21'] and c < o):
                pick = (-1, 'A', max(h, ph) * 1.003)
            elif (c < rl and body_c > 0.55 and c < cur['ema_9'] and c < o):
                pick = (-1, 'B', o * 1.003)
            if pick is None:
                continue
            direction, _, sl_val = pick
            for k in range(hold_bars):
                t = idx + k
                if t < len(df) and df.loc[t, 'date'] == cur_date and df.loc[t, 'hour'] < 20:
                    sig.loc[t] = direction
                    sl_prices.loc[t] = sl_val
            triggers.append(cur['ts'])
            entered = True

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df, triggers


def run_engine(df_sig, hold_bars, bar_hours):
    engine = SLTPEngine(max_hold=hold_bars + 2, bar_hours=bar_hours,
                        bars_per_year=105120, **COMMON_ENGINE)
    d = df_sig.set_index('ts')
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])
    return stats, trades


def main():
    variants = [
        ('native_5m', 'n', 12), ('native_15m', 'n', 4), ('native_30m', 'n', 2),
        ('agg15', 'a', 4), ('agg5', 'a', 12),
    ]
    rows = []
    detail = {}

    for sym, hold in TARGETS.items():
        df5 = load_5m(sym)
        if len(df5) < 500:
            print(f'[{sym}] bars={len(df5)} 跳过 (数据不足)')
            continue

        for name, kind, bph in variants:
            if kind == 'n':
                if bph == 12:
                    df_exec = df5.copy()
                else:
                    df_exec = resample(df5, f'{60 // bph}min')
                df_sig = build_native(sym, df_exec, bph, hold)
                trig = None
            else:
                df_exec = df5.copy() if bph == 12 else resample(df5, f'{60 // bph}min')
                df_sig, trig = build_agg(sym, df_exec, bph, hold)

            stats, trades = run_engine(df_sig, hold * bph, 1 / bph)
            tmin = np.mean([t.hour * 60 + t.minute for t in trig]) if trig else np.nan
            rows.append({'sym': sym, 'variant': name, 'trades': stats['Trades'],
                         'WR%': stats['WR%'], 'PF': stats['PF'],
                         'TotalRet%': stats['TotalRet%'], 'MDD%': stats['MDD%'],
                         'Sharpe': stats['Sharpe'], 'AvgWin%': stats['AvgWin%'],
                         'AvgLoss%': stats['AvgLoss%'], 'disc%': stats['discrepancy'],
                         'avg_trigger_min': round(tmin, 1) if not np.isnan(tmin) else '-'})
            detail[f'{sym}_{name}'] = {'stats': {k: stats[k] for k in
                                      ['Trades', 'WR%', 'PF', 'TotalRet%', 'MDD%', 'ExitTypes']},
                                      'triggers': [str(t) for t in (trig or [])]}

        # 1H 正统基准 (canonical)
        con = sqlite3.connect(DB_1H)
        raw = pd.read_sql('SELECT * FROM ohlcv_1h WHERE symbol=? AND ts >= ? AND ts <= ? ORDER BY ts',
                          con, params=(sym, STARTS[sym], CLEAN_END))
        con.close()
        if len(raw) >= 100:
            df_sig = build_dual_mode_opening_signal(sym, raw, hold_hours=hold)
            if df_sig is not None:
                stats, trades = run_engine(df_sig, hold, 1.0)
                rows.append({'sym': sym, 'variant': 'native_1h*', 'trades': stats['Trades'],
                             'WR%': stats['WR%'], 'PF': stats['PF'],
                             'TotalRet%': stats['TotalRet%'], 'MDD%': stats['MDD%'],
                             'Sharpe': stats['Sharpe'], 'AvgWin%': stats['AvgWin%'],
                             'AvgLoss%': stats['AvgLoss%'], 'disc%': stats['discrepancy'],
                         'avg_trigger_min': '-'})

    res = pd.DataFrame(rows)
    pd.set_option('display.width', 200)
    print('=' * 118)
    print('  颗粒度光谱 | 线1: 原生形态 (5m/15m/30m/1H*) | 线2: 1H形态+盘中聚合触发 (agg15/agg5) | 窗口 07-01..08-14')
    print('=' * 118)
    for sym in TARGETS:
        sub = res[res['sym'] == sym]
        if sub.empty:
            continue
        print(f'\n  [{sym}]  (hold={TARGETS[sym]}h)')
        print(sub.drop(columns=['sym']).to_string(index=False))

    out = r'd:\XNLH\data\granularity_spectrum.json'
    with open(out, 'w', encoding='utf-8') as f:
        json.dump({'rows': rows, 'detail': detail}, f, indent=2, ensure_ascii=False, default=str)
    print(f'\n  saved -> {out}')


if __name__ == '__main__':
    main()
