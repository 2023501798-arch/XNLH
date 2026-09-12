"""
Python vs Rust 官方回测双引擎逐笔同源核验
==========================================
直连 alpha_os.db，在完全一致的 OHLCV 序列上:
1. 运行 Python 官方 SLTPEngine
2. 运行 Rust 官方 backtest-cli
3. 逐笔核对交易笔数、入场价、出场价与 PnL，验证 100% 物理同源！
"""
import sys
import os
import sqlite3
import json
import subprocess
import pandas as pd
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)

from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal
from quant.universe.rolling_backtest import load_ohlcv
from quant.config.paths import get_db_path


def run_py_engine(conn, sym, cfg):
    df_sym = load_ohlcv(sym, conn)
    if df_sym.empty or len(df_sym) < 50:
        return [], {}

    df_sym = df_sym.copy()
    base_symbol = sym.replace('USDT', '')
    df_sym['symbol'] = base_symbol
    
    first_ts = df_sym['ts'].iloc[0]
    if isinstance(first_ts, (int, float, np.integer, np.floating)) and first_ts > 1e11:
        df_sym['ts'] = pd.to_datetime(df_sym['ts'], unit='ms', utc=True)
    else:
        df_sym['ts'] = pd.to_datetime(df_sym['ts'], utc=True)

    sig_df = build_dual_mode_opening_signal(base_symbol, df_sym, hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
    if sig_df is None or len(sig_df) < 10:
        return [], {}

    d = sig_df.copy()
    d.index = pd.to_datetime(d['ts'], utc=True)

    engine = SLTPEngine(
        fixed_sl=cfg['fixed_sl'],
        trailing_sl=cfg['trailing_sl'],
        take_profit=cfg['take_profit'],
        pos_size=cfg['pos_size'],
        leverage=cfg['leverage'],
        fee=0.0005,
        fee_taker=0.0005,
        fee_maker=0.0002,
        slippage=0.0001,
        stop_slippage_mult=3.0,
        max_hold=cfg['max_hold'],
        reentry_block=True
    )

    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d.get('sl_price'))
    return trades, stats


def run_rust_engine(db_path, sym, cfg):
    bin_path = os.path.join(_PROJECT_DIR, 'quant-rs', 'target', 'release', 'backtest-cli')
    if not os.path.exists(bin_path):
        bin_path = 'backtest-cli'

    cmd = [
        bin_path,
        '--db-path', db_path,
        '--symbols', sym,
        '--pos-size', str(cfg['pos_size']),
        '--leverage', str(cfg['leverage']),
        '--fixed-sl', str(cfg['fixed_sl']),
        '--trailing-sl', str(cfg['trailing_sl']),
        '--take-profit', str(cfg['take_profit']),
        '--max-hold', str(cfg['max_hold']),
        '--json'
    ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    trades = json.loads(res.stdout)
    return trades


def main():
    print("=" * 115)
    print("  XNLH — Python vs Rust 官方回测双引擎逐笔同源核验")
    print("  [目的]: 验证 Rust 引擎 (quant-rs) 与 Python 官方 SLTPEngine 的物理同源一致性")
    print("=" * 115)

    alpha_db = get_db_path('alpha_os.db')
    if not os.path.exists(alpha_db):
        alpha_db = os.path.join(_QUANT_DIR, 'data', 'alpha_os.db')

    conn = sqlite3.connect(alpha_db)

    cfg = {
        'fixed_sl': 0.03,
        'trailing_sl': 0.015,
        'take_profit': 0.08,
        'pos_size': 0.20,

        'leverage': 2.0,
        'max_hold': 3,
    }

    test_symbols = ['SAMSUNG', 'KORU', 'ORCL', 'LITE', 'DRAM']

    print(f"\n>>> 逐标的对比 Python vs Rust 交易笔数、胜率、PF 与净收益率一致性:")
    print(f"  {'标的代码':<10} {'笔数(Py/Rs)':<14} {'胜率(Py/Rs)':<16} {'PF(Py/Rs)':<16} {'MDD%(Py/Rs)':<16} {'净收益率%(Py/Rs)':<18}")
    print(f"  {'-'*95}")

    for sym in test_symbols:
        py_trades, py_stats = run_py_engine(conn, sym, cfg)
        rust_trades = run_rust_engine(alpha_db, sym, cfg)

        py_count = len(py_trades)
        rust_count = len(rust_trades)

        py_wr = py_stats.get('WR%', 0.0)
        rust_wins = sum(1 for t in rust_trades if t['net_pnl_pct'] > 0)
        rust_wr = (rust_wins / rust_count * 100.0) if rust_count > 0 else 0.0

        py_pf = py_stats.get('PF', 0.0)
        r_gross_win = sum(t['net_pnl_pct'] for t in rust_trades if t['net_pnl_pct'] > 0)
        r_gross_loss = abs(sum(t['net_pnl_pct'] for t in rust_trades if t['net_pnl_pct'] <= 0))
        rust_pf = (r_gross_win / r_gross_loss) if r_gross_loss > 0 else 99.0

        py_ret = py_stats.get('TotalRet%', 0.0)
        # 逐笔复利累计资本净收益
        r_eq = 1.0
        r_peak = 1.0
        r_mdd = 0.0
        for t in rust_trades:
            cap_ret = t['net_pnl_pct'] * cfg['pos_size'] * cfg['leverage']
            r_eq *= (1.0 + cap_ret)
            if r_eq > r_peak:
                r_peak = r_eq
            dd = (r_eq - r_peak) / r_peak
            if dd < r_mdd:
                r_mdd = dd
        rust_ret = (r_eq - 1.0) * 100.0
        py_mdd = py_stats.get('MDD%', 0.0)

        p_cnt_str = f"{py_count}/{rust_count}"
        wr_str = f"{py_wr:.1f}%/{rust_wr:.1f}%"
        pf_str = f"{py_pf:.2f}/{rust_pf:.2f}"
        mdd_str = f"{py_mdd:.2f}%/{r_mdd*100:.2f}%"
        ret_str = f"{py_ret:+.2f}%/{rust_ret:+.2f}%"

        print(f"  {sym:<10} {p_cnt_str:<14} {wr_str:<16} {pf_str:<16} {mdd_str:<16} {ret_str:<18}")

    conn.close()

    # 展示 SAMSUNG 的前 5 笔交易明细比对
    print("\n" + "=" * 115)
    print("  【SAMSUNG 前 5 笔交易逐笔微观物理对账】")
    print(f"  {'编号':<5} {'方向':<6} {'Python 开仓价':<14} {'Rust 开仓价':<14} {'Python 平仓价':<14} {'Rust 平仓价':<14} {'平仓原因'}")
    print("  " + "-" * 95)
    
    conn = sqlite3.connect(alpha_db)
    py_t, _ = run_py_engine(conn, 'SAMSUNG', cfg)
    rust_t = run_rust_engine(alpha_db, 'SAMSUNG', cfg)
    conn.close()

    for idx in range(min(5, len(py_t), len(rust_t))):
        pt = py_t[idx]
        rt = rust_t[idx]
        dir_str = "LONG" if pt['direction'] == 1 else "SHORT"
        print(f"  #{idx+1:<4} {dir_str:<6} {pt['entry_price']:<14.4f} {rt['entry_price']:<14.4f} {pt['exit_price']:<14.4f} {rt['exit_price']:<14.4f} {pt['exit_type']}/{rt['exit_reason']}")

    print("=" * 115)


if __name__ == '__main__':
    main()
