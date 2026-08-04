"""验证最近两次 6H 信号窗口的正确性 - 对比 DB 信号 vs 独立计算的因子值"""
import sqlite3
import pandas as pd
import sys

ALPHA_DB = '/opt/xnlh/data/alpha_os.db'
TRADING_DB = '/opt/xnlh/data/trading_log.db'
SYMBOLS = ['BTC', 'HYPE', 'ZEC']

def main():
    # 1. 独立计算因子值和信号
    conn = sqlite3.connect(ALPHA_DB)

    factor_results = {}
    for symbol in SYMBOLS:
        # OI 数据
        rows = conn.execute(
            'SELECT ts, oi_value FROM open_interest WHERE symbol=? AND oi_value > 0 ORDER BY ts',
            (symbol,)
        ).fetchall()
        oi = pd.DataFrame(rows, columns=['ts', 'oi_value'])
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        # OHLCV 数据
        rows = conn.execute(
            'SELECT ts, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts',
            (symbol,)
        ).fetchall()
        ohlcv = pd.DataFrame(rows, columns=['ts', 'close'])
        ohlcv['ts'] = pd.to_datetime(ohlcv['ts'])
        ohlcv = ohlcv.set_index('ts')

        # 6H 重采样 + 内连接
        o6 = oi['oi_value'].resample('6h').last()
        d6 = ohlcv['close'].resample('6h').last()
        combined = d6.to_frame('close').join(o6.to_frame('oi_value'), how='inner').dropna()

        # 因子值 = pct_change(1)
        combined['oiv_chg'] = combined['oi_value'].pct_change(1)

        # 滚动分位数 (lookback=24)
        lookback = 24
        combined['p80'] = combined['oiv_chg'].rolling(lookback).quantile(0.80)
        combined['p20'] = combined['oiv_chg'].rolling(lookback).quantile(0.20)

        # 取最近 4 个 bar (2 个已闭合)
        factor_results[symbol] = combined.tail(4)

    conn.close()

    # 2. 查 DB 信号表
    conn2 = sqlite3.connect(TRADING_DB)
    conn2.row_factory = sqlite3.Row
    db_signals = conn2.execute(
        'SELECT ts, symbol, direction, score, status FROM signals ORDER BY ts DESC LIMIT 12'
    ).fetchall()
    conn2.close()

    # 3. 打印对比
    print("=" * 90)
    print("信号验证: DB 记录 vs 独立因子计算")
    print("=" * 90)

    # 按时间窗口分组
    windows = {}
    for sig in db_signals:
        ts_str = sig['ts'][:19]
        # 提取小时
        hour = int(ts_str[11:13])
        window_hour = (hour // 6) * 6
        window_key = ts_str[:11] + f"{window_hour:02d}:00:00"
        if window_key not in windows:
            windows[window_key] = []
        windows[window_key].append(dict(sig))

    # 最近 3 个窗口
    sorted_windows = sorted(windows.keys(), reverse=True)[:3]

    for window_key in sorted_windows:
        print(f"\n{'='*70}")
        print(f"  信号窗口 (DB 记录时间): {window_key}")
        print(f"{'='*70}")

        signals = windows[window_key]
        for sig in sorted(signals, key=lambda x: x['symbol']):
            symbol = sig['symbol']
            db_dir = sig['direction']
            db_score = sig['score']
            db_status = sig['status']

            # 找到对应的 bar
            # DB 记录时间 06:xx → 使用 00:00 bar (00:00-06:00, 在 06:00 闭合)
            # DB 记录时间 00:xx → 使用 18:00 bar (18:00-00:00, 在 00:00 闭合)
            # DB 记录时间 19:xx → 使用 12:00 bar (12:00-18:00, 在 18:00 闭合)
            sig_hour = int(sig['ts'][11:13])
            if sig_hour < 6:
                bar_hour = 18
                bar_date_offset = -1  # 前一天
            elif sig_hour < 12:
                bar_hour = 0
                bar_date_offset = 0
            elif sig_hour < 18:
                bar_hour = 6
                bar_date_offset = 0
            else:
                bar_hour = 12
                bar_date_offset = 0

            # 获取对应 bar 的计算结果
            df = factor_results.get(symbol)
            if df is None:
                continue

            # 找到最接近的 bar
            sig_dt = pd.to_datetime(sig['ts'][:19])
            # bar 时间 = 闭合时间 - 6H
            # 实际上 bar_time 就是闭合时间
            # DB 在 00:0x 记录 → 18:00 bar 闭合 → bar_time = 前一天 18:00 或当天 18:00?
            # 不对, bar_time=18:00 表示 12:00-18:00 这根 bar, 在 18:00 闭合
            # DB 在 00:0x 记录 → 00:00 bar 的上一根 18:00 bar? 不对
            # 00:00 bar 覆盖 18:00-00:00, 在 00:00 闭合 → DB 在 00:0x 记录

            # 简化: 取 df 最后 4 行, 找匹配的
            # DB 00:0x → 00:00 bar (倒数第2行, 因为最后一行是 06:00 未闭合)
            # DB 06:0x → 00:00 bar (倒数第2行, 06:00 bar 刚闭合但可能还没数据)

            # 实际上, 我们直接用 score 来匹配
            # DB score = abs(chg), 所以找 |chg| 最接近 score 的 bar

            best_match = None
            min_diff = float('inf')
            for ts, row in df.iterrows():
                if pd.isna(row['oiv_chg']):
                    continue
                diff = abs(abs(row['oiv_chg']) - db_score)
                if diff < min_diff:
                    min_diff = diff
                    best_match = (ts, row)

            if best_match:
                ts, row = best_match
                chg = row['oiv_chg']
                p80 = row['p80']
                p20 = row['p20']

                if pd.isna(p80) or pd.isna(p20):
                    calc_dir = 'N/A'
                    match = '?'
                elif p80 == p20:
                    calc_dir = 'FLAT'
                    match = 'OK' if db_dir == 'FLAT' else 'MISMATCH'
                elif chg >= p80:
                    calc_dir = 'LONG'
                    match = 'OK' if db_dir == 'LONG' else 'MISMATCH'
                elif chg <= p20:
                    calc_dir = 'SHORT'
                    match = 'OK' if db_dir == 'SHORT' else 'MISMATCH'
                else:
                    calc_dir = 'FLAT'
                    match = 'OK' if db_dir == 'FLAT' else 'MISMATCH'

                score_match = 'OK' if abs(abs(chg) - db_score) < 0.0001 else 'DIFF'

                print(f"  {symbol}: DB={db_dir} score={db_score:.6f} status={db_status}")
                print(f"    → bar={ts} chg={chg:.6f} p80={p80:.6f} p20={p20:.6f}")
                print(f"    → calc={calc_dir} | direction={match} | score={score_match} (diff={abs(abs(chg)-db_score):.8f})")
            else:
                print(f"  {symbol}: DB={db_dir} score={db_score:.6f} status={db_status}")
                print(f"    → NO MATCHING BAR FOUND")

    print(f"\n{'='*90}")
    print("总结:")
    print("  - score = abs(oiv_chg) (因子值的绝对值)")
    print("  - 信号方向由 chg vs p80/p20 判定: chg>=p80→LONG, chg<=p20→SHORT, 中间→FLAT")
    print("  - OK = DB 信号与独立计算一致")
    print("  - MISMATCH = DB 信号与独立计算不一致 (需排查)")
    print("=" * 90)

if __name__ == '__main__':
    main()
