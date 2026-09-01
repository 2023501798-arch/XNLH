"""
XNLH 标准化四道门禁核验工具
=============================
用法:
    python quant/scripts/verify_universe_gates.py
    python quant/scripts/verify_universe_gates.py --date 2026-08-26
    python quant/scripts/verify_universe_gates.py --pool-size 10

功能:
    1. 运行 AssetScore v2 三层选股模型 (L1 长期质量 -> L2 四道门禁 -> L3 ATR 链式重排)
    2. 打印输出入选 Top N 标的及详细门禁打分
    3. 对抽样重点资产做 4 道门禁详细通过/淘汰原因审计 (Exp30D, PF30D, DecayTrend, 24H Volume %)
"""
import sys
import os
import argparse
import sqlite3
from datetime import datetime, timezone
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.universe.asset_score_v2 import compute_asset_scores, _check_recent_health
from quant.universe.config import _DB_PATH, ASSET_SCORE_V2
from quant.config.paths import get_db_path


def main():
    parser = argparse.ArgumentParser(description="四道门禁与选股全景核验工具")
    parser.add_argument("--date", type=str, default=None, help="指定评估日期 (YYYY-MM-DD), 默认今天")
    parser.add_argument("--pool-size", type=int, default=5, help="输出资产池大小")
    args = parser.parse_args()

    eval_date = args.date or datetime.now(timezone.utc).strftime('%Y-%m-%d')

    print("=" * 110)
    print(f"  XNLH 选股四道门禁实证核验报告 (评估日: {eval_date})")
    print("=" * 110)

    # 1. 运行 compute_asset_scores
    results = compute_asset_scores(eval_date, pool_size=args.pool_size)

    print(f"\n>>> [1] 算法选出最终生产池 (Top {len(results)}):")
    print(f"  {'Rank':<6} {'Symbol':<14} {'L_score':<10} {'ATR%':<8} {'Recent Health 状态'}")
    print(f"  {'-'*75}")
    for r in results:
        print(f"  {r['rank']:<6} {r['symbol']:<14} {r['L_score']:<10.1f} {r['atr_percentile']:<8.1f} {r['recent_health']}")

    # 2. 详细门禁抽样检查
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row

    # 获取 24H 成交额百分位
    vol_percentile_map = {}
    try:
        alpha_db = get_db_path('alpha_os.db')
        if not os.path.exists(alpha_db):
            alpha_db = os.path.join(_QUANT_DIR, 'data', 'alpha_os.db')
        ed_str = f"{eval_date} 23:59:59"
        conn_alpha = sqlite3.connect(alpha_db)
        df_vol = pd.read_sql("""
            SELECT symbol, sum(close * volume) as vol_24h
            FROM (
                SELECT symbol, close, volume,
                       row_number() over (partition by symbol order by ts desc) as rn
                FROM ohlcv_1h 
                WHERE ts <= ?
            )
            WHERE rn <= 24
            GROUP BY symbol
        """, conn_alpha, params=(ed_str,))
        conn_alpha.close()
        if not df_vol.empty:
            v_vals = sorted([(r['symbol'], float(r['vol_24h'])) for _, r in df_vol.iterrows()], key=lambda x: x[1])
            n_vol = len(v_vals)
            if n_vol > 1:
                for idx, (sym, val) in enumerate(v_vals):
                    pct = idx / (n_vol - 1) * 100.0
                    vol_percentile_map[sym] = pct
                    vol_percentile_map[sym + 'USDT'] = pct
                    vol_percentile_map[sym.replace('USDT', '')] = pct
    except Exception as e:
        print(f"  [WARN] 计算成交额分位异常: {e}")

    sample_symbols = ['SOXL', 'AAOI', 'KODEX200', 'USAR', 'DRAM', 'SAMSUNG', 'KORU', 'LITE', 'ORCL']
    print(f"\n>>> [2] 重点标的四道门禁状态深度剖析 ({eval_date}):")
    print(f"  {'Symbol':<10} {'PASS?':<8} {'Exp30D (>=0)':<14} {'PF30D (>=1.0)':<14} {'Trend (>=-0.15)':<16} {'Vol% (>=50%)':<14} {'Reason'}")
    print(f"  {'-'*100}")
    for sym in sample_symbols:
        h = _check_recent_health(sym + 'USDT', eval_date, conn, ASSET_SCORE_V2, vol_percentile_map)
        if h['exp_30d'] is not None:
            vol_p = vol_percentile_map.get(sym, vol_percentile_map.get(sym + 'USDT', -1))
            vol_str = f"{vol_p:.1f}%" if vol_p >= 0 else "N/A"
            exp_str = f"{h['exp_30d']:+.3f}"
            pf_str = f"{h['pf_30d']:.2f}"
            trend_str = f"{h['trend']:+.4f}"
            pass_str = "✅ PASS" if h['pass'] else "❌ FAIL"
            print(f"  {sym:<10} {pass_str:<8} {exp_str:<14} {pf_str:<14} {trend_str:<16} {vol_str:<14} {h['reason']}")
    conn.close()
    print("\n" + "=" * 110)


if __name__ == '__main__':
    main()
