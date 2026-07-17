"""
Transformer 价格方向预测

用最近 N 根 K 线的 OHLCV + 指标，预测下一根的方向。
不是预测价格，是预测涨跌概率。

用法:
    cd D:/XNLH/quant
    python research/ml_transformer.py --market btc --timeframe 4h
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from sklearn.preprocessing import StandardScaler
import talib
import warnings
warnings.filterwarnings('ignore')


# ============================================================
# 数据准备
# ============================================================

def compute_features(df):
    """计算特征"""
    close = df['close']
    high = df['high']
    low = df['low']
    volume = df['vol']
    log_ret = np.log(close / close.shift(1))

    f = pd.DataFrame(index=df.index)
    f['ret_1'] = close.pct_change(1)
    f['ret_3'] = close.pct_change(3)
    f['ret_6'] = close.pct_change(6)
    f['ret_12'] = close.pct_change(12)
    f['vol_6'] = log_ret.rolling(6).std() * np.sqrt(6)
    f['vol_24'] = log_ret.rolling(24).std() * np.sqrt(24)
    f['rsi_14'] = pd.Series(talib.RSI(close.values, timeperiod=14), index=close.index)
    f['rsi_6'] = pd.Series(talib.RSI(close.values, timeperiod=6), index=close.index)
    _, _, hist = talib.MACD(close.values)
    f['macd_hist'] = pd.Series(hist, index=close.index)
    f['adx_14'] = pd.Series(talib.ADX(high.values, low.values, close.values, timeperiod=14), index=close.index)
    f['cci_14'] = pd.Series(talib.CCI(high.values, low.values, close.values, timeperiod=14), index=close.index)
    f['atr_pct'] = (pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)).rolling(14).mean().rolling(100).rank(pct=True)
    f['vol_z'] = (volume - volume.rolling(50).mean()) / (volume.rolling(50).std() + 1e-10)
    f['trend_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)
    f['bb_pos'] = (close.values - talib.BBANDS(close.values, timeperiod=20)[1]) / (talib.BBANDS(close.values, timeperiod=20)[0] - talib.BBANDS(close.values, timeperiod=20)[2] + 1e-10)

    return f.dropna()


class TimeSeriesDataset(Dataset):
    """时序数据集"""
    def __init__(self, features, targets, lookback=20):
        self.features = features
        self.targets = targets
        self.lookback = lookback

    def __len__(self):
        return len(self.features) - self.lookback

    def __getitem__(self, idx):
        x = self.features[idx:idx + self.lookback]
        y = self.targets[idx + self.lookback]
        return torch.FloatTensor(x), torch.FloatTensor([y])


# ============================================================
# Transformer 模型
# ============================================================

class PriceTransformer(nn.Module):
    """简单 Transformer 用于价格方向预测"""
    def __init__(self, n_features, d_model=64, nhead=4, num_layers=2, lookback=20):
        super().__init__()
        self.lookback = lookback
        self.input_proj = nn.Linear(n_features, d_model)
        self.pos_encoding = nn.Parameter(torch.randn(1, lookback, d_model) * 0.01)

        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=d_model * 4,
            dropout=0.1,
            batch_first=True,
        )
        self.transformer = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.fc = nn.Sequential(
            nn.Linear(d_model, 32),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(32, 1),
            nn.Sigmoid(),
        )

    def forward(self, x):
        # x: (batch, lookback, n_features)
        x = self.input_proj(x) + self.pos_encoding
        x = self.transformer(x)
        x = x[:, -1, :]  # 取最后一个时间步
        return self.fc(x)


# ============================================================
# 训练 + 评估
# ============================================================

def train_model(model, train_loader, val_loader, epochs=20, lr=0.001):
    """训练模型"""
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    criterion = nn.BCELoss()

    train_losses = []
    val_accs = []

    for epoch in range(epochs):
        model.train()
        total_loss = 0
        for X_batch, y_batch in train_loader:
            optimizer.zero_grad()
            pred = model(X_batch)
            loss = criterion(pred, y_batch)
            loss.backward()
            optimizer.step()
            total_loss += loss.item()
        train_losses.append(total_loss / len(train_loader))

        # 验证
        model.eval()
        correct = 0
        total = 0
        with torch.no_grad():
            for X_batch, y_batch in val_loader:
                pred = model(X_batch)
                predicted = (pred > 0.5).float()
                correct += (predicted == y_batch).sum().item()
                total += len(y_batch)
        val_acc = correct / total if total > 0 else 0
        val_accs.append(val_acc)

    return train_losses, val_accs


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Transformer Price Predictor')
    parser.add_argument('--market', type=str, default='btc')
    parser.add_argument('--timeframe', type=str, default='4h')
    parser.add_argument('--fwd', type=int, default=6)
    parser.add_argument('--lookback', type=int, default=20)
    parser.add_argument('--epochs', type=int, default=15)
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

    # 特征
    features = compute_features(df)
    close = df['close'].reindex(features.index)
    fwd_ret = close.pct_change(args.fwd).shift(-args.fwd)
    target = (fwd_ret > 0).astype(float)

    # 清理
    valid = pd.concat([features, target], axis=1).dropna()
    valid.columns = list(features.columns) + ['target']
    X = valid.iloc[:, :-1].values
    y = valid['target'].values

    # 标准化
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # 时序分割: 70% train, 15% val, 15% test
    n = len(X_scaled)
    train_end = int(n * 0.7)
    val_end = int(n * 0.85)

    X_train, y_train = X_scaled[:train_end], y[:train_end]
    X_val, y_val = X_scaled[train_end:val_end], y[train_end:val_end]
    X_test, y_test = X_scaled[val_end:], y[val_end:]

    # 数据集
    train_ds = TimeSeriesDataset(X_train, y_train, args.lookback)
    val_ds = TimeSeriesDataset(X_val, y_val, args.lookback)
    test_ds = TimeSeriesDataset(X_test, y_test, args.lookback)

    train_loader = DataLoader(train_ds, batch_size=64, shuffle=False)
    val_loader = DataLoader(val_ds, batch_size=64, shuffle=False)
    test_loader = DataLoader(test_ds, batch_size=64, shuffle=False)

    print(f'Train: {len(train_ds)}, Val: {len(val_ds)}, Test: {len(test_ds)}')

    # 模型
    n_features = X_train.shape[1]
    model = PriceTransformer(
        n_features=n_features,
        d_model=64,
        nhead=4,
        num_layers=2,
        lookback=args.lookback,
    )
    print(f'Model params: {sum(p.numel() for p in model.parameters()):,}')

    # 训练
    print(f'Training {args.epochs} epochs...')
    train_losses, val_accs = train_model(model, train_loader, val_loader, epochs=args.epochs)

    # 测试
    model.eval()
    all_preds = []
    all_targets = []
    with torch.no_grad():
        for X_batch, y_batch in test_loader:
            pred = model(X_batch)
            all_preds.extend(pred.numpy().flatten())
            all_targets.extend(y_batch.numpy().flatten())

    all_preds = np.array(all_preds)
    all_targets = np.array(all_targets)
    test_acc = accuracy_score(all_targets, (all_preds > 0.5).astype(int))
    try:
        test_auc = roc_auc_score(all_targets, all_preds)
    except:
        test_auc = 0

    print()
    print('=' * 65)
    print(f'  Transformer: {args.market} {args.timeframe}')
    print('=' * 65)
    print(f'  Train Loss (final): {train_losses[-1]:.4f}')
    print(f'  Val Accuracy (final): {val_accs[-1]:.3f}')
    print(f'  Test Accuracy: {test_acc:.3f}')
    print(f'  Test AUC: {test_auc:.3f}')

    # 用测试集预测回测
    print()
    print('  Backtest on test set:')
    from backtest.engine import SLTPEngine

    test_start = val_end + args.lookback
    test_df = df.iloc[test_start:test_start + len(all_preds)]
    signal = pd.Series(0, index=test_df.index, dtype=int)
    for i in range(len(all_preds)):
        if all_preds[i] > 0.55:
            signal.iloc[i] = 1
        elif all_preds[i] < 0.45:
            signal.iloc[i] = -1

    engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=args.fwd, leverage=1.0)
    stats, trades, equity = engine.run(test_df, signal)

    print(f'  Total Return: {stats["TotalRet%"]:+.1f}%')
    print(f'  MDD: {stats["MDD%"]:.1f}%')
    print(f'  Sharpe: {stats["Sharpe"]:.3f}')
    print(f'  PF: {stats["PF"]:.2f}')
    print(f'  Trades: {stats["Trades"]}')
    print(f'  WR: {stats["WR%"]:.0f}%')
    print('=' * 65)


if __name__ == '__main__':
    from sklearn.metrics import accuracy_score, roc_auc_score
    main()
