"""
XGBoost Long-Only 策略（论文复现）

基于论文：Machine Learning-Based Bitcoin Trading Under Transaction Costs
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load

try:
    import xgboost as xgb
    HAS_XGB = True
except ImportError:
    HAS_XGB = False
    print("XGBoost 未安装，使用随机森林替代")
    from sklearn.ensemble import RandomForestClassifier


def create_features(df, lookback=20):
    """创建技术指标特征"""
    features = pd.DataFrame(index=df.index)

    # 价格变化
    features['return_1'] = df['close'].pct_change(1)
    features['return_2'] = df['close'].pct_change(2)
    features['return_5'] = df['close'].pct_change(5)
    features['return_10'] = df['close'].pct_change(10)

    # 均线
    features['ma_5'] = df['close'].rolling(5).mean()
    features['ma_10'] = df['close'].rolling(10).mean()
    features['ma_20'] = df['close'].rolling(20).mean()
    features['ma_ratio'] = df['close'] / features['ma_20']

    # 波动率
    features['volatility'] = df['close'].rolling(20).std()
    features['volatility_ratio'] = features['volatility'] / df['close']

    # 成交量
    features['vol_ma'] = df['vol'].rolling(20).mean()
    features['vol_ratio'] = df['vol'] / features['vol_ma']

    # RSI
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss
    features['rsi'] = 100 - (100 / (1 + rs))

    # MACD
    ema12 = df['close'].ewm(span=12).mean()
    ema26 = df['close'].ewm(span=26).mean()
    features['macd'] = ema12 - ema26
    features['macd_signal'] = features['macd'].ewm(span=9).mean()

    # 布林带
    features['bb_mid'] = df['close'].rolling(20).mean()
    features['bb_std'] = df['close'].rolling(20).std()
    features['bb_upper'] = features['bb_mid'] + 2 * features['bb_std']
    features['bb_lower'] = features['bb_mid'] - 2 * features['bb_std']
    features['bb_position'] = (df['close'] - features['bb_lower']) / (features['bb_upper'] - features['bb_lower'])

    # ATR
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    features['atr'] = true_range.rolling(14).mean()

    return features


def create_target(df, periods=1):
    """创建目标变量：未来收益"""
    future_return = df['close'].pct_change(periods).shift(-periods)
    # 二分类：1=上涨，0=下跌
    target = (future_return > 0).astype(int)
    return target


def train_and_predict(features, target, train_size=0.7):
    """训练模型并预测"""
    # 移除 NaN
    valid_idx = features.dropna().index
    features = features.loc[valid_idx]
    target = target.loc[valid_idx]

    # 划分训练/测试
    split_idx = int(len(features) * train_size)
    X_train = features.iloc[:split_idx]
    y_train = target.iloc[:split_idx]
    X_test = features.iloc[split_idx:]
    y_test = target.iloc[split_idx:]

    # 训练模型
    if HAS_XGB:
        model = xgb.XGBClassifier(
            n_estimators=100,
            max_depth=5,
            learning_rate=0.1,
            random_state=42,
            use_label_encoder=False,
            eval_metric='logloss'
        )
    else:
        model = RandomForestClassifier(n_estimators=100, max_depth=5, random_state=42)

    model.fit(X_train, y_train)

    # 预测
    predictions = model.predict(X_test)
    probabilities = model.predict_proba(X_test)[:, 1]

    return predictions, probabilities, X_test.index


def backtest(df, signals, sl_pct=0.02, tp_pct=0.04, pos_size=0.5, leverage=4.0):
    """回测"""
    equity = 10000
    position = 0
    entry_price = 0
    trades = []

    for i in range(1, len(df)):
        price = df['close'].iloc[i]

        # 有持仓
        if position != 0:
            if position == 1:
                pnl_pct = (price - entry_price) / entry_price
            else:
                pnl_pct = (entry_price - price) / entry_price

            # 止损/止盈
            if pnl_pct <= -sl_pct or pnl_pct >= tp_pct:
                trade_pnl = pnl_pct * pos_size * leverage
                equity *= (1 + trade_pnl)
                trades.append({
                    'exit_idx': i,
                    'exit_price': price,
                    'pnl': pnl_pct,
                    'reason': 'SL' if pnl_pct < 0 else 'TP'
                })
                position = 0

        # 无持仓，检查信号
        if position == 0 and i < len(signals) and signals[i] != 0:
            position = signals[i]
            entry_price = price
            trades.append({
                'entry_idx': i,
                'entry_price': price,
                'direction': 'Long' if position == 1 else 'Short'
            })

    return equity, trades


def main():
    # 加载数据
    df = load('BTC-USDT-SWAP', '1H')  # 用 1H 数据
    print(f'数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    # 创建特征和目标
    features = create_features(df)
    target = create_target(df, periods=1)

    # 训练和预测
    predictions, probabilities, test_idx = train_and_predict(features, target)

    # 创建信号序列
    signal_series = pd.Series(0, index=df.index)
    for i, idx in enumerate(test_idx):
        if i < len(predictions):
            # 成本过滤：只有预测概率 > 0.6 才交易
            if probabilities[i] > 0.6:
                signal_series.iloc[df.index.get_loc(idx)] = 1  # 只做多

    # 回测
    test_df = df.loc[test_idx]
    test_signals = signal_series.loc[test_idx]

    equity, trades = backtest(test_df, test_signals)

    # 统计
    wins = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losses = sum(1 for t in trades if t.get('pnl', 0) < 0)
    total_trades = wins + losses

    print()
    print('=' * 50)
    print('  XGBoost Long-Only Backtest')
    print('=' * 50)
    print()
    print(f'测试集: {test_idx[0]} ~ {test_idx[-1]}')
    print(f'收益: {(equity/10000 - 1)*100:.2f}%')
    print(f'交易次数: {total_trades}')
    if total_trades > 0:
        print(f'胜率: {wins/total_trades*100:.1f}%')
    print()

    # 最近交易
    if trades:
        print('最近 5 笔:')
        for t in trades[-5:]:
            if 'entry_price' in t:
                print(f'  入场: ${t["entry_price"]:.2f} ({t["direction"]})')
            elif 'exit_price' in t:
                print(f'  出场: ${t["exit_price"]:.2f} | PnL: {t["pnl"]*100:.2f}% | {t["reason"]}')


if __name__ == '__main__':
    main()
