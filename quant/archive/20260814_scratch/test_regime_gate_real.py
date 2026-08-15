"""
Test RegimeGate filtering on real data (d:/XNLH/data/alpha_os.db)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

from trading.signal_builder import build_signal
from trading.regime_gate import RegimeGate
from backtest.engine import SLTPEngine

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=" * 80)
print("  RegimeGate 门控过滤效果测试 (真实数据库: d:/XNLH/data/alpha_os.db)")
print("=" * 80)

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

for sym in ['HYPE', 'ZEC', 'ETH', 'BTC']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None or len(d6) < 100:
        continue
    
    d6 = d6.dropna(subset=['chg'])
    
    d6['fwd_ret'] = d6['close'].shift(-1) / d6['close'] - 1
    
    roll_ic = []
    roll_act = []
    
    chg_vals = d6['chg'].values
    ret_vals = d6['fwd_ret'].values
    
    for i in range(len(d6)):
        if i < 28:
            roll_ic.append(np.nan)
            roll_act.append(np.nan)
        else:
            sub_chg = chg_vals[i-28:i]
            sub_ret = ret_vals[i-28:i]
            if np.std(sub_chg) > 1e-8 and np.std(sub_ret) > 1e-8:
                ic_val, _ = stats.spearmanr(sub_chg, sub_ret)
            else:
                ic_val = 0.0
            act_val = np.mean(np.abs(sub_chg)) * 100
            roll_ic.append(ic_val)
            roll_act.append(act_val)
            
    d6['ic_7d'] = roll_ic
    d6['activity_7d'] = roll_act
    
    # Gate Condition: ic_7d > 0.10 AND activity >= 1.452%
    gate_pass = (d6['ic_7d'] > 0.10) & (d6['activity_7d'] >= 1.452)
    
    gated_sig = d6['signal'].copy()
    gated_sig[~gate_pass] = 0
    
    # Run comparison: Raw vs Gated
    eng_raw = SLTPEngine(**ENGINE_PARAMS)
    s_raw, t_raw, _ = eng_raw.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    
    eng_gated = SLTPEngine(**ENGINE_PARAMS)
    s_gated, t_gated, _ = eng_gated.run(d6[['open', 'high', 'low', 'close']], gated_sig)
    
    pass_pct = gate_pass.mean() * 100
    
    print(f"\n[{sym}] 全周期 ({d6.index[0].strftime('%Y-%m-%d')} ~ {d6.index[-1].strftime('%Y-%m-%d')})")
    print(f"  门控放行比例: {gate_pass.sum()} / {len(d6)} bars ({pass_pct:.1f}%)")
    print(f"  裸跑 (No Gate)   : {len(t_raw)} trades | WR={s_raw.get('WR%',0)}% | PF={s_raw.get('PF',0)} | TotalRet={s_raw.get('TotalRet%',0)}% | MDD={s_raw.get('MDD%',0)}%")
    print(f"  门控 (RegimeGate): {len(t_gated)} trades | WR={s_gated.get('WR%',0)}% | PF={s_gated.get('PF',0)} | TotalRet={s_gated.get('TotalRet%',0)}% | MDD={s_gated.get('MDD%',0)}%")

conn.close()
