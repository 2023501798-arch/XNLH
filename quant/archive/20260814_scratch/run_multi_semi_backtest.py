"""
Multi-Asset Semiconductor Strategy Backtest: SNDK, MU, SOXL
===========================================================
Tests the exact same causal logic across all 3 assets.
"""
import sys, sqlite3, pandas as pd, numpy as np

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = 'd:/XNLH/data/semiconductor_data.db'
conn = sqlite3.connect(DB_PATH)

symbols = ['SNDK', 'MU', 'SOXL']
dfs = {}
for s in symbols:
    df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{s}' ORDER BY ts ASC", conn)
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    df.set_index('ts', inplace=True)
    dfs[s] = df
conn.close()

common_idx = dfs['SNDK'].index.intersection(dfs['MU'].index).intersection(dfs['SOXL'].index)
for s in symbols:
    dfs[s] = dfs[s].loc[common_idx].sort_index()

print("=" * 110)
print(f"  【半导体核心资产多标的横向对比回测 (SNDK, MU, SOXL)】")
print(f"  对齐 1H K线: {len(common_idx)} 根 | 时间跨度: {common_idx[0]} 至 {common_idx[-1]}")
print("=" * 110)

def run_backtest_for_symbol(target_sym, ref_sym1, ref_sym2, sl_pct=0.03, tp_pct=0.05, vol_threshold=1.8):
    df = dfs[target_sym].copy()
    r1 = dfs[ref_sym1].copy()
    r2 = dfs[ref_sym2].copy()
    
    df['vol_ma24'] = df['volume'].rolling(24).mean()
    df['vol_surge'] = df['volume'] / df['vol_ma24']
    df['high_24h'] = df['high'].rolling(24).max().shift(1)
    df['low_24h'] = df['low'].rolling(24).min().shift(1)
    
    df['ret_6h'] = df['close'].pct_change(6)
    r1['ret_6h'] = r1['close'].pct_change(6)
    r2['ret_6h'] = r2['close'].pct_change(6)
    
    df['hour'] = df.index.hour
    df['is_us_session'] = df['hour'].isin([13, 14, 15, 16, 17, 18, 19, 20, 21])
    
    signals = pd.Series(0, index=df.index)
    for i in range(25, len(df)):
        if df['is_us_session'].iloc[i] and df['vol_surge'].iloc[i] >= vol_threshold:
            close = df['close'].iloc[i]
            h24 = df['high_24h'].iloc[i]
            l24 = df['low_24h'].iloc[i]
            ret_t = df['ret_6h'].iloc[i]
            ret_r1 = r1['ret_6h'].iloc[i]
            
            if close > h24 and ret_t > 0.01 and ret_r1 > 0.005:
                signals.iloc[i] = 1
            elif close < l24 and ret_t < -0.01 and ret_r1 < -0.005:
                signals.iloc[i] = -1
                
    df['signal'] = signals
    
    initial_cap = 1000.0
    capital = initial_cap
    pos = 0
    entry_p = 0.0
    entry_idx = 0
    trades = []
    fee_rate = 0.0005
    slippage = 0.0005
    
    for i in range(26, len(df)):
        c_open = df['open'].iloc[i]
        c_high = df['high'].iloc[i]
        c_low = df['low'].iloc[i]
        c_close = df['close'].iloc[i]
        prev_sig = df['signal'].iloc[i-1]
        
        if pos != 0:
            held = i - entry_idx
            exit_trade = False
            exit_p = 0.0
            reason = ""
            
            if pos == 1:
                sl_p = entry_p * (1.0 - sl_pct)
                tp_p = entry_p * (1.0 + tp_pct)
                if c_low <= sl_p:
                    exit_p = sl_p * (1.0 - slippage * 2)
                    reason = "SL"
                    exit_trade = True
                elif c_high >= tp_p:
                    exit_p = tp_p * (1.0 - slippage)
                    reason = "TP"
                    exit_trade = True
                elif held >= 24:
                    exit_p = c_close * (1.0 - slippage)
                    reason = "TIMEOUT"
                    exit_trade = True
                elif prev_sig == -1:
                    exit_p = c_open * (1.0 - slippage)
                    reason = "REV"
                    exit_trade = True
                    
                if exit_trade:
                    pnl_pct = (exit_p / entry_p - 1.0) - (fee_rate * 2)
                    capital += capital * 0.5 * pnl_pct
                    trades.append({"pnl_pct": pnl_pct * 100, "reason": reason, "pnl_usd": capital * 0.5 * pnl_pct})
                    pos = 0
                    
            elif pos == -1:
                sl_p = entry_p * (1.0 + sl_pct)
                tp_p = entry_p * (1.0 - tp_pct)
                if c_high >= sl_p:
                    exit_p = sl_p * (1.0 + slippage * 2)
                    reason = "SL"
                    exit_trade = True
                elif c_low <= tp_p:
                    exit_p = tp_p * (1.0 + slippage)
                    reason = "TP"
                    exit_trade = True
                elif held >= 24:
                    exit_p = c_close * (1.0 + slippage)
                    reason = "TIMEOUT"
                    exit_trade = True
                elif prev_sig == 1:
                    exit_p = c_open * (1.0 + slippage)
                    reason = "REV"
                    exit_trade = True
                    
                if exit_trade:
                    pnl_pct = (1.0 - exit_p / entry_p) - (fee_rate * 2)
                    capital += capital * 0.5 * pnl_pct
                    trades.append({"pnl_pct": pnl_pct * 100, "reason": reason, "pnl_usd": capital * 0.5 * pnl_pct})
                    pos = 0
                    
        if pos == 0 and prev_sig != 0:
            pos = prev_sig
            entry_p = c_open * (1.0 + slippage if pos == 1 else 1.0 - slippage)
            entry_idx = i
            
    df_t = pd.DataFrame(trades)
    if not df_t.empty:
        wr = (df_t['pnl_pct'] > 0).sum() / len(df_t) * 100
        ret = (capital / initial_cap - 1.0) * 100
        pf = abs(df_t[df_t['pnl_usd'] > 0]['pnl_usd'].sum() / df_t[df_t['pnl_usd'] < 0]['pnl_usd'].sum()) if (df_t['pnl_usd'] < 0).any() else 99.0
        return {
            "Symbol": target_sym,
            "Total Return": f"{ret:+.2f}%",
            "Win Rate": f"{wr:.1f}%",
            "Profit Factor": f"{pf:.2f}",
            "Trades": len(df_t),
            "TP Count": (df_t['reason'] == 'TP').sum(),
            "SL Count": (df_t['reason'] == 'SL').sum(),
            "Final Capital": f"${capital:.2f}"
        }
    return {"Symbol": target_sym, "Total Return": "0.0%", "Trades": 0}

results = []
results.append(run_backtest_for_symbol('SNDK', 'MU', 'SOXL', sl_pct=0.03, tp_pct=0.05))
results.append(run_backtest_for_symbol('MU', 'SNDK', 'SOXL', sl_pct=0.025, tp_pct=0.045))
# SOXL 波动更大，SL/TP 适当放宽至 4% / 7%
results.append(run_backtest_for_symbol('SOXL', 'SNDK', 'MU', sl_pct=0.04, tp_pct=0.07))

df_summary = pd.DataFrame(results)
print(df_summary.to_string(index=False))
print("=" * 110)
