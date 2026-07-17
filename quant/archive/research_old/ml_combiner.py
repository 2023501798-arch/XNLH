"""
ML 因子组合器

用机器学习组合多个因子，生成统一信号。
不是预测价格，而是预测"哪个方向更可能"。

方法:
1. 计算所有 base features
2. 用 XGBoost 预测 forward return 方向
3. 模型输出概率作为信号强度
4. Backtest 组合信号

用法:
    cd D:/XNLH/quant
    python research/ml_combiner.py --market btc --timeframe 4h
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import accuracy_score, roc_auc_score
from xgboost import XGBClassifier
import talib
import warnings
warnings.filterwarnings('ignore')


def compute_features(df):
    """计算所有 base features"""
    close = df['close']
    high = df['high'] if 'high' in df.columns else close
    low = df['low'] if 'low' in df.columns else close
    volume = df['vol'] if 'vol' in df.columns else df.get('volume', pd.Series(0, index=df.index))
    log_ret = np.log(close / close.shift(1))

    f = pd.DataFrame(index=df.index)

    # Returns
    for p in [1, 3, 6, 12, 24, 48, 96]:
        f[f'ret_{p}'] = close.pct_change(p)

    # Volatility
    for p in [6, 12, 24, 48]:
        f[f'vol_{p}'] = log_ret.rolling(p).std() * np.sqrt(p)

    # RSI
    for p in [6, 14, 24]:
        f[f'rsi_{p}'] = pd.Series(talib.RSI(close.values, timeperiod=p), index=close.index)

    # MACD
    _, _, hist = talib.MACD(close.values)
    f['macd_hist'] = pd.Series(hist, index=close.index)

    # ADX
    f['adx_14'] = pd.Series(talib.ADX(high.values, low.values, close.values, timeperiod=14), index=close.index)

    # CCI
    f['cci_14'] = pd.Series(talib.CCI(high.values, low.values, close.values, timeperiod=14), index=close.index)

    # Bollinger position
    bb_upper, bb_mid, bb_lower = talib.BBANDS(close.values, timeperiod=20)
    f['bb_pos'] = (close.values - bb_mid) / (bb_upper - bb_lower + 1e-10)

    # ATR percentile
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    f['atr_pct'] = tr.rolling(14).mean().rolling(100).rank(pct=True)

    # Volume z-score
    if volume.sum() > 0:
        f['vol_z'] = (volume - volume.rolling(50).mean()) / (volume.rolling(50).std() + 1e-10)

    # Trend strength
    f['trend_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)

    # Momentum acceleration
    f['mom_accel'] = close.pct_change(3) - close.pct_change(3).shift(3)

    return f


def train_and_predict(features, target, n_splits=5):
    """
    时序交叉验证训练 XGBoost

    Args:
        features: DataFrame of features
        target: Series of binary target (1 = up, 0 = down)
        n_splits: number of time series splits

    Returns:
        predictions: Series of predicted probabilities
        importances: DataFrame of feature importances
    """
    # 清理
    valid = pd.concat([features, target], axis=1).dropna()
    X = valid.iloc[:, :-1]
    y = valid.iloc[:, -1]

    if len(X) < 200:
        return None, None

    # 时序分割
    tscv = TimeSeriesSplit(n_splits=n_splits)

    predictions = pd.Series(np.nan, index=X.index)
    importances = []

    for train_idx, test_idx in tscv.split(X):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

        # 训练
        model = XGBClassifier(
            n_estimators=100,
            max_depth=4,
            learning_rate=0.1,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbosity=0,
        )
        model.fit(X_train, y_train)

        # 预测概率
        probs = model.predict_proba(X_test)[:, 1]
        predictions.iloc[test_idx] = probs

        # 特征重要性
        importances.append(model.feature_importances_)

    # 平均特征重要性
    avg_importance = np.mean(importances, axis=0)
    imp_df = pd.DataFrame({
        'feature': X.columns,
        'importance': avg_importance,
    }).sort_values('importance', ascending=False)

    return predictions, imp_df


def main():
    import argparse
    parser = argparse.ArgumentParser(description='ML Factor Combiner')
    parser.add_argument('--market', type=str, default='btc')
    parser.add_argument('--timeframe', type=str, default='4h')
    parser.add_argument('--fwd', type=int, default=6, help='Forward period in bars')
    parser.add_argument('--threshold', type=float, default=0.55, help='Signal threshold')
    args = parser.parse_args()

    # 加载数据
    con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
    if args.market == 'btc':
        df = con.execute("SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
    elif args.market == 'spcx':
        df = con.execute('SELECT timestamp, open, high, low, close, vol FROM spcx_15m ORDER BY timestamp').fetchdf()
    else:
        print(f'Unknown market: {args.market}')
        return
    con.close()

    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.set_index('timestamp')
    df = df[df.index >= '2020-01-01']
    print(f'Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    # 计算特征
    features = compute_features(df)
    print(f'Features: {len(features.columns)}')

    # 目标: forward return > 0
    close = df['close']
    fwd_ret = close.pct_change(args.fwd).shift(-args.fwd)
    target = (fwd_ret > 0).astype(int)
    target.name = 'target'

    # 训练 + 预测
    print('Training XGBoost...')
    predictions, importances = train_and_predict(features, target)

    if predictions is None:
        print('Insufficient data')
        return

    # 评估
    valid = pd.concat([predictions, target], axis=1).dropna()
    valid.columns = ['pred', 'target']
    y_pred = (valid['pred'] > args.threshold).astype(int)
    y_true = valid['target']

    acc = accuracy_score(y_true, y_pred)
    try:
        auc = roc_auc_score(y_true, valid['pred'])
    except:
        auc = 0

    print()
    print('=' * 65)
    print(f'  ML Factor Combiner: {args.market} {args.timeframe}')
    print('=' * 65)
    print(f'  Accuracy: {acc:.3f}')
    print(f'  AUC: {auc:.3f}')
    print(f'  Predictions: {len(valid)}')

    # 特征重要性
    print()
    print('  Top 10 Features:')
    for _, row in importances.head(10).iterrows():
        bar = '#' * int(row['importance'] * 100)
        print(f'    {row["feature"]:<20} {row["importance"]:.4f}  {bar}')

    # 用预测概率作为信号回测
    print()
    print('  Backtest: pred > threshold -> long')
    from backtest.engine import SLTPEngine

    # 生成信号
    signal = pd.Series(0, index=df.index, dtype=int)
    for i in range(len(predictions)):
        if not np.isnan(predictions.iloc[i]):
            if predictions.iloc[i] > args.threshold:
                signal.iloc[i] = 1
            elif predictions.iloc[i] < (1 - args.threshold):
                signal.iloc[i] = -1

    engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=args.fwd, leverage=1.0)
    stats, trades, equity = engine.run(df, signal)

    print(f'  Total Return: {stats["TotalRet%"]:+.1f}%')
    print(f'  Annual Return: {stats["AnnRet%"]:+.1f}%')
    print(f'  MDD: {stats["MDD%"]:.1f}%')
    print(f'  Sharpe: {stats["Sharpe"]:.3f}')
    print(f'  PF: {stats["PF"]:.2f}')
    print(f'  Trades: {stats["Trades"]}')
    print(f'  WR: {stats["WR%"]:.0f}%')

    print()
    print('=' * 65)


if __name__ == '__main__':
    main()
