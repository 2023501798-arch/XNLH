"""
5min 美股高波动股票 趋势追踪 v1 — Donchian 突破核心
====================================================
标的池: SNDK / MU / SOXL (Binance 股票代币, 24/7 交易, 核心波动在美股时段)
干净窗口: 2026-07-01 起 (物理隔离新上市低流动性段)

核心逻辑 (单一函数, 未来晋升 trading/signal_builder.py):
  入场: 5m close 突破前 N 根 Donchian 高/低点
        + 突破 bar 成交量 > vol_mult × 过去20根中位量 (量确认)
        + EMA 趋势过滤 (close 在 EMA_trend 上方只做多, 下方只做空)
        + 仅美股时段 14:00~19:00 UTC 入场 (跳过开盘前30分钟操纵段)
  出场: SLTPEngine 统一管理
        - 动态止损: ATR(14) × atr_mult
        - Chandelier 移动止损 (ATR 吊灯)
        - 最大持仓 3 小时 (硬性日内)
        - 19:55 UTC 信号归零 → 20:00 开盘价硬平仓 (EOD Flat)
成本: Taker 0.05% / Maker 0.02% / 滑点 0.03% (止损腿 3x) / 资金费 0.01%/8h
杠杆: 2.0x
"""
import sys, os, sqlite3, json
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import numpy as np
import pandas as pd

from backtest.engine import SLTPEngine

DB = r'd:\XNLH\data\semiconductor_5m_data.db'
CLEAN_START = '2026-07-01'
END = '2026-08-14 21:00'


def load_5m(sym):
    conn = sqlite3.connect(DB)
    df = pd.read_sql(
        "SELECT ts, open, high, low, close, volume FROM ohlcv_5m "
        "WHERE symbol=? AND ts >= ? AND ts <= ? ORDER BY ts",
        conn, params=(sym, CLEAN_START, END))
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.drop_duplicates(subset='ts', keep='last').set_index('ts')
    return df


def build_trend_5m_signal(df, donchian_n=48, vol_mult=1.5, ema_trend=100,
                          entry_hour_from=14, entry_hour_to=19, atr_n=14, atr_mult=1.8):
    """Donchian 突破 + 量确认 + EMA 过滤。返回含 signal/sl_price 的 DataFrame (因果, 无前视)。"""
    out = df.copy()
    c, h, l, v = out['close'], out['high'], out['low'], out['volume']

    don_hi = h.rolling(donchian_n).max().shift(1)   # 前N根高点 (不含当前bar)
    don_lo = l.rolling(donchian_n).min().shift(1)
    vol_med = v.rolling(20).median().shift(1)
    ema = c.ewm(span=ema_trend, adjust=False).mean()

    # ATR(14)
    tr = pd.concat([
        h - l,
        (h - c.shift(1)).abs(),
        (l - c.shift(1)).abs()
    ], axis=1).max(axis=1)
    atr = tr.rolling(atr_n).mean().shift(1)

    hour = out.index.hour
    dow = out.index.dayofweek
    in_entry_window = (hour >= entry_hour_from) & (hour < entry_hour_to) & (dow < 5)

    break_up = (c > don_hi) & (v > vol_mult * vol_med) & (c > ema)
    break_dn = (c < don_lo) & (v > vol_mult * vol_med) & (c < ema)

    long_sig = break_up & in_entry_window
    short_sig = break_dn & in_entry_window

    sig = pd.Series(0, index=out.index)
    sig[long_sig] = 1
    sig[short_sig] = -1

    # 持仓延续: 信号触发后保持方向直到 反向信号 / EOD 归零 / 时段外归零
    # 引擎按信号变化出场; 这里把信号扩展为持续状态
    pos_state = sig.replace(0, np.nan).ffill().fillna(0).astype(int)

    # EOD / 时段外强制归零: 19:55 后、周末、非美股时段 → 0
    eod = (hour >= 19) & (out.index.minute >= 55)
    outside = ~((hour >= entry_hour_from) & (hour <= 20) & (dow < 5))
    pos_state[eod | outside | (dow >= 5)] = 0

    out['signal'] = pos_state
    out['atr'] = atr

    # 动态止损价: 入场信号 bar 记录 ATR 止损
    sl = pd.Series(np.nan, index=out.index)
    entries = sig != 0
    sl[entries & (sig == 1)] = out['close'][entries & (sig == 1)] - atr[entries & (sig == 1)] * atr_mult
    sl[entries & (sig == -1)] = out['close'][entries & (sig == -1)] + atr[entries & (sig == -1)] * atr_mult
    out['sl_price'] = sl
    return out


def run_symbol(sym, params, engine_params):
    df = load_5m(sym)
    out = build_trend_5m_signal(df, **params)
    engine = SLTPEngine(**engine_params)
    stats, trades, eq = engine.run(out, out['signal'], sl_prices=out['sl_price'], atr=out['atr'])
    return stats, trades, eq, out


def main():
    engine_params = dict(
        fixed_sl=0.03,             # 兜底 3% (动态 ATR 止损优先)
        trailing_sl=0.0,
        take_profit=0.10,          # 趋势单不设紧止盈
        pos_size=1.0,
        leverage=2.0,
        fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0003, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001,
        max_hold_hours=3, bar_hours=1 / 12,
        chandelier_period=24, chandelier_mult=3.0,
        bars_per_year=105120,
    )
    params = dict(donchian_n=48, vol_mult=1.5, ema_trend=100, atr_mult=1.8)

    print('=' * 96)
    print(f'  5m 趋势追踪 v1 (Donchian 突破) | 窗口 {CLEAN_START} .. {END} | 杠杆 2x Taker 0.05%')
    print('=' * 96)

    all_stats = {}
    for sym in ['SNDK', 'MU', 'SOXL']:
        stats, trades, eq, out = run_symbol(sym, params, engine_params)
        all_stats[sym] = stats
        n_days = len(set(out.index.date))
        bh = out['close'].iloc[-1] / out['close'].iloc[0] - 1
        print(f'\n  [{sym}]  bars={len(out)} days={n_days}  BuyHold={bh * 100:+.1f}%')
        for k in ['TotalRet%', 'AnnRet%', 'MDD%', 'Calmar', 'Sharpe', 'Trades', 'WR%', 'PF',
                  'Capital_Expectancy%', 'AvgWin%', 'AvgLoss%', 'AvgHold']:
            print(f'    {k:24s}: {stats[k]}')
        print(f'    ExitTypes               : {stats["ExitTypes"]}')
        print(f'    双轨对账偏差             : {stats["discrepancy"]}%')

    print('\n' + '=' * 96)
    print('  POOL 汇总 (等权单标的独立账户)')
    print('=' * 96)
    tot = pd.Series({s: v['TotalRet%'] for s, v in all_stats.items()})
    print(tot.round(2).to_string())
    print(f'  均值: {tot.mean():+.2f}%   全正: {(tot > 0).sum()}/{len(tot)}')

    ts = datetime.now().strftime('%Y%m%d_%H%M')
    with open(rf'd:\XNLH\data\trend5m_v1_{ts}.json', 'w', encoding='utf-8') as f:
        json.dump({'params': params, 'engine': {k: str(v) for k, v in engine_params.items()},
                   'stats': all_stats}, f, indent=2, ensure_ascii=False, default=str)
    print(f'\n  saved -> d:\\XNLH\\data\\trend5m_v1_{ts}.json')


if __name__ == '__main__':
    main()
