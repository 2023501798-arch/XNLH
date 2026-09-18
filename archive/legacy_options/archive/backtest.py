"""
⚠ DEPRECATED — 此文件已废弃，保留仅作参考。
新的期权回测引擎在 options/backtest/ 文件夹下:
    from options.backtest import OptionsBacktestEngine
    from options.backtest.strategies import signal_long_call

原 backtest.py 问题:
- 单文件 524 行混杂数据获取/策略/报告
- 仅支持到期行权, 无逐日盯市
- IV 模型粗糙 (HV×1.15)
- 无 Greeks 风控 / 保证金

期权策略回测框架 (旧版)
========================
用 BTC 历史 K 线 + Black-Scholes 模型模拟期权价格，
回测 5 种策略的收益。

策略:
1. Long Call  (买看涨)
2. Long Put   (买看跌)
3. Short Call (卖看涨)
4. Short Put  (卖看跌)
5. Short Strangle (卖宽跨式 = 卖 OTM Call + 卖 OTM Put)

数据源: 币安期货 BTCUSDT 日线 (fapi.binance.com, 本地可直连)
定价:   Black-Scholes 模型, IV 取固定值或历史波动率
"""
import os
import sys
import requests
import numpy as np
import pandas as pd
from datetime import datetime, timezone, timedelta
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from options.pricing import (
    call_price, put_price, delta, gamma, theta, vega, option_price
)


# ═══════════════════════════════════════════════════════════════
# 数据获取
# ═══════════════════════════════════════════════════════════════

def fetch_btc_daily(limit: int = 500) -> pd.DataFrame:
    """从币安期货拉 BTC 日线"""
    url = 'https://fapi.binance.com/fapi/v1/klines'
    params = {'symbol': 'BTCUSDT', 'interval': '1d', 'limit': limit}
    resp = requests.get(url, params=params, timeout=15)
    data = resp.json()

    rows = []
    for k in data:
        rows.append({
            'date': pd.to_datetime(k[0], unit='ms', utc=True).date(),
            'open': float(k[1]),
            'high': float(k[2]),
            'low': float(k[3]),
            'close': float(k[4]),
            'volume': float(k[5]),
        })
    df = pd.DataFrame(rows)
    df['daily_return'] = df['close'].pct_change()
    df['daily_vol'] = df['daily_return'].rolling(20).std()  # 20日历史波动率
    return df


# ═══════════════════════════════════════════════════════════════
# 期权策略模拟器
# ═══════════════════════════════════════════════════════════════

class OptionBacktester:
    """期权策略回测引擎"""

    def __init__(self, df: pd.DataFrame, risk_free_rate: float = 0.045):
        self.df = df.copy()
        self.r = risk_free_rate
        self.results = {}

    def _calc_iv(self, idx: int, base_iv: float = 0.55) -> float:
        """计算当日期权 IV

        用 20 日历史波动率 (年化) 作为基准,
        加一个溢价 (期权市场通常 IV > HV)
        """
        hv = self.df.iloc[idx].get('daily_vol', 0)
        if pd.isna(hv) or hv == 0:
            return base_iv
        # 年化: 日波动率 * sqrt(365)
        annual_hv = hv * np.sqrt(365)
        # IV = HV * 1.15 (典型溢价)
        iv = annual_hv * 1.15
        # 限制范围
        return np.clip(iv, 0.15, 1.50)

    def _option_pnl(self, entry_price: float, exit_price: float,
                    is_buy: bool, quantity: float = 1.0) -> float:
        """计算单个期权头寸的盈亏"""
        if is_buy:
            return (exit_price - entry_price) * quantity
        else:
            return (entry_price - exit_price) * quantity

    def backtest_long_call(self, dte: int = 7, otm_pct: float = 0.0,
                           capital_per_trade: float = 1000) -> Dict:
        """回测买入看涨期权

        Args:
            dte: 入场时到期天数
            otm_pct: OTM 程度 (0=ATM, 0.05=5% OTM)
            capital_per_trade: 每次投入资金 (USDT)
        """
        trades = []
        df = self.df

        for i in range(20, len(df) - dte):  # 留 20 天预热 + dte 天持有
            spot = df.iloc[i]['close']
            iv = self._calc_iv(i)
            strike = spot * (1 + otm_pct)  # ATM or OTM
            t = dte / 365.0

            # 入场: 买 Call
            entry = call_price(spot, strike, t, self.r, iv)
            if entry <= 0:
                continue

            # 数量 = 资金 / 价格
            qty = capital_per_trade / entry

            # 到期: 期权价值 = 内在价值
            spot_at_expiry = df.iloc[i + dte]['close']
            intrinsic = max(spot_at_expiry - strike, 0)
            exit_val = intrinsic

            pnl = self._option_pnl(entry, exit_val, is_buy=True, quantity=qty)
            pnl_pct = pnl / capital_per_trade * 100

            btc_return = (spot_at_expiry / spot - 1) * 100

            trades.append({
                'date': df.iloc[i]['date'],
                'expiry_date': df.iloc[i + dte]['date'],
                'spot_entry': spot,
                'spot_exit': spot_at_expiry,
                'strike': strike,
                'iv': iv,
                'entry_price': entry,
                'exit_price': exit_val,
                'qty': qty,
                'pnl': pnl,
                'pnl_pct': pnl_pct,
                'btc_return_pct': btc_return,
                'win': pnl > 0,
            })

        return self._summarize(trades, 'Long Call')

    def backtest_long_put(self, dte: int = 7, otm_pct: float = 0.0,
                          capital_per_trade: float = 1000) -> Dict:
        """回测买入看跌期权"""
        trades = []
        df = self.df

        for i in range(20, len(df) - dte):
            spot = df.iloc[i]['close']
            iv = self._calc_iv(i)
            strike = spot * (1 - otm_pct)
            t = dte / 365.0

            entry = put_price(spot, strike, t, self.r, iv)
            if entry <= 0:
                continue
            qty = capital_per_trade / entry

            spot_at_expiry = df.iloc[i + dte]['close']
            intrinsic = max(strike - spot_at_expiry, 0)
            exit_val = intrinsic

            pnl = self._option_pnl(entry, exit_val, is_buy=True, quantity=qty)
            pnl_pct = pnl / capital_per_trade * 100

            btc_return = (spot_at_expiry / spot - 1) * 100

            trades.append({
                'date': df.iloc[i]['date'],
                'expiry_date': df.iloc[i + dte]['date'],
                'spot_entry': spot,
                'spot_exit': spot_at_expiry,
                'strike': strike,
                'iv': iv,
                'entry_price': entry,
                'exit_price': exit_val,
                'qty': qty,
                'pnl': pnl,
                'pnl_pct': pnl_pct,
                'btc_return_pct': btc_return,
                'win': pnl > 0,
            })

        return self._summarize(trades, 'Long Put')

    def backtest_short_call(self, dte: int = 7, otm_pct: float = 0.05,
                            capital_per_trade: float = 1000) -> Dict:
        """回测卖出看涨期权

        Args:
            otm_pct: OTM 程度 (默认 5% OTM, 更安全)
        """
        trades = []
        df = self.df

        for i in range(20, len(df) - dte):
            spot = df.iloc[i]['close']
            iv = self._calc_iv(i)
            strike = spot * (1 + otm_pct)
            t = dte / 365.0

            entry = call_price(spot, strike, t, self.r, iv)
            if entry <= 0:
                continue
            qty = capital_per_trade / entry  # 概念上卖这么多张

            spot_at_expiry = df.iloc[i + dte]['close']
            intrinsic = max(spot_at_expiry - strike, 0)
            exit_val = intrinsic

            # 卖方: 收到 entry, 到期付出 intrinsic
            pnl = self._option_pnl(entry, exit_val, is_buy=False, quantity=qty)
            pnl_pct = pnl / capital_per_trade * 100

            btc_return = (spot_at_expiry / spot - 1) * 100

            trades.append({
                'date': df.iloc[i]['date'],
                'expiry_date': df.iloc[i + dte]['date'],
                'spot_entry': spot,
                'spot_exit': spot_at_expiry,
                'strike': strike,
                'iv': iv,
                'entry_price': entry,
                'exit_price': exit_val,
                'qty': qty,
                'pnl': pnl,
                'pnl_pct': pnl_pct,
                'btc_return_pct': btc_return,
                'win': pnl > 0,
                'assigned': spot_at_expiry > strike,  # 被行权
            })

        return self._summarize(trades, 'Short Call')

    def backtest_short_put(self, dte: int = 7, otm_pct: float = 0.05,
                           capital_per_trade: float = 1000) -> Dict:
        """回测卖出看跌期权"""
        trades = []
        df = self.df

        for i in range(20, len(df) - dte):
            spot = df.iloc[i]['close']
            iv = self._calc_iv(i)
            strike = spot * (1 - otm_pct)
            t = dte / 365.0

            entry = put_price(spot, strike, t, self.r, iv)
            if entry <= 0:
                continue
            qty = capital_per_trade / entry

            spot_at_expiry = df.iloc[i + dte]['close']
            intrinsic = max(strike - spot_at_expiry, 0)
            exit_val = intrinsic

            pnl = self._option_pnl(entry, exit_val, is_buy=False, quantity=qty)
            pnl_pct = pnl / capital_per_trade * 100

            btc_return = (spot_at_expiry / spot - 1) * 100

            trades.append({
                'date': df.iloc[i]['date'],
                'expiry_date': df.iloc[i + dte]['date'],
                'spot_entry': spot,
                'spot_exit': spot_at_expiry,
                'strike': strike,
                'iv': iv,
                'entry_price': entry,
                'exit_price': exit_val,
                'qty': qty,
                'pnl': pnl,
                'pnl_pct': pnl_pct,
                'btc_return_pct': btc_return,
                'win': pnl > 0,
                'assigned': spot_at_expiry < strike,
            })

        return self._summarize(trades, 'Short Put')

    def backtest_short_strangle(self, dte: int = 7,
                                otm_pct_call: float = 0.05,
                                otm_pct_put: float = 0.05,
                                capital_per_trade: float = 1000) -> Dict:
        """回测卖出宽跨式 (Short Strangle)

        同时卖 OTM Call + OTM Put, 收双份权利金。
        只要价格在两个行权价之间, 双份全收。
        """
        trades = []
        df = self.df

        for i in range(20, len(df) - dte):
            spot = df.iloc[i]['close']
            iv = self._calc_iv(i)
            t = dte / 365.0

            call_strike = spot * (1 + otm_pct_call)
            put_strike = spot * (1 - otm_pct_put)

            call_entry = call_price(spot, call_strike, t, self.r, iv)
            put_entry = put_price(spot, put_strike, t, self.r, iv)
            total_entry = call_entry + put_entry
            if total_entry <= 0:
                continue

            qty = capital_per_trade / total_entry

            spot_at_expiry = df.iloc[i + dte]['close']
            call_intrinsic = max(spot_at_expiry - call_strike, 0)
            put_intrinsic = max(put_strike - spot_at_expiry, 0)
            total_exit = call_intrinsic + put_intrinsic

            pnl = self._option_pnl(total_entry, total_exit, is_buy=False, quantity=qty)
            pnl_pct = pnl / capital_per_trade * 100

            btc_return = (spot_at_expiry / spot - 1) * 100

            # 判断区间
            in_range = put_strike <= spot_at_expiry <= call_strike

            trades.append({
                'date': df.iloc[i]['date'],
                'expiry_date': df.iloc[i + dte]['date'],
                'spot_entry': spot,
                'spot_exit': spot_at_expiry,
                'call_strike': call_strike,
                'put_strike': put_strike,
                'iv': iv,
                'total_entry': total_entry,
                'total_exit': total_exit,
                'qty': qty,
                'pnl': pnl,
                'pnl_pct': pnl_pct,
                'btc_return_pct': btc_return,
                'win': pnl > 0,
                'in_range': in_range,
                'breakeven_up': call_strike + total_entry,
                'breakeven_down': put_strike - total_entry,
            })

        return self._summarize(trades, 'Short Strangle')

    def _summarize(self, trades: List[Dict], name: str) -> Dict:
        """汇总交易结果"""
        if not trades:
            return {'name': name, 'trades': 0}

        df = pd.DataFrame(trades)
        wins = df[df['pnl'] > 0]
        losses = df[df['pnl'] <= 0]

        # 累计收益曲线
        df['cum_pnl'] = df['pnl'].cumsum()
        df['cum_pnl_pct'] = df['pnl_pct'].cumsum()

        # 最大回撤
        peak = df['cum_pnl'].expanding().max()
        drawdown = df['cum_pnl'] - peak
        max_dd = drawdown.min()

        return {
            'name': name,
            'trades': len(df),
            'wins': len(wins),
            'losses': len(losses),
            'win_rate': len(wins) / len(df) * 100,
            'total_pnl': df['pnl'].sum(),
            'avg_pnl': df['pnl'].mean(),
            'avg_pnl_pct': df['pnl_pct'].mean(),
            'total_return_pct': df['pnl_pct'].sum(),
            'max_win': df['pnl'].max(),
            'max_loss': df['pnl'].min(),
            'max_dd': max_dd,
            'avg_iv': df['iv'].mean() if 'iv' in df.columns else 0,
            'avg_btc_return': df['btc_return_pct'].mean(),
            'btc_correlation': df['pnl_pct'].corr(df['btc_return_pct']) if len(df) > 2 else 0,
            'trades_df': df,
        }


# ═══════════════════════════════════════════════════════════════
# 报告输出
# ═══════════════════════════════════════════════════════════════

def print_report(results: List[Dict], title: str = ''):
    """打印回测对比报告"""
    print(f"\n{'=' * 90}")
    print(f" {title}")
    print(f"{'=' * 90}")

    # 对比表
    print(f"\n{'策略':<20} {'交易数':>6} {'胜率':>8} {'总收益':>12} {'平均收益':>10} {'最大单笔赚':>12} {'最大单笔亏':>12} {'最大回撤':>10} {'BTC相关性':>10}")
    print(f"{'-'*20} {'-'*6} {'-'*8} {'-'*12} {'-'*10} {'-'*12} {'-'*12} {'-'*10} {'-'*10}")

    for r in results:
        print(f"{r['name']:<20} {r['trades']:>6} {r['win_rate']:>7.1f}% "
              f"${r['total_pnl']:>10,.0f} {r['avg_pnl_pct']:>9.1f}% "
              f"${r['max_win']:>10,.0f} ${r['max_loss']:>10,.0f} "
              f"${r['max_dd']:>8,.0f} {r['btc_correlation']:>10.2f}")

    # 详细分析每个策略
    for r in results:
        if 'trades_df' not in r:
            continue
        df = r['trades_df']
        print(f"\n{'─' * 90}")
        print(f" {r['name']} — 详细分析 ({r['trades']} 笔交易)")
        print(f"{'─' * 90}")
        print(f"  胜率: {r['win_rate']:.1f}% ({r['wins']} 胜 / {r['losses']} 负)")
        print(f"  总收益: ${r['total_pnl']:,.2f}")
        print(f"  平均每笔: ${r['avg_pnl']:,.2f} ({r['avg_pnl_pct']:.1f}%)")
        print(f"  累计收益率: {r['total_return_pct']:.1f}%")
        print(f"  最大单笔赚: ${r['max_win']:,.2f}")
        print(f"  最大单笔亏: ${r['max_loss']:,.2f}")
        print(f"  最大回撤: ${r['max_dd']:,.2f}")
        print(f"  平均 IV: {r['avg_iv']:.1%}")
        print(f"  同期 BTC 平均收益: {r['avg_btc_return']:.1f}%")
        print(f"  与 BTC 相关性: {r['btc_correlation']:.2f} ({'同向' if r['btc_correlation'] > 0.3 else '反向' if r['btc_correlation'] < -0.3 else '低相关'})")

        # 显示前 5 笔和后 5 笔
        if len(df) > 10:
            print(f"\n  前 5 笔交易:")
            cols = ['date', 'spot_entry', 'strike', 'iv', 'entry_price', 'exit_price', 'pnl', 'pnl_pct', 'win']
            display_cols = [c for c in cols if c in df.columns]
            for _, row in df.head(5).iterrows():
                line = f"    {row['date']} | spot=${row['spot_entry']:,.0f}"
                if 'strike' in row:
                    line += f" | K=${row['strike']:,.0f}"
                elif 'call_strike' in row:
                    line += f" | Call K=${row['call_strike']:,.0f} Put K=${row['put_strike']:,.0f}"
                entry_val = row.get('entry_price', row.get('total_entry', 0))
                exit_val = row.get('exit_price', row.get('total_exit', 0))
                line += f" | IV={row['iv']:.1%} | 入=${entry_val:.1f} -> 出=${exit_val:.1f} | PnL=${row['pnl']:.1f} ({row['pnl_pct']:.1f}%)"
                if 'in_range' in row:
                    line += f" | {'[IN]' if row['in_range'] else '[OUT]'}"
                print(line)

            print(f"\n  后 5 笔交易:")
            for _, row in df.tail(5).iterrows():
                line = f"    {row['date']} | spot=${row['spot_entry']:,.0f}"
                if 'strike' in row:
                    line += f" | K=${row['strike']:,.0f}"
                elif 'call_strike' in row:
                    line += f" | Call K=${row['call_strike']:,.0f} Put K=${row['put_strike']:,.0f}"
                entry_val = row.get('entry_price', row.get('total_entry', 0))
                exit_val = row.get('exit_price', row.get('total_exit', 0))
                line += f" | IV={row['iv']:.1%} | 入=${entry_val:.1f} -> 出=${exit_val:.1f} | PnL=${row['pnl']:.1f} ({row['pnl_pct']:.1f}%)"
                if 'in_range' in row:
                    line += f" | {'[IN]' if row['in_range'] else '[OUT]'}"
                print(line)


def main():
    print("=" * 90)
    print(" 期权策略回测 — BTC 500 天历史数据")
    print("=" * 90)

    # 1. 拉取数据
    print("\n拉取 BTC 日线数据...")
    df = fetch_btc_daily(limit=500)
    print(f"数据: {len(df)} 天 ({df.iloc[0]['date']} → {df.iloc[-1]['date']})")
    print(f"BTC 价格区间: ${df['close'].min():,.0f} ~ ${df['close'].max():,.0f}")
    print(f"BTC 最新: ${df.iloc[-1]['close']:,.0f}")
    print(f"平均 20 日波动率: {df['daily_vol'].mean():.4f} (年化 {df['daily_vol'].mean()*np.sqrt(365):.1%})")

    # 2. 初始化回测器
    bt = OptionBacktester(df, risk_free_rate=0.045)

    # 3. 跑 5 种策略 — 持有 7 天到期
    print("\n回测中 (DTE=7, 每笔 $1000)...")
    results_7d = [
        bt.backtest_long_call(dte=7, otm_pct=0.0, capital_per_trade=1000),
        bt.backtest_long_put(dte=7, otm_pct=0.0, capital_per_trade=1000),
        bt.backtest_short_call(dte=7, otm_pct=0.05, capital_per_trade=1000),
        bt.backtest_short_put(dte=7, otm_pct=0.05, capital_per_trade=1000),
        bt.backtest_short_strangle(dte=7, otm_pct_call=0.05, otm_pct_put=0.05, capital_per_trade=1000),
    ]
    print_report(results_7d, '7 天到期 — 策略对比')

    # 4. 跑 30 天到期
    print("\n回测中 (DTE=30, 每笔 $1000)...")
    results_30d = [
        bt.backtest_long_call(dte=30, otm_pct=0.0, capital_per_trade=1000),
        bt.backtest_long_put(dte=30, otm_pct=0.0, capital_per_trade=1000),
        bt.backtest_short_call(dte=30, otm_pct=0.05, capital_per_trade=1000),
        bt.backtest_short_put(dte=30, otm_pct=0.05, capital_per_trade=1000),
        bt.backtest_short_strangle(dte=30, otm_pct_call=0.05, otm_pct_put=0.05, capital_per_trade=1000),
    ]
    print_report(results_30d, '30 天到期 — 策略对比')

    # 5. 最终对比
    print(f"\n{'=' * 90}")
    print(" 最终对比: 7天 vs 30天")
    print(f"{'=' * 90}")
    print(f"\n{'策略':<20} {'7天胜率':>8} {'7天总收益':>12} {'7天回撤':>10} | {'30天胜率':>8} {'30天总收益':>12} {'30天回撤':>10}")
    print(f"{'-'*20} {'-'*8} {'-'*12} {'-'*10} | {'-'*8} {'-'*12} {'-'*10}")
    for r7, r30 in zip(results_7d, results_30d):
        print(f"{r7['name']:<20} {r7['win_rate']:>7.1f}% ${r7['total_pnl']:>10,.0f} ${r7['max_dd']:>8,.0f} | "
              f"{r30['win_rate']:>7.1f}% ${r30['total_pnl']:>10,.0f} ${r30['max_dd']:>8,.0f}")

    print(f"\n{'=' * 90}")
    print("回测完成")
    print(f"{'=' * 90}")
    print("""
注意:
1. 期权价格由 Black-Scholes 模型估算, IV = 历史波动率 × 1.15 溢价
2. 实际市场 IV 可能与模型不同 (情绪/事件溢价)
3. 卖方策略未计入保证金占用成本和强平风险
4. 未计入交易手续费 (币安期权 maker 0.02% / taker 0.03%)
5. 买入策略在到期日行权, 未考虑提前平仓
""")


if __name__ == '__main__':
    main()
