"""
Clean Historical Backtest on Official Binance Vision 2021-2025 Data
===================================================================
Runs:
1. BTC & ETH Year-by-Year Raw Factor Backtest (2021, 2022, 2023, 2024, 2025)
2. BTC & ETH Year-by-Year RegimeGate Filtered Backtest (2021, 2022, 2023, 2024, 2025)
3. 5-Year Full Continuous Compounding Simulation
"""
import sys, os, sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_PATH = 'd:/XNLH/data/binance_vision_2021_2025.db'

ENGINE_PARAMS = dict(
    fee_taker=0.0005,           # 0.05%
    fee_maker=0.0002,           # 0.02%
    slippage=0.0005,            # 0.05%
    stop_slippage_mult=3.0,     # 0.15% 止损滑点
    funding_rate_per_8h=0.0001, # 0.01%/8h
    max_hold_hours=24,          # 24h超时
    bar_hours=6,
    bars_per_year=1460,
    pos_size=0.33,
    leverage=1.0,
    fixed_sl=0.05,              # 5% SL
    trailing_sl=0.04,           # 4% Trail
    take_profit=0.05            # 5% TP
)

IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

def run_backtest_suite():
    print("=" * 95)
    print("  【币安官方 2021-2025 全量数据独立回测 (BTC & ETH 5年全景)】")
    print(f"  数据源: {DB_PATH}")
    print("=" * 95)

    conn = sqlite3.connect(DB_PATH)
    ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn)
    oi_raw = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn)
    conn.close()

    print(f"  已加载底层数据: {len(ohlcv_raw):,d} 根 K线, {len(oi_raw):,d} 条 OI 记录\n")

    for sym in ['BTC', 'ETH']:
        print(f"\n{'#'*95}")
        print(f"  标的: {sym} (2021-01-01 ~ 2025-12-31)")
        print(f"{'#'*95}")

        d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
        d6 = d6.copy()
        d6['oi_chg'] = d6['oiv'].pct_change(1)
        d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
        d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()

        # Compute causal 7D IC
        ic_7d = pd.Series(np.nan, index=d6.index)
        for i in range(28, len(d6)):
            chunk = d6.iloc[i-28:i]
            v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
            if len(v) >= 15:
                ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
                ic_7d.iloc[i] = ic if not np.isnan(ic) else 0

        # Gated signal
        signal_raw = d6['signal'].astype(int).copy()
        signal_gated = signal_raw.copy()
        for i in range(len(d6)):
            if signal_gated.iloc[i] != 0:
                ic_val = ic_7d.iloc[i]
                act_val = d6['activity'].iloc[i]
                if np.isnan(ic_val) or np.isnan(act_val) or not (ic_val > IC_THRESHOLD and act_val >= ACTIVITY_THRESHOLD):
                    signal_gated.iloc[i] = 0

        # ----------------------------------------------------------------------
        # A. Year-by-Year Comparison (Raw vs Gated)
        # ----------------------------------------------------------------------
        print(f"\n--- [{sym}] 逐年回测对照表 (2021 ~ 2025) ---")
        print(f"  {'年份':<6} | {'模式':<8} | {'交易笔数':>8} | {'胜率':>7} | {'盈亏比':>7} | {'净收益率':>11} | {'最大回撤':>9}")
        print("  " + "-" * 80)

        engine = SLTPEngine(**ENGINE_PARAMS)

        for y in range(2021, 2026):
            s_dt = f"{y}-01-01"
            e_dt = f"{y}-12-31 23:59:59"

            # 1. Raw
            sub_d6_raw = d6[(d6.index >= s_dt) & (d6.index <= e_dt)]
            if not sub_d6_raw.empty:
                stats_raw, trades_raw, eq_raw = engine.run(sub_d6_raw[['open', 'high', 'low', 'close']], signal_raw[sub_d6_raw.index])
                n_r = len(trades_raw)
                wr_r = stats_raw.get('WR%', 0)
                pf_r = stats_raw.get('PF', 0)
                ret_r = stats_raw.get('TotalRet%', 0)
                mdd_r = stats_raw.get('MDD%', 0)
            else:
                n_r, wr_r, pf_r, ret_r, mdd_r = 0, 0, 0, 0, 0

            # 2. Gated
            sub_d6_gated = d6[(d6.index >= s_dt) & (d6.index <= e_dt)]
            if not sub_d6_gated.empty:
                stats_g, trades_g, eq_g = engine.run(sub_d6_gated[['open', 'high', 'low', 'close']], signal_gated[sub_d6_gated.index])
                n_g = len(trades_g)
                wr_g = stats_g.get('WR%', 0)
                pf_g = stats_g.get('PF', 0)
                ret_g = stats_g.get('TotalRet%', 0)
                mdd_g = stats_g.get('MDD%', 0)
            else:
                n_g, wr_g, pf_g, ret_g, mdd_g = 0, 0, 0, 0, 0

            print(f"  {y:<6} | 裸跑     | {n_r:>8,d} | {wr_r:>6.1f}% | {pf_r:>7.2f} | {ret_r:>+10.2f}% | {mdd_r:>8.2f}%")
            print(f"  {y:<6} | 门控过滤 | {n_g:>8,d} | {wr_g:>6.1f}% | {pf_g:>7.2f} | {ret_g:>+10.2f}% | {mdd_g:>8.2f}%")
            print("  " + "-" * 80)

        # ----------------------------------------------------------------------
        # B. 5-Year Full Continuous Compounding (2021 ~ 2025)
        # ----------------------------------------------------------------------
        print(f"\n--- [{sym}] 5 年全量连续复利 (2021-01-01 ~ 2025-12-31, 初始 $547) ---")
        sub_5y = d6[(d6.index >= '2021-01-01') & (d6.index <= '2025-12-31')]
        stats_5y, trades_5y, eq_5y = engine.run(sub_5y[['open', 'high', 'low', 'close']], signal_gated[sub_5y.index])
        
        cap = 547.0
        for t in trades_5y:
            r = t.get('capital_return', t.get('return', 0))
            cap += cap * r
            
        print(f"  • 门控 5 年总笔数: {len(trades_5y):,d} 笔")
        print(f"  • 门控 5 年胜率  : {stats_5y.get('WR%', 0):.1f}%")
        print(f"  • 门控 5 年 PF   : {stats_5y.get('PF', 0):.2f}")
        print(f"  • 门控 5 年复利  : $547.00 ──> ${cap:,.2f} ({((cap/547.0)-1)*100:+,.2f}%)")

    print("\n" + "=" * 95)
    print("  官方 5 年历史全量回测执行完毕。")
    print("=" * 95)

if __name__ == '__main__':
    run_backtest_suite()
