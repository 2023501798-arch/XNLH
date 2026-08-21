"""
Rotation Engine — 轮动选股引擎
================================
将板块扫描 + 个股筛选 + 币安过滤串联成一个完整的选股流水线。

流水线:
1. 板块扫描 → 选出 Top N 板块
2. 板块内个股筛选 → 按动量+成交量排序
3. 币安可交易性过滤 → 只保留币安有 Stock Token 的
4. 输出最终选股结果
"""

import sqlite3
import pandas as pd
from datetime import datetime
from typing import List, Dict

from config import DB_PATH, SECTOR_MAP, ETF_SECTOR_MAP, SECTOR_TO_SYMBOLS, ROTATION_PARAMS, BINANCE_LISTING_DATES
from sector_screener import load_daily_data, calc_momentum, calc_volume_avg, get_top_sectors
from binance_filter import filter_tradable


def is_past_grace(symbol: str, as_of: datetime = None) -> bool:
    """新上市标的隔离期检查 (项目铁律: 上市初期 45 天流动性噪声不交易)"""
    listing = BINANCE_LISTING_DATES.get(symbol)
    if listing is None:
        return False  # 无上市实证 → 不可选
    as_of = as_of or datetime.now()
    listed_at = datetime.strptime(listing, '%Y-%m-%d')
    return (as_of - listed_at).days >= ROTATION_PARAMS['listing_grace_days']


def select_stocks_in_sector(sector: str, df: pd.DataFrame, top_n: int = 3,
                            eligible=None) -> List[Dict]:
    """在板块内按动量选个股 (先过滤可交易性, 再排名 — 与回测口径物理一致)"""
    params = ROTATION_PARAMS
    lookback = params['lookback_days']
    min_vol = params['min_volume']

    stock_symbols = [s for s in SECTOR_TO_SYMBOLS.get(sector, []) if s in SECTOR_MAP]
    if eligible is not None:
        stock_symbols = [s for s in stock_symbols if eligible(s)]

    candidates = []
    for sym in stock_symbols:
        momentum = calc_momentum(df, sym, lookback)
        vol_avg = calc_volume_avg(df, sym, lookback)
        if momentum != momentum:  # NaN check
            continue
        candidates.append({
            'symbol': sym,
            'momentum': momentum,
            'avg_volume': vol_avg,
            'sector': sector,
        })

    candidates.sort(key=lambda x: x['momentum'], reverse=True)
    filtered = [c for c in candidates if c['avg_volume'] >= min_vol]
    return filtered[:top_n]


def run_rotation(use_live_binance: bool = False) -> Dict:
    """执行完整轮动选股流程

    板块按排名逐个扫描: 若某板块内没有可交易标的 (币安有 + 过隔离期),
    沿排名向下继续找, 直到凑满 top_sectors 个有贡献的板块或板块耗尽。
    """
    print(f"\n{'#'*60}")
    print(f"#  Selection Rotation Engine")
    print(f"#  Run: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#'*60}")

    params = ROTATION_PARAMS
    lookback = params['lookback_days']

    # 1. 板块扫描 (完整排名, 供逐个回退)
    print(f"\n[1/4] Scanning sectors...")
    all_sectors = get_top_sectors(99)  # 取完整排名
    if not all_sectors:
        return {'run_time': datetime.now().isoformat(), 'top_sectors': [],
                'selected_stocks': [], 'n_total': 0}

    # 加载数据 (供个股筛选用)
    all_symbols = list(set(list(SECTOR_MAP.keys()) + list(ETF_SECTOR_MAP.keys())))
    df = load_daily_data(all_symbols, days=lookback + 30)

    # 2. 沿板块排名向下, 选可交易个股
    print(f"\n[2/4] Selecting tradable stocks (sector rank fall-through)...")
    selected_stocks = []
    contributing_sectors = []
    skipped_sectors = []

    for sec in all_sectors:
        if len(contributing_sectors) >= params['top_sectors']:
            break
        stocks = select_stocks_in_sector(
            sec['sector'], df, params['top_stocks_per_sector'],
            eligible=lambda s: s in BINANCE_LISTING_DATES and is_past_grace(s))
        if not stocks:
            skipped_sectors.append(f"{sec['sector']} ({sec['composite_score']:+.2%}) — no tradable")
            continue
        for s in stocks:
            s['binance_symbol'] = s['symbol'] + 'USDT'
            selected_stocks.append(s)
        contributing_sectors.append(sec['sector'])
        for s in stocks:
            print(f"  {s['symbol']:10s} {s['momentum']:+.2%}  vol={s['avg_volume']:,.0f}  [{sec['sector']}] listed={BINANCE_LISTING_DATES[s['symbol']]}")

    for sk in skipped_sectors[:5]:
        print(f"  [skip] {sk}")

    # 4. 输出结果
    print(f"\n[3/4] Final selection:")
    print(f"\n{'Symbol':<12} {'Sector':<15} {'Momentum':<12} {'Volume':<15} {'Binance':<12} {'Listed'}")
    print(f"{'-'*75}")
    for s in selected_stocks:
        print(f"{s['symbol']:<12} {s['sector']:<15} {s['momentum']:+.2%}    {s['avg_volume']:>12,.0f}  {s['binance_symbol']:<12} {BINANCE_LISTING_DATES[s['symbol']]}")

    if not selected_stocks:
        print("\n  [WARN] No tradable stocks found in any sector — check BINANCE_LISTING_DATES.")

    result = {
        'run_time': datetime.now().isoformat(),
        'lookback_days': lookback,
        'top_sectors': contributing_sectors,
        'selected_stocks': selected_stocks,
        'n_total': len(selected_stocks),
    }
    print(f"\n[4/4] Selected {len(selected_stocks)} stocks from {len(contributing_sectors)} contributing sectors "
          f"(scanned {len(all_sectors)} sectors, skipped {len(skipped_sectors)})")

    return result


if __name__ == '__main__':
    result = run_rotation()
    print(f"\n{'='*60}")
    print(f"Selected {result['n_total']} stocks from {len(result['top_sectors'])} sectors")
