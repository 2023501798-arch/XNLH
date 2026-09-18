"""
DCA 策略对比回测 — 本地数据 (market_data.duckdb)

策略 A: 每天定投 50 RMB (2x 杠杆)
策略 B: 跌 1% 买 150 RMB (2x 杠杆)
策略 C: 跌 1.5% 买 150 RMB (2x 杠杆)

对比: 总投入、买入次数、最终市值、收益率、最大回撤
"""

import sys
import duckdb
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta

DB_PATH = Path(r'D:\XNLH\_archive_2026_03_04\data_hub\market_data.duckdb')
RMB_USDT_RATE = 7.3
LEVERAGE = 2


def load_data(inst_id: str, days: int = 365) -> pd.DataFrame:
    """加载近 N 天日线数据"""
    db = duckdb.connect(str(DB_PATH), read_only=True)
    df = db.execute("""
        SELECT ts, close FROM klines
        WHERE inst_id = ? AND bar = '1D'
        ORDER BY ts DESC LIMIT ?
    """, [inst_id, days]).fetchdf()
    db.close()

    df = df.sort_values('ts').reset_index(drop=True)
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def backtest_daily_dca(df: pd.DataFrame, daily_rmb: float, asset: str):
    """策略 A: 每天定投"""
    daily_usdt = daily_rmb / RMB_USDT_RATE * LEVERAGE
    total_size = 0.0
    total_cost = 0.0
    buys = []
    equity_curve = []

    for _, row in df.iterrows():
        price = row['close']
        ts = row['ts']
        size = daily_usdt / price
        total_size += size
        total_cost += daily_usdt
        buys.append({'ts': ts, 'price': price, 'size': size, 'cost': daily_usdt})
        equity_curve.append({'ts': ts, 'equity': total_size * price})

    market_value = total_size * df.iloc[-1]['close']
    pnl = market_value - total_cost
    pnl_pct = pnl / total_cost if total_cost > 0 else 0
    avg_price = total_cost / total_size if total_size > 0 else 0

    # 最大回撤
    peak = 0
    max_dd = 0
    for pt in equity_curve:
        if pt['equity'] > peak:
            peak = pt['equity']
        dd = (peak - pt['equity']) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd

    return {
        'strategy': f'每天定投 {daily_rmb:.0f} RMB',
        'asset': asset,
        'days': len(df),
        'buy_count': len(buys),
        'total_rmb': total_cost * RMB_USDT_RATE / LEVERAGE,
        'total_cost_usdt': total_cost,
        'avg_price': avg_price,
        'final_price': df.iloc[-1]['close'],
        'market_value': market_value,
        'pnl_usdt': pnl,
        'pnl_pct': pnl_pct,
        'max_drawdown': max_dd,
        'equity_curve': equity_curve,
    }


def backtest_dip_buy(df: pd.DataFrame, dip_pct: float, buy_rmb: float, asset: str):
    """策略 B: 跌了才买"""
    buy_usdt = buy_rmb / RMB_USDT_RATE * LEVERAGE
    total_size = 0.0
    total_cost = 0.0
    ref_price = 0.0
    buys = []
    equity_curve = []

    for _, row in df.iterrows():
        price = row['close']
        ts = row['ts']

        if ref_price == 0:
            # 首次买入
            size = buy_usdt / price
            total_size += size
            total_cost += buy_usdt
            ref_price = price
            buys.append({'ts': ts, 'price': price, 'size': size, 'cost': buy_usdt, 'reason': 'initial'})
        else:
            drop = (ref_price - price) / ref_price
            if drop >= dip_pct:
                size = buy_usdt / price
                total_size += size
                total_cost += buy_usdt
                ref_price = price
                buys.append({'ts': ts, 'price': price, 'size': size, 'cost': buy_usdt, 'reason': f'dip {drop:.1%}'})

        equity_curve.append({'ts': ts, 'equity': total_size * price if total_size > 0 else 0})

    market_value = total_size * df.iloc[-1]['close'] if total_size > 0 else 0
    pnl = market_value - total_cost if total_cost > 0 else 0
    pnl_pct = pnl / total_cost if total_cost > 0 else 0
    avg_price = total_cost / total_size if total_size > 0 else 0

    # 最大回撤
    peak = 0
    max_dd = 0
    for pt in equity_curve:
        if pt['equity'] > peak:
            peak = pt['equity']
        dd = (peak - pt['equity']) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd

    return {
        'strategy': f'跌 {dip_pct:.1%} 买 {buy_rmb:.0f} RMB',
        'asset': asset,
        'days': len(df),
        'buy_count': len(buys),
        'total_rmb': total_cost * RMB_USDT_RATE / LEVERAGE,
        'total_cost_usdt': total_cost,
        'avg_price': avg_price,
        'final_price': df.iloc[-1]['close'],
        'market_value': market_value,
        'pnl_usdt': pnl,
        'pnl_pct': pnl_pct,
        'max_drawdown': max_dd,
        'equity_curve': equity_curve,
        'buys': buys,
    }


def backtest_combo(df: pd.DataFrame, base_rmb: float, dip_rmb: float, asset: str):
    """策略 D: 每天定投 base_rmb，跌了就买 dip_rmb"""
    base_usdt = base_rmb / RMB_USDT_RATE * LEVERAGE
    dip_usdt = dip_rmb / RMB_USDT_RATE * LEVERAGE
    total_size = 0.0
    total_cost = 0.0
    ref_price = 0.0
    buys = []
    equity_curve = []

    for _, row in df.iterrows():
        price = row['close']
        ts = row['ts']

        if ref_price == 0:
            size = base_usdt / price
            total_size += size
            total_cost += base_usdt
            ref_price = price
            buys.append({'ts': ts, 'price': price, 'size': size, 'cost': base_usdt, 'reason': 'daily'})
        else:
            is_dip = price < ref_price
            if is_dip:
                size = dip_usdt / price
                total_size += size
                total_cost += dip_usdt
                drop = (ref_price - price) / ref_price
                buys.append({'ts': ts, 'price': price, 'size': size, 'cost': dip_usdt, 'reason': f'dip {drop:.1%}'})
            else:
                size = base_usdt / price
                total_size += size
                total_cost += base_usdt
                buys.append({'ts': ts, 'price': price, 'size': size, 'cost': base_usdt, 'reason': 'daily'})
            ref_price = price

        equity_curve.append({'ts': ts, 'equity': total_size * price})

    market_value = total_size * df.iloc[-1]['close']
    pnl = market_value - total_cost
    pnl_pct = pnl / total_cost if total_cost > 0 else 0
    avg_price = total_cost / total_size if total_size > 0 else 0

    peak = 0
    max_dd = 0
    for pt in equity_curve:
        if pt['equity'] > peak:
            peak = pt['equity']
        dd = (peak - pt['equity']) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd

    daily_count = sum(1 for b in buys if b['reason'] == 'daily')
    dip_count = sum(1 for b in buys if b['reason'].startswith('dip'))

    return {
        'strategy': f'每天{base_rmb:.0f}/跌买{dip_rmb:.0f}',
        'asset': asset,
        'days': len(df),
        'buy_count': len(buys),
        'daily_count': daily_count,
        'dip_count': dip_count,
        'total_rmb': total_cost * RMB_USDT_RATE / LEVERAGE,
        'total_cost_usdt': total_cost,
        'avg_price': avg_price,
        'final_price': df.iloc[-1]['close'],
        'market_value': market_value,
        'pnl_usdt': pnl,
        'pnl_pct': pnl_pct,
        'max_drawdown': max_dd,
        'equity_curve': equity_curve,
        'buys': buys,
    }


def print_result(r):
    print(f"\n  {r['strategy']}")
    print(f"  {'─' * 50}")
    print(f"  回测天数:   {r['days']} 天")
    print(f"  买入次数:   {r['buy_count']} 次", end='')
    if 'daily_count' in r:
        print(f" (日常{r['daily_count']}次 + 跌买{r['dip_count']}次)")
    else:
        print()
    print(f"  总投入:     {r['total_rmb']:.0f} RMB (${r['total_cost_usdt']:.2f} USDT)")
    print(f"  均价:       ${r['avg_price']:.2f}")
    print(f"  最终价格:   ${r['final_price']:.2f}")
    print(f"  市值:       ${r['market_value']:.2f} USDT")
    print(f"  盈亏:       ${r['pnl_usdt']:.2f} ({r['pnl_pct']:+.2%})")
    print(f"  最大回撤:   {r['max_drawdown']:.2%}")

    if 'buys' in r and r['buys']:
        # 只显示跌买明细
        dip_buys = [b for b in r['buys'] if b['reason'] != 'daily']
        if dip_buys:
            print(f"\n  跌买明细:")
            for b in dip_buys[:15]:
                print(f"    {b['ts'].strftime('%Y-%m-%d')}  ${b['price']:.2f}  x{b['size']:.4f}  {b['cost']:.1f} USDT  {b['reason']}")
            if len(dip_buys) > 15:
                print(f"    ... 共 {len(dip_buys)} 次")


def print_compare(results, label=''):
    """打印多策略对比表"""
    if label:
        print(f"\n  {label}")
    w = 18
    header = f"    {'指标':<14}" + ''.join(f"{r['strategy']:>{w}}" for r in results)
    print(header)
    print(f"    {'─' * (14 + w * len(results))}")
    print(f"    {'总投入 RMB':<14}" + ''.join(f"{r['total_rmb']:>{w}.0f}" for r in results))
    print(f"    {'买入次数':<14}" + ''.join(f"{r['buy_count']:>{w}}" for r in results))
    print(f"    {'均价':<14}" + ''.join(f"{'$'+str(round(r['avg_price'],2)):>{w}}" for r in results))
    print(f"    {'收益率':<14}" + ''.join(f"{r['pnl_pct']:>+{w}.2%}" for r in results))
    print(f"    {'盈亏 USDT':<14}" + ''.join(f"{'$'+str(round(r['pnl_usdt'],2)):>{w}}" for r in results))
    print(f"    {'最大回撤':<14}" + ''.join(f"{r['max_drawdown']:>{w}.2%}" for r in results))
    for r in results:
        r['roi'] = r['pnl_usdt'] / r['total_cost_usdt'] if r['total_cost_usdt'] > 0 else 0
    print(f"    {'每元收益':<14}" + ''.join(f"{r['roi']:>+{w}.2%}" for r in results))


def main():
    print("=" * 80)
    print("  DCA 策略对比回测 (本地数据)")
    print("  A: 每天定投 50 RMB")
    print("  B: 跌 1% 买 150 RMB")
    print("  C: 跌 1.5% 买 150 RMB")
    print("  D: 每天 30 / 跌了买 40 (组合)")
    print("  杠杆: 2x")
    print("=" * 80)

    for asset in ['SPY-USDT-SWAP', 'QQQ-USDT-SWAP']:
        ticker = asset.split('-')[0]
        print(f"\n{'━' * 80}")
        print(f"  {ticker} — 近 1 年")
        print(f"{'━' * 80}")

        df = load_data(asset, days=365)
        if df.empty:
            print(f"  {ticker}: 无数据")
            continue

        print(f"  数据: {df.iloc[0]['ts'].strftime('%Y-%m-%d')} ~ {df.iloc[-1]['ts'].strftime('%Y-%m-%d')} ({len(df)} 天)")

        a = backtest_daily_dca(df, 50, ticker)
        b = backtest_dip_buy(df, 0.01, 150, ticker)
        c = backtest_dip_buy(df, 0.015, 150, ticker)
        d = backtest_combo(df, 30, 40, ticker)

        for r in [a, b, c, d]:
            print_result(r)

        print_compare([a, b, c, d], f"{ticker} 1 年对比")

    # 多年回测
    for years in [3, 5]:
        print(f"\n{'━' * 80}")
        print(f"  SPY — 近 {years} 年")
        print(f"{'━' * 80}")

        df_ny = load_data('SPY-USDT-SWAP', days=365*years)
        if df_ny.empty:
            print("  无数据")
            continue

        print(f"  数据: {df_ny.iloc[0]['ts'].strftime('%Y-%m-%d')} ~ {df_ny.iloc[-1]['ts'].strftime('%Y-%m-%d')} ({len(df_ny)} 天)")

        a_ny = backtest_daily_dca(df_ny, 50, 'SPY')
        b_ny = backtest_dip_buy(df_ny, 0.01, 150, 'SPY')
        c_ny = backtest_dip_buy(df_ny, 0.015, 150, 'SPY')
        d_ny = backtest_combo(df_ny, 30, 40, 'SPY')

        print_compare([a_ny, b_ny, c_ny, d_ny], f"SPY {years} 年对比")

    print("\n" + "=" * 80)


if __name__ == '__main__':
    main()
