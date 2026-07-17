"""
Cross-Asset Factor Mining
Scan for alpha across 30+ assets: crypto, stocks, commodities, macro.

Hypotheses:
1. BTC crash → altcoin follow (lead-lag)
2. VIX spike → BTC buy opportunity
3. DXY drop → BTC long
4. Gold spike → risk-off → BTC short
5. Cross-crypto momentum/reversal
6. Stock-crypto correlation shifts
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)

# Load BTC 4H
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']
btc_ret = btc['close'].pct_change()

# Load other crypto 1H
crypto_symbols = ['ETH', 'SOL', 'DOGE', 'ADA', 'AVAX', 'NEAR', 'SUI', 'LINK', 'LTC', 'OP']
crypto_data = {}
for sym in crypto_symbols:
    try:
        df = con.execute(f"SELECT ts, close FROM klines WHERE inst_id='{sym}-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
        if len(df) > 100:
            df['ts'] = pd.to_datetime(df['ts'])
            df = df.set_index('ts')
            crypto_data[sym] = df['close']
    except:
        pass

# Load stocks 1H
stock_symbols = ['AAPL', 'AMD', 'AMZN', 'AVGO', 'COIN', 'GOOGL', 'INTC', 'META', 'MSFT', 'MSTR', 'NVDA', 'PLTR', 'QQQ', 'SPY', 'TSLA']
stock_data = {}
for sym in stock_symbols:
    try:
        df = con.execute(f"SELECT ts, close FROM klines WHERE inst_id='{sym}-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
        if len(df) > 100:
            df['ts'] = pd.to_datetime(df['ts'])
            df = df.set_index('ts')
            stock_data[sym] = df['close']
    except:
        pass

# Load commodities 1H
commodity_symbols = ['XAU', 'XAG', 'CL', 'BZ']
commodity_data = {}
for sym in commodity_symbols:
    try:
        df = con.execute(f"SELECT ts, close FROM klines WHERE inst_id='{sym}-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
        if len(df) > 100:
            df['ts'] = pd.to_datetime(df['ts'])
            df = df.set_index('ts')
            commodity_data[sym] = df['close']
    except:
        pass

# Load macro daily
macro_data = {}
for sym in ['VIX', 'DXY', 'US10Y_YF', 'US5Y_YF', 'HYG', 'LQD']:
    try:
        df = con.execute(f"SELECT ts, close FROM macro_daily WHERE symbol='{sym}' ORDER BY ts").fetchdf()
        if len(df) > 100:
            df['ts'] = pd.to_datetime(df['ts'])
            df = df.set_index('ts')
            macro_data[sym] = df['close']
    except:
        pass

con.close()

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

results = []

def test_factor(name, sig, btc_df, engine):
    """Test a signal on BTC 4H, return stats."""
    # Align
    sig_aligned = sig.reindex(btc_df.index, method='ffill').fillna(0).astype(int)
    if sig_aligned.sum() == 0:
        return None
    try:
        stats, trades, _ = engine.run(btc_df, sig_aligned)
        return {
            'name': name,
            'ret': stats['TotalRet%'],
            'mdd': stats['MDD%'],
            'pf': stats['PF'],
            'wr': stats['WR%'],
            'trades': stats['Trades']
        }
    except:
        return None

# ============================================================
# Hypothesis 1: Cross-crypto lead-lag
# ETH/SOL/etc crash → BTC follow?
# ============================================================
print('Scanning cross-crypto lead-lag...')
for sym, prices in crypto_data.items():
    ret_1h = prices.pct_change()
    # Lead by 1-4 bars (1-4 hours)
    for lag in [1, 2, 4]:
        led_ret = ret_1h.shift(lag)
        # When other crypto drops >2%, buy BTC
        sig = pd.Series(0, index=btc.index, dtype=int)
        led_aligned = led_ret.reindex(btc.index, method='ffill')
        for i in range(100, len(btc) - 6):
            if not np.isnan(led_aligned.iloc[i]) and led_aligned.iloc[i] < -0.02:
                for j in range(5):
                    if i+j < len(sig): sig.iloc[i+j] = 1
        r = test_factor(f'{sym}_crash_lag{lag}h_long', sig, btc, engine)
        if r and r['trades'] >= 10:
            results.append(r)

# ============================================================
# Hypothesis 2: VIX spike → BTC buy
# ============================================================
print('Scanning VIX...')
if 'VIX' in macro_data:
    vix = macro_data['VIX']
    vix_ret = vix.pct_change()
    vix_ma20 = vix.rolling(20).mean()
    vix_spike = vix / vix_ma20 - 1  # deviation from MA

    for thresh in [0.1, 0.15, 0.2, 0.3]:
        sig = pd.Series(0, index=btc.index, dtype=int)
        vix_aligned = vix_spike.reindex(btc.index, method='ffill')
        for i in range(100, len(btc) - 6):
            if not np.isnan(vix_aligned.iloc[i]) and vix_aligned.iloc[i] > thresh:
                for j in range(5):
                    if i+j < len(sig): sig.iloc[i+j] = 1
        r = test_factor(f'VIX_spike_{thresh:.0%}_long', sig, btc, engine)
        if r and r['trades'] >= 5:
            results.append(r)

# ============================================================
# Hypothesis 3: DXY drop → BTC long
# ============================================================
print('Scanning DXY...')
if 'DXY' in macro_data:
    dxy = macro_data['DXY']
    dxy_ret_5d = dxy.pct_change(5)

    for thresh in [-0.01, -0.015, -0.02]:
        sig = pd.Series(0, index=btc.index, dtype=int)
        dxy_aligned = dxy_ret_5d.reindex(btc.index, method='ffill')
        for i in range(100, len(btc) - 6):
            if not np.isnan(dxy_aligned.iloc[i]) and dxy_aligned.iloc[i] < thresh:
                for j in range(5):
                    if i+j < len(sig): sig.iloc[i+j] = 1
        r = test_factor(f'DXY_drop_{abs(thresh):.1%}_long', sig, btc, engine)
        if r and r['trades'] >= 5:
            results.append(r)

# ============================================================
# Hypothesis 4: Cross-stock lead-lag
# QQQ/SPY/NVDA crash → BTC follow?
# ============================================================
print('Scanning cross-stock...')
for sym in ['QQQ', 'SPY', 'NVDA', 'TSLA', 'MSTR', 'COIN']:
    if sym in stock_data:
        ret_1h = stock_data[sym].pct_change()
        for lag in [1, 4, 8]:
            led_ret = ret_1h.shift(lag)
            for thresh in [-0.015, -0.02, -0.03]:
                sig = pd.Series(0, index=btc.index, dtype=int)
                led_aligned = led_ret.reindex(btc.index, method='ffill')
                for i in range(100, len(btc) - 6):
                    if not np.isnan(led_aligned.iloc[i]) and led_aligned.iloc[i] < thresh:
                        for j in range(5):
                            if i+j < len(sig): sig.iloc[i+j] = 1
                r = test_factor(f'{sym}_crash_{abs(thresh):.1%}_lag{lag}h', sig, btc, engine)
                if r and r['trades'] >= 5:
                    results.append(r)

# ============================================================
# Hypothesis 5: Gold/Risk-off signals
# ============================================================
print('Scanning commodities...')
if 'XAU' in commodity_data:
    xau_ret = commodity_data['XAU'].pct_change()
    for lag in [1, 4, 8]:
        led_ret = xau_ret.shift(lag)
        for thresh in [0.005, 0.01]:
            sig = pd.Series(0, index=btc.index, dtype=int)
            led_aligned = led_ret.reindex(btc.index, method='ffill')
            for i in range(100, len(btc) - 6):
                if not np.isnan(led_aligned.iloc[i]) and led_aligned.iloc[i] > thresh:
                    for j in range(5):
                        if i+j < len(sig): sig.iloc[i+j] = -1  # Gold up = risk off = BTC short
            r = test_factor(f'XAU_surge_{thresh:.1%}_lag{lag}h_short', sig, btc, engine)
            if r and r['trades'] >= 5:
                results.append(r)

# ============================================================
# Hypothesis 6: BTC volume spike reversal
# ============================================================
print('Scanning BTC volume...')
vol = btc['vol']
vol_ma = vol.rolling(20).mean()
vol_spike = vol / vol_ma

for thresh in [2.0, 2.5, 3.0]:
    sig = pd.Series(0, index=btc.index, dtype=int)
    for i in range(100, len(btc) - 6):
        if not np.isnan(vol_spike.iloc[i]) and vol_spike.iloc[i] > thresh and btc_ret.iloc[i] < -0.01:
            for j in range(5):
                if i+j < len(sig): sig.iloc[i+j] = 1
    r = test_factor(f'vol_spike_{thresh:.1f}x_crash_long', sig, btc, engine)
    if r and r['trades'] >= 5:
        results.append(r)

# ============================================================
# Results
# ============================================================
print()
print('=' * 75)
print('  Cross-Asset Factor Mining Results')
print('=' * 75)
hdr = '  {:<35} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Factor', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
print(hdr)
print('  ' + '-' * 70)

# Sort by PF
results.sort(key=lambda x: x['pf'], reverse=True)
for r in results[:30]:
    print('  {:<35} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
        r['name'][:35], r['ret'], r['mdd'], r['pf'], r['wr'], r['trades']))

print()
print(f'  Total factors tested: {len(results)}')
print(f'  PF > 1.5: {sum(1 for r in results if r["pf"] > 1.5)}')
print(f'  PF > 2.0: {sum(1 for r in results if r["pf"] > 2.0)}')
print('=' * 75)
