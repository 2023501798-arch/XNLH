"""
批量 Protocol 测试

对所有候选因子运行 Protocol Layer 1-3。
自动输出 PASS/FAIL。

用法:
    cd D:/XNLH/quant
    python research/batch_protocol.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
import talib
from research.tests.stat_validation import StatValidation
import warnings
warnings.filterwarnings('ignore')

COST = 0.0014

# ============================================================
# 数据加载
# ============================================================
def load_data():
    con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
    data = {}

    # BTC
    for bar in ['1H', '4H']:
        df = con.execute(f"SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='{bar}' ORDER BY ts").fetchdf()
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df = df.set_index('timestamp')
        data[f'BTC_{bar}'] = df

    # SPCX
    for tf in ['spcx_5m', 'spcx_15m']:
        df = con.execute(f'SELECT timestamp, open, high, low, close, vol FROM {tf} ORDER BY timestamp').fetchdf()
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df = df.set_index('timestamp')
        data[tf.upper()] = df

    con.close()
    return data


# ============================================================
# 特征计算 (与 auto_miner 一致)
# ============================================================
def compute_all_features(df, prefix=''):
    close = df['close']
    high = df['high']
    low = df['low']
    vol = df['vol']
    ret = close.pct_change()
    log_ret = np.log(close / close.shift(1))

    f = {}
    for p in [1, 2, 3, 6, 12, 24, 48, 96]:
        f[f'{prefix}ret_{p}'] = close.pct_change(p)
    for p in [6, 12, 24, 48]:
        f[f'{prefix}vol_{p}'] = log_ret.rolling(p).std() * np.sqrt(p)
    vol_z = (vol - vol.rolling(50).mean()) / (vol.rolling(50).std() + 1e-10)
    f[f'{prefix}vol_z'] = vol_z
    for p in [6, 14, 24]:
        f[f'{prefix}rsi_{p}'] = pd.Series(talib.RSI(close.values, timeperiod=p), index=close.index)
    _, _, hist = talib.MACD(close.values)
    f[f'{prefix}macd'] = pd.Series(hist, index=close.index)
    f[f'{prefix}adx'] = pd.Series(talib.ADX(high.values, low.values, close.values, timeperiod=14), index=close.index)
    f[f'{prefix}cci'] = pd.Series(talib.CCI(high.values, low.values, close.values, timeperiod=14), index=close.index)
    if vol.sum() > 0:
        f[f'{prefix}mfi'] = pd.Series(talib.MFI(high.values, low.values, close.values, vol.values, timeperiod=14), index=close.index)
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    f[f'{prefix}atr_pct'] = tr.rolling(14).mean().rolling(100).rank(pct=True)
    bb_u, bb_m, bb_l = talib.BBANDS(close.values, timeperiod=20)
    f[f'{prefix}bb_pos'] = (close.values - bb_m) / (bb_u - bb_l + 1e-10)
    f[f'{prefix}trend_10_50'] = (close.rolling(10).mean() - close.rolling(50).mean()) / (close.rolling(50).mean() + 1e-10)
    f[f'{prefix}trend_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)
    high_20 = high.rolling(20).max()
    low_20 = low.rolling(20).min()
    f[f'{prefix}price_pos'] = (close - low_20) / (high_20 - low_20 + 1e-10)
    ret_1d = close.pct_change(6)
    for n in [3, 4, 5]:
        f[f'{prefix}consec_up_{n}'] = ((ret_1d > 0).rolling(n).sum() == n).astype(float)
        f[f'{prefix}consec_down_{n}'] = ((ret_1d < 0).rolling(n).sum() == n).astype(float)
    ret_6 = close.pct_change(6)
    ret_12 = close.pct_change(12)
    f[f'{prefix}sharp_drop'] = ((ret_6 < -0.03) & (ret_12 > -0.05)).astype(float)
    f[f'{prefix}breakout_vol'] = ((close > high_20.shift(1)) & (vol_z > 1)).astype(float)
    f[f'{prefix}wick_upper'] = (high - close) / (high - low + 1e-10)
    f[f'{prefix}wick_lower'] = (close - low) / (high - low + 1e-10)
    f[f'{prefix}body_ratio'] = (close - df['open']).abs() / (high - low + 1e-10)
    if vol.sum() > 0:
        obv = pd.Series(talib.OBV(close.values, vol.values), index=close.index)
        f[f'{prefix}obv_chg_6'] = obv.pct_change(6)
        f[f'{prefix}obv_chg_12'] = obv.pct_change(12)
    f[f'{prefix}accel'] = ret.diff()
    f[f'{prefix}vol_chg'] = vol.pct_change(6)

    return f


# ============================================================
# Protocol 测试
# ============================================================
def test_factor(feat, fwd_ret, all_rets, years):
    """单因子 Protocol Layer 1-3"""
    sv = StatValidation()

    # Layer 1: IC
    valid = pd.concat([feat, fwd_ret], axis=1).dropna()
    if len(valid) < 50:
        return None
    x, y = valid.iloc[:, 0], valid.iloc[:, 1]
    if x.std() < 1e-10:
        return None
    ic, ic_p = stats.spearmanr(x, y)
    if np.isnan(ic):
        return None

    # Layer 1: Yearly stability
    valid_yr = valid.copy()
    valid_yr['year'] = years.loc[valid.index].values if hasattr(years, 'loc') else [0] * len(valid)
    yr_data = {}
    for yr in valid_yr.iloc[:, -1].unique():
        yr_subset = valid_yr[valid_yr.iloc[:, -1] == yr]
        if len(yr_subset) >= 20:
            yr_ic, _ = stats.spearmanr(yr_subset.iloc[:, 0], yr_subset.iloc[:, 1])
            yr_data[int(yr)] = yr_ic
    yr_pos = sum(1 for v in yr_data.values() if np.sign(v) == np.sign(ic))
    yr_stability = yr_pos / len(yr_data) if yr_data else 0

    # Layer 2-3: Statistical + Probabilistic
    cond_rets = valid.iloc[:, 1].dropna().values * 100 - COST * 100
    report = sv.full_report(cond_rets, all_rets)

    return {
        'ic': ic,
        'ic_p': ic_p,
        'yr_stability': yr_stability,
        'yr_total': len(yr_data),
        'confidence': report.confidence_level,
        'lr_p': report.lr_p,
        'w_p': report.wilcoxon_p,
        'mc_p': report.mc_p_value,
        'e_return': report.e_return,
        'p_up': report.p_up_cond,
    }


# ============================================================
# 主流程
# ============================================================
def main():
    print('Loading data...')
    data = load_data()

    print('Loading candidates...')
    candidates = pd.read_csv('D:/XNLH/quant/research/candidates_full.csv')
    btc_spcx = candidates[candidates['market'].str.contains('BTC|SPCX', case=False)]
    btc_spcx = btc_spcx.sort_values('ic', key=abs, ascending=False)
    print(f'Candidates: {len(btc_spcx)}')

    sv = StatValidation()
    results = []

    for _, row in btc_spcx.iterrows():
        fname = row['feature']
        market = row['market']
        fwd = int(row['fwd'])

        if market not in data:
            continue

        df = data[market]
        close = df['close']
        features = compute_all_features(df, f'{market}_')

        if fname not in features:
            continue

        feat = features[fname]
        if not isinstance(feat, pd.Series):
            feat = pd.Series(feat, index=df.index)

        fwd_ret = close.pct_change(fwd).shift(-fwd)
        all_rets = fwd_ret.dropna().values * 100 - COST * 100
        years = df.index

        result = test_factor(feat, fwd_ret, all_rets, years)
        if result:
            result['feature'] = fname
            result['market'] = market
            result['fwd'] = fwd
            results.append(result)

    # 输出
    print()
    print('=' * 80)
    print(f'  Batch Protocol Results: {len(results)} factors tested')
    print('=' * 80)

    # 分类
    passed = [r for r in results if r['confidence'] == 'HIGH']
    medium = [r for r in results if r['confidence'] == 'MEDIUM']
    failed = [r for r in results if r['confidence'] == 'LOW']

    print(f'\n  HIGH confidence: {len(passed)}')
    print(f'  MEDIUM confidence: {len(medium)}')
    print(f'  LOW confidence: {len(failed)}')

    # 显示通过的
    print()
    print(f'  {"#":<4} {"Feature":<35} {"Market":<12} {"Fwd":>5} {"IC":>8} {"E(ret)":>8} {"P(up)":>6} {"Conf":>8}')
    print(f'  {"-"*85}')

    for i, r in enumerate(passed[:30]):
        print(f'  {i+1:<4} {r["feature"]:<35} {r["market"]:<12} {r["fwd"]:>5} {r["ic"]:>+8.4f} {r["e_return"]:>+7.3f}% {r["p_up"]:>5.1%} {r["confidence"]:>8}')

    if medium:
        print(f'\n  MEDIUM confidence:')
        for i, r in enumerate(medium[:10]):
            print(f'    {r["feature"]:<35} {r["market"]:<12} IC={r["ic"]:+.4f} E={r["e_return"]:+.3f}%')

    # 保存
    pd.DataFrame(results).to_csv('D:/XNLH/quant/research/protocol_results.csv', index=False)
    print(f'\n  Saved to research/protocol_results.csv')
    print('=' * 80)


if __name__ == '__main__':
    main()
