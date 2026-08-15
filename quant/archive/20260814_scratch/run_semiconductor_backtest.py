"""
Semiconductor & Tokenized Equities Quantitative Backtest Engine
==============================================================
Backtests the Semiconductor Cluster Strategy on SNDK (SanDisk), MU (Micron), and SOXL:
1. US Active Trading Session Gating (13:00-21:00 UTC)
2. Volume Expansion Trigger (> 2.0x 24H Mean Volume)
3. Dual-Leader Momentum Alignment (SNDK + MU Directional Synchrony)
4. Channel Breakout (24H High/Low Break)
5. Causal SL/TP Execution (3.0% SL, 5.0% TP, 24H Max Holding, 0.05% Taker Fee, Slippage)
"""
import sys, sqlite3, pandas as pd, numpy as np
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = 'd:/XNLH/data/semiconductor_data.db'
conn = sqlite3.connect(DB_PATH)

print("=" * 110)
print("  【闪迪 (SNDK) + 美光 (MU) + SOXL 半导体量化策略全周期回测】")
print("=" * 110)

# 加载数据
df_sndk = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts ASC", conn)
df_mu = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='MU' ORDER BY ts ASC", conn)
df_soxl = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='SOXL' ORDER BY ts ASC", conn)
conn.close()

for df in [df_sndk, df_mu, df_soxl]:
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    df.set_index('ts', inplace=True)

# 统一时间索引
common_idx = df_sndk.index.intersection(df_mu.index).intersection(df_soxl.index)
df_sndk = df_sndk.loc[common_idx].sort_index()
df_mu = df_mu.loc[common_idx].sort_index()
df_soxl = df_soxl.loc[common_idx].sort_index()

print(f"有效对齐 1H K线总数: {len(common_idx)} 根 (时间跨度: {common_idx[0]} 至 {common_idx[-1]})")

# 特征计算
# 1. 成交量均线与放量倍数
df_sndk['vol_ma24'] = df_sndk['volume'].rolling(24).mean()
df_sndk['vol_surge'] = df_sndk['volume'] / df_sndk['vol_ma24']

# 2. 24H 高低点通道
df_sndk['high_24h'] = df_sndk['high'].rolling(24).max().shift(1)
df_sndk['low_24h'] = df_sndk['low'].rolling(24).min().shift(1)

# 3. 6H 收益率 (SNDK, MU, SOXL)
df_sndk['ret_6h'] = df_sndk['close'].pct_change(6)
df_mu['ret_6h'] = df_mu['close'].pct_change(6)
df_soxl['ret_6h'] = df_soxl['close'].pct_change(6)

# 4. 时段标记 (美盘活跃时段 13:00~21:00 UTC)
df_sndk['hour'] = df_sndk.index.hour
df_sndk['is_us_session'] = df_sndk['hour'].isin([13, 14, 15, 16, 17, 18, 19, 20, 21])

# 信号生成逻辑 (因果 T 闭合产生信号)
signals = pd.Series(0, index=df_sndk.index)

for i in range(25, len(df_sndk)):
    t = df_sndk.index[i]
    is_us = df_sndk['is_us_session'].iloc[i]
    vol_surge = df_sndk['vol_surge'].iloc[i]
    close = df_sndk['close'].iloc[i]
    h24 = df_sndk['high_24h'].iloc[i]
    l24 = df_sndk['low_24h'].iloc[i]
    
    sndk_ret6 = df_sndk['ret_6h'].iloc[i]
    mu_ret6 = df_mu['ret_6h'].iloc[i]
    soxl_ret6 = df_soxl['ret_6h'].iloc[i]
    
    # 规则 1: 必须在美盘活跃时段 + 放量超过 1.8 倍
    if is_us and vol_surge >= 1.8:
        # 做多逻辑: 突破 24H 高点 + 闪迪与美光/SOXL 同步多头共振
        if close > h24 and sndk_ret6 > 0.01 and mu_ret6 > 0.005:
            signals.iloc[i] = 1 # LONG
        # 做空逻辑: 跌破 24H 低点 + 闪迪与美光/SOXL 同步空头共振
        elif close < l24 and sndk_ret6 < -0.01 and mu_ret6 < -0.005:
            signals.iloc[i] = -1 # SHORT

df_sndk['signal'] = signals

# 严格 T+1 撮合与 SL/TP 物理回测
initial_capital = 1000.0
capital = initial_capital
position = 0 # 1: Long, -1: Short, 0: None
entry_price = 0.0
entry_idx = 0
trades = []

fee_rate = 0.0005 # 0.05% Taker
slippage = 0.0005 # 0.05% 滑点
sl_pct = 0.03 # 3.0% 固定止损
tp_pct = 0.05 # 5.0% 固定止盈
max_hold_bars = 24 # 24 小时最大持仓时间

equity_curve = [initial_capital]

for i in range(26, len(df_sndk)):
    curr_t = df_sndk.index[i]
    curr_open = df_sndk['open'].iloc[i]
    curr_high = df_sndk['high'].iloc[i]
    curr_low = df_sndk['low'].iloc[i]
    curr_close = df_sndk['close'].iloc[i]
    
    prev_sig = df_sndk['signal'].iloc[i-1] # T-1 产生信号，T 开盘价成交
    
    # 1. 检查持仓出场
    if position != 0:
        bars_held = i - entry_idx
        exit_trade = False
        exit_price = 0.0
        exit_reason = ""
        
        if position == 1: # 多头
            # 止损判断
            sl_price = entry_price * (1.0 - sl_pct)
            tp_price = entry_price * (1.0 + tp_pct)
            
            if curr_low <= sl_price:
                exit_price = sl_price * (1.0 - slippage * 2) # 恶劣滑点
                exit_reason = "STOP_LOSS"
                exit_trade = True
            elif curr_high >= tp_price:
                exit_price = tp_price * (1.0 - slippage)
                exit_reason = "TAKE_PROFIT"
                exit_trade = True
            elif bars_held >= max_hold_bars:
                exit_price = curr_close * (1.0 - slippage)
                exit_reason = "TIMEOUT_24H"
                exit_trade = True
            elif prev_sig == -1: # 反向信号
                exit_price = curr_open * (1.0 - slippage)
                exit_reason = "SIGNAL_REVERSAL"
                exit_trade = True
                
            if exit_trade:
                pnl_pct = (exit_price / entry_price - 1.0) - (fee_rate * 2)
                pnl_usd = capital * 0.5 * pnl_pct # 50% 仓位
                capital += pnl_usd
                trades.append({
                    "entry_time": df_sndk.index[entry_idx],
                    "exit_time": curr_t,
                    "side": "LONG",
                    "entry_price": entry_price,
                    "exit_price": exit_price,
                    "pnl_pct": pnl_pct * 100,
                    "pnl_usd": pnl_usd,
                    "reason": exit_reason,
                    "bars_held": bars_held
                })
                position = 0
                
        elif position == -1: # 空头
            sl_price = entry_price * (1.0 + sl_pct)
            tp_price = entry_price * (1.0 - tp_pct)
            
            if curr_high >= sl_price:
                exit_price = sl_price * (1.0 + slippage * 2)
                exit_reason = "STOP_LOSS"
                exit_trade = True
            elif curr_low <= tp_price:
                exit_price = tp_price * (1.0 + slippage)
                exit_reason = "TAKE_PROFIT"
                exit_trade = True
            elif bars_held >= max_hold_bars:
                exit_price = curr_close * (1.0 + slippage)
                exit_reason = "TIMEOUT_24H"
                exit_trade = True
            elif prev_sig == 1:
                exit_price = curr_open * (1.0 + slippage)
                exit_reason = "SIGNAL_REVERSAL"
                exit_trade = True
                
            if exit_trade:
                pnl_pct = (1.0 - exit_price / entry_price) - (fee_rate * 2)
                pnl_usd = capital * 0.5 * pnl_pct
                capital += pnl_usd
                trades.append({
                    "entry_time": df_sndk.index[entry_idx],
                    "exit_time": curr_t,
                    "side": "SHORT",
                    "entry_price": entry_price,
                    "exit_price": exit_price,
                    "pnl_pct": pnl_pct * 100,
                    "pnl_usd": pnl_usd,
                    "reason": exit_reason,
                    "bars_held": bars_held
                })
                position = 0

    # 2. 检查新开仓
    if position == 0 and prev_sig != 0:
        position = prev_sig
        entry_price = curr_open * (1.0 + slippage if position == 1 else 1.0 - slippage)
        entry_idx = i

    equity_curve.append(capital)

df_trades = pd.DataFrame(trades)

print("\n" + "=" * 110)
print("  【闪迪 (SNDK) 半导体突破策略实测统计】")
print("=" * 110)

if not df_trades.empty:
    total_trades = len(df_trades)
    win_trades = (df_trades['pnl_pct'] > 0).sum()
    loss_trades = (df_trades['pnl_pct'] <= 0).sum()
    win_rate = (win_trades / total_trades) * 100
    
    total_ret_pct = (capital / initial_capital - 1.0) * 100
    avg_win = df_trades[df_trades['pnl_pct'] > 0]['pnl_pct'].mean() if win_trades > 0 else 0.0
    avg_loss = df_trades[df_trades['pnl_pct'] <= 0]['pnl_pct'].mean() if loss_trades > 0 else 0.0
    profit_factor = abs(df_trades[df_trades['pnl_usd'] > 0]['pnl_usd'].sum() / df_trades[df_trades['pnl_usd'] < 0]['pnl_usd'].sum()) if loss_trades > 0 else np.nan
    
    print(f"  • 初始本金: ${initial_capital:,.2f}  ==>  最终权益: ${capital:,.2f}")
    print(f"  • 净收益率: {total_ret_pct:+.2f}%")
    print(f"  • 交易总笔数: {total_trades} 笔 (盈利: {win_trades} 笔, 亏损: {loss_trades} 笔)")
    print(f"  • 胜率 (Win Rate): 【{win_rate:.1f}%】")
    print(f"  • 盈亏比 (Profit Factor): 【{profit_factor:.2f}】")
    print(f"  • 平均盈利: +{avg_win:.2f}% | 平均亏损: {avg_loss:.2f}%")
    print(f"  • 出场原因分布:\n{df_trades['reason'].value_counts().to_string()}")
    
    print("\n▶ 最近 10 笔真实交易明细:")
    print(df_trades[['entry_time', 'exit_time', 'side', 'entry_price', 'exit_price', 'pnl_pct', 'reason']].tail(10).to_string(index=False))
else:
    print("未产生有效交易。")

print("\n" + "=" * 110)
