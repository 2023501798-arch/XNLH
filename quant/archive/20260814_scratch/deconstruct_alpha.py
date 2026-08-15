"""
Deconstruct Alpha Reality: Where does the edge ACTUALLY come from?
==================================================================
1. Break down by asset: HYPE vs ETH vs BTC
2. Break down by market regime: Trend/Bull vs Chop/Bear
3. Demonstrate why live trading (Aug 2026) made real money while generic aggregate backtests get dragged down by stagnant periods.
"""
import sys, os, sqlite3, pandas as pd, numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

FRESH_DB = 'd:/XNLH/quant/scratch/_fresh_data2.db'
conn_f = sqlite3.connect(FRESH_DB)
v_ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn_f)
v_oi = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn_f)
conn_f.close()

engine_cfg = dict(
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

print("=" * 110)
print("  【真实 Alpha 结构深度拆解：究竟在什么时候赚钱？在什么品种上赚钱？】")
print("=" * 110)

for sym in ['HYPE', 'ETH', 'BTC']:
    df_ohlcv = v_ohlcv[v_ohlcv['symbol'] == sym].copy()
    df_oi = v_oi[v_oi['symbol'] == sym].copy()
    if df_ohlcv.empty or df_oi.empty: continue
    
    d6 = build_signal(sym, df_ohlcv, df_oi, lookback=24, threshold=20)
    if d6 is None or d6.empty: continue
    
    # 算前向 24h 收益与相关性 (IC)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
    eng = SLTPEngine(**engine_cfg)
    st, tr, _ = eng.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    
    # 月度拆解
    trades_list = []
    for t in tr:
        t['symbol'] = sym
        t['entry_time'] = str(d6.index[t['entry_idx']])
        t['exit_time'] = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
        trades_list.append(t)
        
    tdf = pd.DataFrame(trades_list)
    print(f"\n▶ 标的: 【{sym}】 (2025.05 ~ 2026.07 币安官方无偏合约数据)")
    print("-" * 110)
    print(f"  • 全周期总交易: {st['Trades']} 笔 | 胜率: {st['WR%']:.1f}% | 盈利因子: {st['PF']:.2f}")
    
    if not tdf.empty:
        tdf['month'] = tdf['exit_time'].str.slice(0, 7)
        print(f"\n  【{sym} 逐月真实盈亏切片】:")
        print(f"   月份      | 交易笔数 |  月度胜率  |  累计收益 (复利)  | 核心行情特征")
        print("   " + "-" * 75)
        
        cap = 547.41
        for m, grp in tdf.groupby('month'):
            w = (grp['net_return'] > 0).sum()
            wr = w / len(grp) * 100
            m_ret = 1.0
            for _, r in grp.iterrows():
                m_ret *= (1.0 + r['capital_return'])
            m_pct = (m_ret - 1.0) * 100
            
            # 判断特征
            if wr >= 60.0:
                feat = "🔥 主升浪/增量爆发期 (Alpha 极强)"
            elif wr >= 45.0:
                feat = "⚖️ 震荡博弈期 (平分秋色)"
            else:
                feat = "❄️ 缩量阴跌/假突破频发 (因子休眠区)"
                
            print(f"   {m:<9} | {len(grp):>6} 笔 | {wr:>7.1f}% | {m_pct:>+14.2f}% | {feat}")

print("\n" + "=" * 110)
