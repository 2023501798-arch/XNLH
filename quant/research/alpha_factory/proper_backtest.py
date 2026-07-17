"""
Proper Backtest — 修复信号构造，回测所有因子
=============================================
信号规则：
- 入场：因子值 > 阈值 → signal = 1/-1
- 持仓：保持 signal = 1/-1 直到出场条件
- 出场：因子值回到中性区间，或止损/止盈
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from backtest.engine import SLTPEngine

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
    pos_size=0.30, fee=0.0002, slippage=0.0005,
    max_hold=48, bars_per_year=2190, leverage=1.0,
)


def build_continuous_signal(factor_vals, entry_pct=80, exit_pct=50):
    """
    构建持续性信号。
    - 因子值 > entry_pct 分位数 → 做多
    - 因子值 < (100-entry_pct) 分位数 → 做空
    - 因子值回到 exit_pct-100+exit_pct 区间 → 平仓
    - 保持信号直到出场条件
    """
    n = len(factor_vals)
    signal = np.zeros(n)
    pos = 0
    lookback = 48  # 用最近48根bar计算分位数

    for i in range(lookback, n):
        window = factor_vals[max(0, i-lookback):i]
        valid = window[np.isfinite(window)]
        if len(valid) < 20:
            continue

        val = factor_vals[i]
        if not np.isfinite(val):
            continue

        p_high = np.percentile(valid, entry_pct)
        p_low = np.percentile(valid, 100 - entry_pct)
        p_mid_high = np.percentile(valid, exit_pct)
        p_mid_low = np.percentile(valid, 100 - exit_pct)

        if pos == 0:
            # 入场
            if val > p_high:
                pos = 1
            elif val < p_low:
                pos = -1
        elif pos == 1:
            # 出场：回到中性区间
            if val < p_mid_high:
                pos = 0
        elif pos == -1:
            # 出场：回到中性区间
            if val > p_mid_low:
                pos = 0

        signal[i] = pos

    return signal


def build_trend_signal(factor_vals, threshold=0.05):
    """
    趋势信号：因子值 > 阈值做多，< -阈值做空，中间空仓。
    保持持仓直到反转。
    """
    n = len(factor_vals)
    signal = np.zeros(n)
    pos = 0

    for i in range(48, n):
        val = factor_vals[i]
        if not np.isfinite(val):
            continue

        if pos == 0:
            if val > threshold:
                pos = 1
            elif val < -threshold:
                pos = -1
        elif pos == 1:
            if val < 0:
                pos = 0
        elif pos == -1:
            if val > 0:
                pos = 0

        signal[i] = pos

    return signal


def build_reversal_signal(factor_vals, threshold=0.05):
    """
    反转信号：因子值 > 阈值做空（反转），< -阈值做多。
    """
    n = len(factor_vals)
    signal = np.zeros(n)
    pos = 0

    for i in range(48, n):
        val = factor_vals[i]
        if not np.isfinite(val):
            continue

        if pos == 0:
            if val > threshold:
                pos = -1  # 反转：做空
            elif val < -threshold:
                pos = 1   # 反转：做多
        elif pos == 1:
            if val > 0:
                pos = 0
        elif pos == -1:
            if val < 0:
                pos = 0

        signal[i] = pos

    return signal


def run_backtest(bt_df, signal, params=None):
    """运行回测并返回统计。"""
    if params is None:
        params = ENGINE_PARAMS
    engine = SLTPEngine(**params)
    sig_series = pd.Series(signal, index=bt_df.index)
    try:
        stats, trades, equity = engine.run(bt_df, sig_series)
        return stats, trades, equity
    except Exception as e:
        return None, None, None


def main():
    print("=" * 80)
    print("PROPER BACKTEST — 修复信号构造")
    print("=" * 80)

    # Load data for all symbols
    con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)

    symbols = ['BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
               'HYPE-USDT-SWAP', 'ZEC-USDT-SWAP', 'MU-USDT-SWAP',
               'SKHYNIX-USDT-SWAP', 'SNDK-USDT-SWAP', 'SOXL-USDT-SWAP',
               'SPCX-USDT-SWAP', 'XAU-USDT-SWAP']

    # Factor definitions
    factor_defs = {
        # 动量类
        'ret_24': {'signal': 'reversal', 'threshold': 0.05},
        'ret_12': {'signal': 'reversal', 'threshold': 0.03},
        'ret_6': {'signal': 'reversal', 'threshold': 0.02},
        'ret_48': {'signal': 'reversal', 'threshold': 0.08},
        # 回撤类
        'dd_24': {'signal': 'reversal', 'threshold': 0.05},
        'dd_48': {'signal': 'reversal', 'threshold': 0.08},
        # EMA偏离
        'ema10_dist': {'signal': 'reversal', 'threshold': 0.03},
        'ema20_dist': {'signal': 'reversal', 'threshold': 0.05},
        'ema50_dist': {'signal': 'reversal', 'threshold': 0.08},
        # 波动率
        'vol_24': {'signal': 'trend', 'threshold': 0.015},
        'vol_48': {'signal': 'trend', 'threshold': 0.02},
        # 成交量
        'vratio_24': {'signal': 'trend', 'threshold': 1.5},
        'vratio_48': {'signal': 'trend', 'threshold': 1.5},
        # RSI
        'rsi': {'signal': 'continuous', 'entry_pct': 80, 'exit_pct': 50},
        # 阳线比
        'green_24': {'signal': 'continuous', 'entry_pct': 80, 'exit_pct': 50},
        'green_48': {'signal': 'continuous', 'entry_pct': 80, 'exit_pct': 50},
        # 涨幅
        'gain_24': {'signal': 'reversal', 'threshold': 0.15},
        'gain_48': {'signal': 'reversal', 'threshold': 0.20},
    }

    all_results = []

    for sym in symbols:
        print(f"\n=== {sym} ===")

        # Load OHLCV
        try:
            df = con.execute(f"""
                SELECT ts, open, high, low, close, vol FROM klines
                WHERE bar='1H' AND inst_id='{sym}' ORDER BY ts
            """).fetchdf()
        except:
            continue

        if len(df) < 1000:
            print(f"  SKIP: only {len(df)} rows")
            continue

        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)

        close = df['close']
        ret = close.pct_change()
        vol = df['vol']

        # Compute features
        feats = {}
        for w in [6, 12, 24, 48]:
            feats[f'ret_{w}'] = close.pct_change(w)
            feats[f'dd_{w}'] = close / close.rolling(w).max() - 1
            feats[f'gain_{w}'] = close / close.rolling(w).min() - 1
        for w in [24, 48]:
            feats[f'vol_{w}'] = ret.rolling(w).std()
            feats[f'vratio_{w}'] = vol / (vol.rolling(w).mean() + 1e-10)
            feats[f'green_{w}'] = (ret > 0).rolling(w).mean()
        for span in [10, 20, 50]:
            ema = close.ewm(span=span).mean()
            feats[f'ema{span}_dist'] = close / ema - 1
        feats['rsi'] = 100 - 100 / (1 + ret.clip(lower=0).rolling(14).mean() / (ret.clip(upper=0).abs().rolling(14).mean() + 1e-10))

        bt_df = df[['open', 'high', 'low', 'close']].copy()

        for factor_name, factor_def in factor_defs.items():
            if factor_name not in feats:
                continue

            factor_vals = feats[factor_name].values

            # Build signal
            sig_type = factor_def['signal']
            if sig_type == 'continuous':
                signal = build_continuous_signal(factor_vals,
                    entry_pct=factor_def.get('entry_pct', 80),
                    exit_pct=factor_def.get('exit_pct', 50))
            elif sig_type == 'trend':
                signal = build_trend_signal(factor_vals,
                    threshold=factor_def.get('threshold', 0.05))
            elif sig_type == 'reversal':
                signal = build_reversal_signal(factor_vals,
                    threshold=factor_def.get('threshold', 0.05))
            else:
                continue

            # Run backtest
            stats, trades, equity = run_backtest(bt_df, signal)
            if stats is None:
                continue

            in_market = (signal != 0).sum() / len(signal) * 100

            all_results.append({
                'symbol': sym[:10],
                'factor': factor_name,
                'signal_type': sig_type,
                'pf': stats['PF'],
                'sharpe': stats['Sharpe'],
                'mdd': stats['MDD%'],
                'ann_ret': stats['AnnRet%'],
                'total_ret': stats['TotalRet%'],
                'trades': stats['Trades'],
                'wr': stats['WR%'],
                'in_market': in_market,
            })

    con.close()

    # Summary
    print("\n" + "=" * 80)
    print("RESULTS SUMMARY")
    print("=" * 80)

    # Sort by Sharpe
    all_results.sort(key=lambda x: x['sharpe'], reverse=True)

    print(f"\n{'Symbol':<12} {'Factor':<15} {'Type':<10} {'PF':>6} {'Sharpe':>8} {'MDD':>8} {'AnnRet':>8} {'Trades':>8} {'WR':>6} {'InMkt':>6}")
    print("-" * 100)

    for r in all_results[:30]:
        print(f"{r['symbol']:<12} {r['factor']:<15} {r['signal_type']:<10} {r['pf']:>6.2f} {r['sharpe']:>8.2f} {r['mdd']:>7.1f}% {r['ann_ret']:>7.1f}% {r['trades']:>8} {r['wr']:>5.0f}% {r['in_market']:>5.1f}%")

    # Best per symbol
    print("\n=== Best Factor per Symbol ===")
    seen = set()
    for r in all_results:
        if r['symbol'] not in seen and r['sharpe'] > 0:
            seen.add(r['symbol'])
            print(f"  {r['symbol']:<12} {r['factor']:<15} Sharpe={r['sharpe']:.2f} PF={r['pf']:.2f} AnnRet={r['ann_ret']:.1f}%")

    # Save
    pd.DataFrame(all_results).to_csv('D:/XNLH/quant/reports/proper_backtest.csv', index=False)
    print(f"\nSaved to D:/XNLH/quant/reports/proper_backtest.csv")


if __name__ == '__main__':
    main()
