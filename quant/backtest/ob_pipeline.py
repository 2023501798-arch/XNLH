"""
盘口因子一键 Pipeline
====================
输入一个信号函数，自动跑完：
  Layer 1: IC Test（全标的）
  Layer 2: Permutation Test（置换检验）
  Layer 3: Backtest（标准引擎回测）
  Layer 4: Regime 分析（Normal vs High Vol）

用法:
    python ob_pipeline.py --signal wall_long --threshold 1.5
    python ob_pipeline.py --signal depth_surge_bid_long --threshold 2.0
"""
import sys
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol, _REGISTRY, register
from run_ob_backtest import run_backtest_shared
import pandas as pd
import numpy as np
from scipy import stats

# ============================================================
#  注册自定义信号
# ============================================================

@register("wall_long")
def signal_wall_long(df, threshold=1.5, **_):
    return (df['bid_wall_20'] > df['ask_wall_20'] * threshold).astype(int)

@register("depth_vanish_ask_long")
def signal_depth_vanish_ask(df, threshold=0.5, **_):
    rolling_mean = df['ask_wall_20'].rolling(30, min_periods=5).mean()
    return (df['ask_wall_20'] / (rolling_mean + 1e-10) < threshold).astype(int)

@register("depth_surge_bid_long")
def signal_depth_surge_bid_long(df, threshold=2.0, **_):
    rolling_mean = df['bid_wall_20'].rolling(30, min_periods=5).mean()
    return (df['bid_wall_20'] / (rolling_mean + 1e-10) > threshold).astype(int)

@register("surge_vanish_long")
def signal_surge_vanish_long(df, **_):
    rm_bid = df['bid_wall_20'].rolling(30, min_periods=5).mean()
    rm_ask = df['ask_wall_20'].rolling(30, min_periods=5).mean()
    surge = (df['bid_wall_20'] / (rm_bid + 1e-10) > 2.0)
    vanish = (df['ask_wall_20'] / (rm_ask + 1e-10) < 0.5)
    return (surge | vanish).astype(int)

@register("imb_wall_long")
def signal_imb_wall_long(df, **_):
    return ((df['imbalance'] > 0.3) & (df['bid_wall_20'] > df['ask_wall_20'] * 1.2)).astype(int)


# ============================================================
#  Pipeline 函数
# ============================================================

def run_ob_pipeline(signal_name, threshold=0.5, n_perm=500):
    """盘口因子一键 Pipeline。"""

    df = load_orderbook()
    coins = split_by_symbol(df)
    factory = SignalFactory()
    signal_fn = factory.get(signal_name)

    print(f'\n{"="*70}')
    print(f'  盘口因子 Pipeline: {signal_name} (threshold={threshold})')
    print(f'  Data: {len(df)} rows, {len(coins)} symbols')
    print(f'{"="*70}')

    all_pass = True

    # === Layer 1: IC Test ===
    print(f'\n  [Layer 1] IC Test (30s forward)...')
    all_ic = []
    sym_details = []

    for sym, df_sym in coins.items():
        if len(df_sym) < 100:
            continue
        sig = signal_fn(df_sym, threshold=threshold)
        fwd = df_sym['last_price'].astype(float).pct_change(3).shift(-3)
        valid = pd.DataFrame({'fwd': fwd, 'sig': sig}).dropna()
        if len(valid) < 20:
            continue
        ic, pv = stats.spearmanr(valid['sig'], valid['fwd'])
        if np.isnan(ic):
            continue
        all_ic.append(ic)
        short_sym = sym.replace('/USDT:USDT', '')
        sym_details.append((short_sym, ic, pv, len(valid)))

    if not all_ic:
        print('    ❌ FAIL: No valid IC data')
        return False

    mean_ic = np.mean(all_ic)
    std_ic = np.std(all_ic)
    ir = mean_ic / (std_ic + 1e-10)
    sig_count = sum(1 for _, _, pv, _ in sym_details if pv < 0.05)

    print(f'    Mean IC: {mean_ic:>+.4f} | IR: {ir:.2f} | Sig symbols: {sig_count}/{len(sym_details)}')
    for sym, ic, pv, n in sym_details:
        s = '***' if pv < 0.01 else '**' if pv < 0.05 else '*' if pv < 0.1 else ''
        print(f'      {sym:12s} IC={ic:>+.4f}{s}  (n={n})')

    ic_pass = abs(mean_ic) > 0.01 and sig_count >= 3
    print(f'    → {"✅ PASS" if ic_pass else "❌ FAIL"}')
    if not ic_pass:
        all_pass = False

    # === Layer 2: Permutation Test ===
    print(f'\n  [Layer 2] Permutation Test ({n_perm} perms)...')
    perm_ics = []
    # Use BTC for permutation (largest sample)
    btc_sym = [s for s in coins.keys() if 'BTC' in s]
    if btc_sym:
        df_btc = coins[btc_sym[0]]
        sig = signal_fn(df_btc, threshold=threshold)
        fwd = df_btc['last_price'].astype(float).pct_change(3).shift(-3)
        valid = pd.DataFrame({'fwd': fwd, 'sig': sig}).dropna()
        real_ic, _ = stats.spearmanr(valid['sig'], valid['fwd'])

        np.random.seed(42)
        for _ in range(n_perm):
            shuffled = np.random.permutation(valid['sig'].values)
            ic, _ = stats.spearmanr(shuffled, valid['fwd'])
            perm_ics.append(ic)

        perm_ics = np.array(perm_ics)
        ci_lo = np.percentile(perm_ics, 2.5)
        ci_hi = np.percentile(perm_ics, 97.5)
        perm_p = np.mean(perm_ics >= real_ic) if real_ic > 0 else np.mean(perm_ics <= real_ic)
        significant = real_ic > ci_hi or real_ic < ci_lo

        print(f'    Real IC: {real_ic:>+.4f} | 95% CI: [{ci_lo:>+.4f}, {ci_hi:>+.4f}]')
        print(f'    Perm p: {perm_p:.4f} | Significant: {significant}')
        print(f'    → {"✅ PASS" if significant else "❌ FAIL"}')
        if not significant:
            all_pass = False
    else:
        print('    ⚠️ Skipped (no BTC data)')

    # === Layer 3: Backtest ===
    print(f'\n  [Layer 3] Backtest (TP0.5/SL1/4h/US hours)...')
    cfg = {
        'signal': signal_name,
        'threshold': threshold,
        'symbols': ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL', 'BTC', 'ETH'],
        'direction': 'long',
        'tp_pct': 0.005,
        'sl_pct': 0.01,
        'max_hold_hours': 4,
        'pos_pct': 0.2,
        'leverage': 1.0,
        'fee_taker': 0.0005,
        'fee_maker': 0.0002,
        'slippage_bps': 2.0,
        'us_hours_only': True,
    }

    trades, eq = run_backtest_shared(df, cfg)
    if trades:
        wins = [t for t in trades if t['pnl'] > 0]
        losses = [t for t in trades if t['pnl'] <= 0]
        wr = len(wins) / len(trades) * 100
        pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else 999
        pnl = sum(t['pnl'] for t in trades)

        eq_vals = eq['equity'].values
        peak = np.maximum.accumulate(eq_vals)
        mdd = ((eq_vals - peak) / peak).min() * 100

        print(f'    Trades: {len(trades)} | WR: {wr:.0f}% | PF: {pf:.2f} | PnL: {pnl:+.2f} | MDD: {mdd:.2f}%')

        bt_pass = pf > 1.0 and len(trades) >= 20
        print(f'    → {"✅ PASS" if bt_pass else "❌ FAIL"}')
        if not bt_pass:
            all_pass = False
    else:
        print('    ❌ FAIL: No trades')
        all_pass = False

    # === Layer 4: Regime ===
    print(f'\n  [Layer 4] Regime Analysis...')
    # Add regime info to trades
    # Simple: re-simulate with regime tracking
    coins_regime = {}
    for sym, df_sym in coins.items():
        df_sym = df_sym.copy()
        high = df_sym['last_price'].astype(float).rolling(450, min_periods=50).max()
        low = df_sym['last_price'].astype(float).rolling(450, min_periods=50).min()
        range_15m = (high - low) / df_sym['last_price'].astype(float)
        vol_median = range_15m.median()
        df_sym['vol_regime'] = 'normal'
        df_sym.loc[range_15m > vol_median * 2, 'vol_regime'] = 'high_vol'
        coins_regime[sym] = df_sym

    # Quick regime backtest
    for vol_filter in ['all', 'normal_only']:
        cfg2 = cfg.copy()
        if vol_filter == 'normal_only':
            # Pre-filter: set sig=0 for high_vol rows
            filtered_df = df.copy()
            for sym, df_sym in coins_regime.items():
                mask = df_sym['vol_regime'] == 'high_vol'
                high_vol_idx = df_sym[mask].index
                filtered_df.loc[filtered_df.index.isin(high_vol_idx), 'last_price'] = filtered_df.loc[filtered_df.index.isin(high_vol_idx), 'last_price']  # no-op, we need different approach
            # Just run backtest and filter trades by regime later
            pass

    # Simpler: just show normal vs high_vol from existing trades
    if trades:
        # Re-simulate with regime
        positions = {}
        regime_trades = []
        factory = SignalFactory()
        signal_fn = factory.get(signal_name)

        all_rows = []
        for sym, df_sym in coins_regime.items():
            df_sym = df_sym.copy()
            df_sym['sig'] = signal_fn(df_sym, threshold=threshold).values
            all_rows.append(df_sym)
        merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

        for _, row in merged.iterrows():
            sym = row['symbol']
            price = row['last_price']
            t = row['timestamp']

            if sym in positions:
                pos = positions[sym]
                ret = (price - pos['entry_price']) / pos['entry_price']
                hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
                exit_reason = None
                if ret >= 0.005: exit_reason = 'tp'
                elif ret <= -0.01: exit_reason = 'sl'
                elif hours >= 4: exit_reason = 'timeout'
                if exit_reason:
                    exit_price = price * (1 - 0.0002)
                    actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']
                    regime_trades.append({'pnl': actual_ret * 100, 'vol': pos['vol']})
                    del positions[sym]

            if sym not in positions and row['sig'] == 1:
                hour = t.hour + t.minute / 60.0
                if not (hour >= 22.0 or hour < 4.0): continue
                entry_price = price * (1 + 0.0002)
                positions[sym] = {'entry_price': entry_price, 'entry_time': t, 'vol': row['vol_regime']}

        for vol in ['normal', 'high_vol']:
            sub = [t for t in regime_trades if t['vol'] == vol]
            if not sub:
                continue
            w = [t for t in sub if t['pnl'] > 0]
            l = [t for t in sub if t['pnl'] <= 0]
            wr = len(w) / len(sub) * 100
            pf = abs(sum(t['pnl'] for t in w)) / abs(sum(t['pnl'] for t in l)) if l and sum(t['pnl'] for t in l) != 0 else 999
            print(f'    {vol:12s}: {len(sub):3d} trades | WR={wr:.0f}% | PF={pf:.2f}')

    # === Summary ===
    print(f'\n{"="*70}')
    if all_pass:
        print(f'  ✅ {signal_name} PASSED all layers → Candidate')
    else:
        print(f'  ❌ {signal_name} FAILED → Needs work or archive')
    print(f'{"="*70}')

    return all_pass


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='盘口因子一键 Pipeline')
    parser.add_argument('--signal', required=True, help='Signal name')
    parser.add_argument('--threshold', type=float, default=0.5, help='Threshold')
    parser.add_argument('--perms', type=int, default=500, help='Permutation count')
    args = parser.parse_args()

    run_ob_pipeline(args.signal, args.threshold, args.perms)
