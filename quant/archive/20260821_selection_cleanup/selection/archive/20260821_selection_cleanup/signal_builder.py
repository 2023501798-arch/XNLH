"""
Selection Signal Builder (多时段版)
====================================
核心信号逻辑与 quant.trading.signal_builder.build_dual_mode_opening_signal 100% 同源,
唯一区别: 将硬编码的 US_SESSION_HOURS 改为可配置的 session 参数。

美股标的: US session 13:00~20:00 UTC (NYSE 09:30 EDT)
韩股标的: KR session 00:00~07:00 UTC (KRX 09:00 KST = UTC+9, 无夏令时)

双模态:
  A: 流动性掠夺 (wick > 38%, 站回 EMA21)
  B: 放量突破 (body > 55%, 破开盘区间, 顺 EMA9)

验证目标: SNDK + SPCX (US) 回测结果与实盘基准一致; 韩股用 KR 时段。
"""
import sys
import os
import pandas as pd
import numpy as np
from typing import Optional

# 添加 quant 目录到路径 (不修改 quant, 仅 import)
_quant_dir = os.path.join(os.path.dirname(__file__), '..', 'quant')
if _quant_dir not in sys.path:
    sys.path.insert(0, _quant_dir)

from backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL
from backtest.engine import SLTPEngine


# ===== 时段配置 =====
SESSIONS = {
    'us': {
        'hours': set(range(13, 21)),    # 13:00~20:00 UTC
        'entry_hours': [14, 15, 16],    # 入场窗口
        'eod_hour': 20,                  # EOD 硬清仓
    },
    'kr': {
        'hours': set(range(0, 7)),      # 00:00~06:00 UTC (KRX 09:00~15:00 KST)
        'entry_hours': [1, 2, 3],        # 入场窗口 (开盘后第2~4根bar)
        'eod_hour': 7,                    # EOD 硬清仓 (15:00 KST = 06:00 UTC, 留1h缓冲)
    },
}

# 韩股标的列表
KR_SYMBOLS = {'SAMSUNG', 'SKHYNIX', 'SKHY', 'KORU', 'HANMI', 'KODEX200'}
# EWY 是韩国 ETF 但在美股市场交易, 用 US session
# SPCX 是美股 token, 用 US session


def build_opening_signal(
    sym: str,
    ohlcv_raw: pd.DataFrame,
    session: str = 'us',
    hold_hours: int = 3,
    wick_threshold: float = 0.38,
    body_threshold: float = 0.55
) -> Optional[pd.DataFrame]:
    """
    开盘双模态信号生成 (多时段版)

    逻辑与 quant.trading.signal_builder.build_dual_mode_opening_signal 100% 一致,
    仅将硬编码的 US_SESSION_HOURS / entry_hours / EOD hour 改为 session 参数。
    """
    if session not in SESSIONS:
        raise ValueError("Unknown session: " + session + ". Use 'us' or 'kr'.")

    sess = SESSIONS[session]
    session_hours = sess['hours']
    entry_hours = sess['entry_hours']
    eod_hour = sess['eod_hour']

    df = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    if df.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.sort_values('ts').reset_index(drop=True)
    if df['ts'].duplicated().any():
        df = df[~df['ts'].duplicated(keep='last')].reset_index(drop=True)

    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date

    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    unique_dates = sorted(df['date_utc'].unique())

    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue
        day_indices = df[df['date_utc'] == cur_date].index
        sess_indices = [i for i in day_indices if df.loc[i, 'hour_utc'] in session_hours]
        if len(sess_indices) < 2:
            continue

        open_idx = sess_indices[0]
        range_high = df.loc[open_idx, 'high']
        range_low = df.loc[open_idx, 'low']

        has_entered_today = False

        for idx in sess_indices[1:]:
            hr = df.loc[idx, 'hour_utc']

            # EOD Hard Exit
            if hr >= eod_hour:
                sig.loc[idx] = 0
                continue

            if not has_entered_today and hr in entry_hours:
                cur_bar = df.loc[idx]
                prev_bar = df.loc[idx - 1]

                # Mode A: Liquidity Sweep
                is_bull_sweep = (cur_bar['lower_wick_ratio'] > wick_threshold or prev_bar['lower_wick_ratio'] > wick_threshold) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_sweep = (cur_bar['upper_wick_ratio'] > wick_threshold or prev_bar['upper_wick_ratio'] > wick_threshold) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])

                # Mode B: Clean Breakout
                is_bull_break = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > body_threshold) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_break = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > body_threshold) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])

                if is_bull_sweep or is_bull_break:
                    dir_val = 1
                    sl_val = min(cur_bar['low'], prev_bar['low']) * 0.997 if is_bull_sweep else cur_bar['open'] * 0.997
                    has_entered_today = True
                elif is_bear_sweep or is_bear_break:
                    dir_val = -1
                    sl_val = max(cur_bar['high'], prev_bar['high']) * 1.003 if is_bear_sweep else cur_bar['open'] * 1.003
                    has_entered_today = True
                else:
                    continue

                # Set signal for hold_hours
                for h in range(hold_hours):
                    target_idx = idx + h
                    if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] < eod_hour:
                        sig.loc[target_idx] = dir_val
                        sl_prices.loc[target_idx] = sl_val

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


def get_session(sym):
    """根据标的代码返回 session"""
    if sym in KR_SYMBOLS:
        return 'kr'
    return 'us'


def load_ohlcv(symbols, db_path=None):
    """从 alpha_os.db 加载 OHLCV 数据"""
    import sqlite3
    if db_path is None:
        db_path = os.path.join(_quant_dir, 'data', 'alpha_os.db')
    conn = sqlite3.connect(db_path)
    ph = ','.join(["'" + str(s) + "'" for s in symbols])
    q = "SELECT symbol,ts,open,high,low,close,volume FROM ohlcv_1h WHERE symbol IN (" + ph + ") ORDER BY symbol,ts"
    df = pd.read_sql_query(q, conn)
    conn.close()
    return df


def run_backtest(symbols):
    """对标的列表运行 v2.0 冻结参数回测, 自动选 session"""
    ohlcv = load_ohlcv(symbols)
    print("Loaded " + str(len(ohlcv)) + " bars for " + str(symbols))
    for sym in symbols:
        sd = ohlcv[ohlcv['symbol'] == sym]
        if not sd.empty:
            sess = get_session(sym)
            print("  " + sym + " [" + sess + "]: " + str(len(sd)) + " bars, " + str(sd['ts'].iloc[0]) + " -> " + str(sd['ts'].iloc[-1]))

    engine = SLTPEngine(**DUAL_MODE_V20)
    results = {}

    for sym in symbols:
        sess = get_session(sym)
        print("\n" + "=" * 60)
        print("  Backtesting " + sym + " [" + sess + " session] ...")
        print("=" * 60)

        sig_df = build_opening_signal(sym, ohlcv, session=sess, **DUAL_MODE_V20_SIGNAL)
        if sig_df is None or sig_df.empty:
            print("  No data for " + sym)
            results[sym] = None
            continue

        sig_df['ts'] = pd.to_datetime(sig_df['ts'], utc=True)
        sig_df = sig_df.set_index('ts')
        bt_df = sig_df[['open', 'high', 'low', 'close']].copy()
        signal = sig_df['signal'].copy()
        sl_prices = sig_df['sl_price'].copy()

        n_sig = (signal != 0).sum()
        print("  Bars: " + str(len(bt_df)) + ", Signals: " + str(n_sig))

        stats, trades, equity = engine.run(bt_df, signal, sl_prices=sl_prices)

        print("  Total Return:  " + format(stats['TotalRet%'], '+.2f') + "%")
        print("  Annual Return: " + format(stats['AnnRet%'], '+.2f') + "%")
        print("  Max Drawdown:  " + format(stats['MDD%'], '.2f') + "%")
        print("  Sharpe:        " + format(stats['Sharpe'], '.3f'))
        print("  Calmar:        " + format(stats['Calmar'], '.2f'))
        print("  Trades:        " + str(stats['Trades']))
        print("  Win Rate:      " + format(stats['WR%'], '.1f') + "%")
        print("  Profit Factor: " + format(stats['PF'], '.2f'))
        print("  Avg Hold:      " + format(stats['AvgHold'], '.1f') + " bars")
        print("  Exit Types:    " + str(stats['ExitTypes']))
        print("  Discrepancy:   " + format(stats['discrepancy'], '.4f') + "%")

        results[sym] = {'stats': stats, 'trades_count': len(trades), 'equity': equity, 'session': sess}

    return results


if __name__ == '__main__':
    run_backtest(['SNDK', 'SPCX'])
