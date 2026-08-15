"""
Full Cross-Market Benchmark: SNDK vs MU vs BTC vs ETH
======================================================
Tests the exact same causal strategy across Tech Equities vs Crypto Majors:
Period: 2026-07-03 to 2026-08-14 (1,000 1H Candles)
"""
import sys, sqlite3, pandas as pd, numpy as np

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = 'd:/XNLH/data/semiconductor_data.db'
conn = sqlite3.connect(DB_PATH)

symbols = ['SNDK', 'MU', 'BTC', 'ETH']
dfs = {}
for s in symbols:
    df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{s}' ORDER BY ts ASC", conn)
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    df.set_index('ts', inplace=True)
    dfs[s] = df
conn.close()

common_idx = dfs['SNDK'].index.intersection(dfs['MU'].index).intersection(dfs['BTC'].index).intersection(dfs['ETH'].index)
for s in symbols:
    dfs[s] = dfs[s].loc[common_idx].sort_index()

print("=" * 115)
print(f"  【全市场跨资产横向大对决：闪迪 (SNDK) vs 美光 (MU) vs BTC vs ETH】")
print(f"  完全相同因果撮合规则 | 1000 根 1H K线 ({common_idx[0]} 至 {common_idx[-1]})")
print("=" * 115)

def run_cross_market_test(sym, sl_pct=0.03, tp_pct=0.05, vol_mult=1.8):
    df = dfs[sym].copy()
    
    df['vol_ma24'] = df['volume'].rolling(24).mean()
    df['vol_surge'] = df['volume'] / df['vol_ma24']
    df['high_24h'] = df['high'].rolling(24).max().shift(1)
    df['low_24h'] = df['low'].rolling(24).min().shift(1)
    df['ret_6h'] = df['close'].pct_change(6)
    
    df['hour'] = df.index.hour
    df['is_us_session'] = df['hour'].isin([13, 14, 15, 16, 17, 18, 19, 20, 21])
    
    signals = pd.Series(0, index=df.index)
    for i in range(25, len(df)):
        # 针对美盘时段 + 真实放量突破
        if df['is_us_session'].iloc[i] and df['vol_surge'].iloc[i] >= vol_mult:
            close = df['close'].iloc[i]
            h24 = df['high_24h'].iloc[i]
            l24 = df['low_24h'].iloc[i]
            ret6 = df['ret_6h'].iloc[i]
            
            if close > h24 and ret6 > 0.008:
                signals.iloc[i] = 1
            elif close < l24 and ret6 < -0.008:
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
        wins = df_t[df_t['pnl_usd'] > 0]['pnl_usd'].sum()
        losses = abs(df_t[df_t['pnl_usd'] < 0]['pnl_usd'].sum())
        pf = (wins / losses) if losses > 0 else 99.0
        return {
            "资产标的": sym,
            "资产类别": "科技/半导体代币化" if sym in ['SNDK', 'MU'] else "加密原生主流",
            "净收益率": f"{ret:+.2f}%",
            "胜率": f"{wr:.1f}%",
            "盈亏比": f"{pf:.2f}",
            "总交易笔数": len(df_t),
            "止盈 (TP)": (df_t['reason'] == 'TP').sum(),
            "止损 (SL)": (df_t['reason'] == 'SL').sum(),
            "超时/反转": (df_t['reason'].isin(['TIMEOUT', 'REV'])).sum(),
            "最终权益": f"${capital:,.2f}"
        }
    return {"资产标的": sym, "净收益率": "0.0%", "总交易笔数": 0}

results = []
results.append(run_cross_market_test('SNDK', sl_pct=0.03, tp_pct=0.05, vol_mult=1.8))
results.append(run_cross_market_test('MU', sl_pct=0.025, tp_pct=0.045, vol_mult=1.8))
results.append(run_cross_market_test('BTC', sl_pct=0.025, tp_pct=0.04, vol_mult=1.8))
results.append(run_cross_market_test('ETH', sl_pct=0.03, tp_pct=0.05, vol_mult=1.8))

df_res = pd.DataFrame(results)
print(df_res.to_string(index=False))
print("=" * 115)
