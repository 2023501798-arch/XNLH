"""
Prototype: Mean Reversion v1

交易假设: 过去 6h 跌 >1.5% → 未来 12h 存在反弹

极简设计:
  Entry: ret_6h < -1.5%
  Hold: 3 bars (12h)
  Exit: market close
  成本: fee 0.02% + slippage 0.05% + funding 0.01%/8h

不加: ATR, 止盈, 止损, EMA, Regime, Volume
目的: 验证 alpha 能不能 survive trading

用法:
    cd D:/XNLH/quant
    python research/prototype/mean_reversion_v1.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from query import load

# 参数
THRESHOLD = -0.015    # ret_6h < -1.5%
HOLD_BARS = 3         # 持有 3 根 4H bar = 12h
FEE = 0.0002          # 0.02% maker fee
SLIPPAGE = 0.0005     # 0.05% 滑点
FUNDING_RATE = 0.0001 # 0.01% per 8h (≈0.015% per 12h)
COST_PER_TRADE = (FEE + SLIPPAGE) * 2  # 开仓+平仓

print("=" * 70)
print("  Prototype: Mean Reversion v1")
print("=" * 70)
print(f"  Entry: ret_6h < {THRESHOLD*100:.1f}%")
print(f"  Hold:  {HOLD_BARS} bars ({HOLD_BARS * 4}h)")
print(f"  Fee:   {FEE*100:.2f}% per side")
print(f"  Slip:  {SLIPPAGE*100:.2f}%")
print(f"  Fund:  {FUNDING_RATE*100:.3f}% per 8h")
print()

# 加载数据
df = load('BTC', '4H')
df = df[df.index >= '2020-01-01'].copy()
close = df['close'].values
n = len(close)
print(f"  Data: {n} bars, {df.index[0]} ~ {df.index[-1]}")

# 计算 ret_6h
ret_6h = pd.Series(close).pct_change(6).values

# 模拟交易
trades = []
i = 6  # 从第 6 根开始 (ret_6h 需要 6 根)
while i < n - HOLD_BARS:
    if ret_6h[i] < THRESHOLD:
        entry_price = close[i]
        exit_price = close[i + HOLD_BARS]
        gross_ret = (exit_price / entry_price - 1)

        # 扣除成本
        # funding: 12h ≈ 1.5 × (0.01% per 8h)
        funding_cost = FUNDING_RATE * 1.5
        net_ret = gross_ret - COST_PER_TRADE - funding_cost

        trades.append({
            'entry_idx': i,
            'entry_time': str(df.index[i]),
            'entry_price': entry_price,
            'exit_price': exit_price,
            'gross_ret': gross_ret * 100,
            'net_ret': net_ret * 100,
            'cost': (COST_PER_TRADE + funding_cost) * 100,
            'hold_bars': HOLD_BARS,
        })
        i += HOLD_BARS  # 平仓后才能再开
    else:
        i += 1

# 统计
if not trades:
    print("\n  No trades triggered!")
    sys.exit(0)

tdf = pd.DataFrame(trades)
n_trades = len(tdf)
gross_rets = tdf['gross_ret'].values
net_rets = tdf['net_ret'].values

wins = net_rets[net_rets > 0]
losses = net_rets[net_rets <= 0]

win_rate = len(wins) / n_trades * 100
avg_win = wins.mean() if len(wins) > 0 else 0
avg_loss = losses.mean() if len(losses) > 0 else 0
expectancy = (win_rate / 100) * avg_win + (1 - win_rate / 100) * avg_loss
profit_factor = abs(wins.sum() / losses.sum()) if losses.sum() != 0 else float('inf')

# 权益曲线 (简化: 每笔交易独立复利)
equity = [1.0]
for ret in net_rets:
    equity.append(equity[-1] * (1 + ret / 100))
equity = np.array(equity)
total_return = (equity[-1] - 1) * 100

# 年化 (假设每笔 12h, 平均频率)
if n_trades > 1:
    total_hours = (pd.to_datetime(tdf.iloc[-1]['entry_time']) -
                   pd.to_datetime(tdf.iloc[0]['entry_time'])).total_seconds() / 3600
    trades_per_year = n_trades / (total_hours / 8760) if total_hours > 0 else 0
    annual_return = ((1 + total_return / 100) ** (trades_per_year / n_trades) - 1) * 100 if n_trades > 0 else 0
else:
    trades_per_year = 0
    annual_return = 0

# MDD
peak = np.maximum.accumulate(equity)
dd = (equity - peak) / peak
mdd = dd.min() * 100

# Sharpe (简化)
if len(net_rets) > 1:
    sharpe = net_rets.mean() / (net_rets.std() + 1e-10) * np.sqrt(trades_per_year)
else:
    sharpe = 0

# 输出
print()
print(f"  {'='*50}")
print(f"  Results (after costs)")
print(f"  {'='*50}")
print(f"  Trades:         {n_trades}")
print(f"  Win Rate:       {win_rate:.1f}%")
print(f"  Avg Win:        {avg_win:+.3f}%")
print(f"  Avg Loss:       {avg_loss:+.3f}%")
print(f"  Expectancy:     {expectancy:+.4f}%")
print(f"  Profit Factor:  {profit_factor:.2f}")
print(f"  Total Return:   {total_return:+.2f}%")
print(f"  Max Drawdown:   {mdd:.2f}%")
print(f"  Sharpe (est):   {sharpe:.2f}")
print(f"  Trades/Year:    {trades_per_year:.0f}")
print(f"  Cost/Trade:     {tdf['cost'].mean():.3f}%")

# 年度分解
print()
print(f"  {'='*50}")
print(f"  Yearly Breakdown")
print(f"  {'='*50}")
tdf['year'] = pd.to_datetime(tdf['entry_time']).dt.year
for year, group in tdf.groupby('year'):
    yr_rets = group['net_ret'].values
    yr_wins = yr_rets[yr_rets > 0]
    yr_wr = len(yr_wins) / len(yr_rets) * 100
    yr_mean = yr_rets.mean()
    yr_total = ((1 + yr_rets / 100).prod() - 1) * 100
    print(f"  {year}: {len(yr_rets):>4} trades, WR={yr_wr:.0f}%, "
          f"Avg={yr_mean:+.3f}%, Total={yr_total:+.2f}%")

# 最近 10 笔
print()
print(f"  Last 10 trades:")
print(f"  {'Time':<22} {'Entry':>10} {'Exit':>10} {'Gross':>8} {'Net':>8}")
print(f"  {'-'*60}")
for _, row in tdf.tail(10).iterrows():
    print(f"  {row['entry_time']:<22} {row['entry_price']:>10.0f} "
          f"{row['exit_price']:>10.0f} {row['gross_ret']:>+7.2f}% {row['net_ret']:>+7.2f}%")

# 判断
print()
print(f"  {'='*50}")
if expectancy > 0 and profit_factor > 1.2:
    print(f"  ✅ PROTOTYPE PASSED: Alpha survives trading costs.")
    print(f"     Next: Walk-Forward validation")
elif expectancy > 0:
    print(f"  ⚠️ MARGINAL: Positive expectancy but thin edge.")
    print(f"     Consider: tighter threshold or longer hold")
else:
    print(f"  ❌ FAILED: Alpha does not survive trading costs.")
    print(f"     The IC exists but is too weak for real trading.")

print(f"  {'='*50}")
print("Done.")
