"""检查最近两次 6H 信号窗口的因子值和分位数，验证信号是否正确。"""
import sqlite3
import pandas as pd
import sys
import os

DB_PATH = '/opt/xnlh/data/alpha_os.db'
SYMBOLS = ['BTC', 'HYPE', 'ZEC']

def check_signals():
    conn = sqlite3.connect(DB_PATH)

    # 获取 OI 数据
    oi_data = {}
    for symbol in SYMBOLS:
        rows = conn.execute(
            'SELECT ts, oi_value FROM open_interest WHERE symbol=? AND oi_value > 0 ORDER BY ts',
            (symbol,)
        ).fetchall()
        oi_data[symbol] = pd.DataFrame(rows, columns=['ts', 'oi_value'])
        oi_data[symbol]['ts'] = pd.to_datetime(oi_data[symbol]['ts'])
        oi_data[symbol] = oi_data[symbol].set_index('ts')

    # 获取 OHLCV 数据
    ohlcv_data = {}
    for symbol in SYMBOLS:
        rows = conn.execute(
            'SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts',
            (symbol,)
        ).fetchall()
        ohlcv_data[symbol] = pd.DataFrame(rows, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
        ohlcv_data[symbol]['ts'] = pd.to_datetime(ohlcv_data[symbol]['ts'])
        ohlcv_data[symbol] = ohlcv_data[symbol].set_index('ts')

    conn.close()

    print("=" * 80)
    print("最近两次 6H 信号窗口验证")
    print("=" * 80)

    for symbol in SYMBOLS:
        print(f"\n{'='*60}")
        print(f"  {symbol}")
        print(f"{'='*60}")

        oi = oi_data[symbol]
        ohlcv = ohlcv_data[symbol]

        # 聚合到 6H
        o6 = oi['oi_value'].resample('6h').last()
        d6 = ohlcv['close'].resample('6h').last()

        # 内连接 (确保时间对齐)
        combined = d6.to_frame('close').join(o6.to_frame('oi_value'), how='inner')
        combined = combined.dropna()

        # 计算 6H 变化率 (因子值)
        combined['oiv_chg'] = combined['oi_value'].pct_change(1)

        # 滚动分位数 (lookback=24)
        lookback = 24
        combined['p80'] = combined['oiv_chg'].rolling(lookback).quantile(0.80)
        combined['p20'] = combined['oiv_chg'].rolling(lookback).quantile(0.20)

        # 显示最近 6 行
        print(f"\n最近 6 个 6H bar (含因子值和分位数):")
        print(f"{'bar_time':<22} {'oi_value':>14} {'oiv_chg':>12} {'p80':>12} {'p20':>12} {'signal':>8}")
        print("-" * 85)

        recent = combined.tail(6)
        for ts, row in recent.iterrows():
            chg = row['oiv_chg']
            p80 = row['p80']
            p20 = row['p20']

            if pd.isna(chg) or pd.isna(p80) or pd.isna(p20):
                signal = 'N/A'
            elif chg >= p80:
                signal = 'LONG'
            elif chg <= p20:
                signal = 'SHORT'
            else:
                signal = 'FLAT'

            print(f"{str(ts):<22} {row['oi_value']:>14.2f} {chg:>12.6f} {p80:>12.6f} {p20:>12.6f} {signal:>8}")

        # 重点验证最近 2 个闭合 bar
        print(f"\n--- 验证最近 2 个闭合 bar ---")
        last_two = combined.tail(2)
        for ts, row in last_two.iterrows():
            chg = row['oiv_chg']
            p80 = row['p80']
            p20 = row['p20']

            if pd.isna(chg):
                print(f"  {ts}: chg=N/A (首行)")
                continue

            if chg >= p80:
                signal = 'LONG'
                condition = f"chg={chg:.6f} >= p80={p80:.6f}"
            elif chg <= p20:
                signal = 'SHORT'
                condition = f"chg={chg:.6f} <= p20={p20:.6f}"
            else:
                signal = 'FLAT'
                condition = f"p20={p20:.6f} < chg={chg:.6f} < p80={p80:.6f}"

            print(f"  {ts}: {signal} ({condition})")

            # 检查分位数是否退化
            if p80 == p20:
                print(f"    WARNING: 分位数退化 p80==p20={p80:.6f}, 强制 FLAT")

    print(f"\n{'='*80}")
    print("说明:")
    print("  - 因子: oiv_chg_6h = oi_value.pct_change(1) on 6H resample")
    print("  - Lookback: 24 根 6H bar (6天)")
    print("  - 信号: chg >= p80 → LONG, chg <= p20 → SHORT, 中间 → FLAT")
    print("  - 最新 bar 在当前 6H 期间内为未闭合, 上一根为已闭合")
    print("=" * 80)

if __name__ == '__main__':
    check_signals()
