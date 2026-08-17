import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import sqlite3
import pandas as pd
from trading.signal_builder import build_dual_mode_opening_signal

# Connect to database and load data for SNDK and SPCX
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

for symbol in ['SNDK', 'SPCX']:
    print(f"\n==================================================")
    print(f"       {symbol} 历史回测逐笔交易明细 (100% 真实逻辑)       ")
    print(f"==================================================")
    
    df = pd.read_sql(f"SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{symbol}' ORDER BY ts ASC", conn)
    if df.empty:
        print(f"No data for {symbol}")
        continue
        
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    
    sig_df = build_dual_mode_opening_signal(
        sym=symbol,
        ohlcv_raw=df,
        hold_hours=3,
        wick_threshold=0.38,
        body_threshold=0.55
    )
    
    # Simulate trade by trade
    trades = []
    in_pos = False
    entry_bar = None
    entry_price = 0.0
    direction = 0
    stop_price = 0.0
    hold_hours_left = 0
    peak_price = 0.0
    entry_ts = None
    
    for i in range(len(sig_df)):
        row = sig_df.iloc[i]
        curr_ts = row['ts']
        curr_open = row['open']
        curr_high = row['high']
        curr_low = row['low']
        curr_close = row['close']
        signal = row['signal']
        sl = row['sl_price']
        
        # If in position, check exit first
        if in_pos:
            hold_hours_left -= 1
            # Update peak at start of bar / during bar
            if direction == 1:
                # Intrabar peak
                peak_price = max(peak_price, curr_high)
                trailing_level = peak_price * (1 - 0.015)
                # Check 1: Dynamic / Fixed SL
                if curr_low <= stop_price:
                    exit_price = min(curr_open, stop_price) # gap down support
                    exit_type = "SL_HIT (止损)"
                    pnl = (exit_price - entry_price) / entry_price
                    trades.append({
                        'symbol': symbol,
                        'entry_time': str(entry_ts)[:16],
                        'entry_price': entry_price,
                        'exit_time': str(curr_ts)[:16],
                        'exit_price': exit_price,
                        'exit_type': exit_type,
                        'hold_bars': 3 - hold_hours_left,
                        'pnl_unlev': pnl,
                        'pnl_2x': pnl * 2.0 - 0.0010
                    })
                    in_pos = False
                # Check 2: Trailing SL
                elif curr_low <= trailing_level:
                    exit_price = trailing_level
                    exit_type = "TRAILING (追踪)"
                    pnl = (exit_price - entry_price) / entry_price
                    trades.append({
                        'symbol': symbol,
                        'entry_time': str(entry_ts)[:16],
                        'entry_price': entry_price,
                        'exit_time': str(curr_ts)[:16],
                        'exit_price': exit_price,
                        'exit_type': exit_type,
                        'hold_bars': 3 - hold_hours_left,
                        'pnl_unlev': pnl,
                        'pnl_2x': pnl * 2.0 - 0.0010
                    })
                    in_pos = False
                # Check 3: Take Profit +15%
                elif curr_high >= entry_price * 1.15:
                    exit_price = entry_price * 1.15
                    exit_type = "TP_HIT (+15%)"
                    pnl = 0.15
                    trades.append({
                        'symbol': symbol,
                        'entry_time': str(entry_ts)[:16],
                        'entry_price': entry_price,
                        'exit_time': str(curr_ts)[:16],
                        'exit_price': exit_price,
                        'exit_type': exit_type,
                        'hold_bars': 3 - hold_hours_left,
                        'pnl_unlev': pnl,
                        'pnl_2x': pnl * 2.0 - 0.0010
                    })
                    in_pos = False
                # Check 4: Timeout (3 bars)
                elif hold_hours_left <= 0:
                    exit_price = curr_close
                    exit_type = "TIMEOUT (3h)"
                    pnl = (exit_price - entry_price) / entry_price
                    trades.append({
                        'symbol': symbol,
                        'entry_time': str(entry_ts)[:16],
                        'entry_price': entry_price,
                        'exit_time': str(curr_ts)[:16],
                        'exit_price': exit_price,
                        'exit_type': exit_type,
                        'hold_bars': 3,
                        'pnl_unlev': pnl,
                        'pnl_2x': pnl * 2.0 - 0.0010
                    })
                    in_pos = False
                    
        # If not in position, check entry signal
        if not in_pos and signal != 0:
            in_pos = True
            direction = int(signal)
            entry_price = curr_open
            entry_ts = curr_ts
            stop_price = sl if pd.notnull(sl) else entry_price * (1 - 0.03 * direction)
            hold_hours_left = 3
            peak_price = curr_open
            
    # Print trades summary table
    tdf = pd.DataFrame(trades)
    if not tdf.empty:
        print(f"总交易笔数: {len(tdf)}")
        wins = tdf[tdf['pnl_2x'] > 0]
        losses = tdf[tdf['pnl_2x'] <= 0]
        win_rate = len(wins) / len(tdf) * 100
        print(f"胜率: {win_rate:.1f}% (盈利: {len(wins)} 笔 / 亏损: {len(losses)} 笔)")
        total_ret = tdf['pnl_2x'].sum() * 100
        print(f"累计收益 (2x杠杆扣费): {total_ret:+.2f}%")
        print("\n--- 最近 15 笔交易逐笔清单 ---")
        for idx, t in tdf.tail(15).iterrows():
            flag = "🟢 WIN " if t['pnl_2x'] > 0 else "🔴 LOSS"
            print(f"#{idx+1:02d} {flag} | 入场: {t['entry_time']} @ {t['entry_price']:.2f} -> 出场: {t['exit_time']} @ {t['exit_price']:.2f} ({t['exit_type']:<12}) | 持仓: {t['hold_bars']}h | 2x收益: {t['pnl_2x']*100:+.2f}%")
    else:
        print("无交易触发")

conn.close()
