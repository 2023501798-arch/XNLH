"""冻结参数对照检验: MU 交叉验证 + BTC/ETH 负对照 (同期 + 五年分年)
冻结: hold=3h, wick=0.38, body=0.55 | SL3%/TS1.5%/2x/reentry_block
判读:
  MU 赚   -> 形态逻辑有普适性
  MU 崩   -> 参数为 SNDK/SPCX 定制, 判死刑
  BTC/ETH 五年也稳定赚 -> edge 可能来自出场机制而非美股叙事, 需降级解读
  BTC/ETH 长期打平/亏 -> 出场机制无正偏, SNDK/SPCX 的收益归因于标的日内结构 ✓
"""
import sys, os, sqlite3
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal

FROZEN_SIG = dict(hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
# P0-FIX (2026-08-16): take_profit/max_hold 对齐实盘 strategy_config
from quant.backtest.presets import DUAL_MODE_V20 as FROZEN_ENGINE


def run(sym, raw, label, start=None, end=None):
    if start:
        raw = raw[raw['ts'] >= start].reset_index(drop=True)
    if end:
        raw = raw[raw['ts'] < end].reset_index(drop=True)
    if len(raw) < 72:
        print(f'{label:28s} 数据不足 ({len(raw)}), skip')
        return None
    df_sig = build_dual_mode_opening_signal(sym, raw, **FROZEN_SIG)
    d = df_sig.set_index('ts')
    engine = SLTPEngine(**FROZEN_ENGINE)
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])
    span = f"{str(raw['ts'].iloc[0])[:10]}~{str(raw['ts'].iloc[-1])[:10]}"
    print(f"{label:28s} {span} "
          f"| {stats['Trades']:>3}笔 WR{stats['WR%']:>5.1f}% PF{stats['PF']:>5.2f} "
          f"| Ret{stats['TotalRet%']:>+8.2f}% MDD{stats['MDD%']:>+7.2f}% "
          f"| AvgW{stats['AvgWin%']:>+6.2f} AvgL{stats['AvgLoss%']:>+6.2f}")
    return stats, trades


semi = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
# 2026-08-16: binance_vision_2021_2025.db 已在数据大清理中删除 — C 段 (五年负对照)
# 缺数据时优雅跳过; 恢复方法: 重拉 5 年 BTC/ETH 1H 到该库后自动启用
VISION_DB = 'd:/XNLH/data/binance_vision_2021_2025.db'
# 注: sqlite3.connect 会静默创建空库 — 必须同时检查文件非空, 否则空壳文件会骗过守卫
HAS_VISION = os.path.exists(VISION_DB) and os.path.getsize(VISION_DB) > 1024
if HAS_VISION:
    vision = sqlite3.connect(VISION_DB)

print('=' * 110)
print('  A) MU 交叉验证 (冻结参数原封不动, MU 全程未参与参数选择)')
print('=' * 110)
mu = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='MU' ORDER BY ts", semi)
run('MU', mu, 'MU 全量')
run('MU', mu, 'MU 2026-07-01起 (同干净窗口)', start='2026-07-01')
run('MU', mu, 'MU 2026-06-01起', start='2026-06-01')

print()
print('=' * 110)
print('  B) BTC/ETH 负对照 — 同期 (2026-07, 与 SNDK/SPCX 同 regime)')
print('=' * 110)
btc26 = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", semi)
eth26 = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts", semi)
run('BTC', btc26, 'BTC 2026同期')
run('ETH', eth26, 'ETH 2026同期')

print()
print('=' * 110)
print('  C) BTC/ETH 负对照 — 五年分年 (2021-2025, 跨 regime)')
print('=' * 110)
if not HAS_VISION:
    print('  [SKIP] binance_vision_2021_2025.db 不存在 (数据清理已删) — C/D 段跳过')
    print('         恢复: 重拉 2021-2025 BTC/ETH 1H 至该库后重跑')
else:
    btc5 = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", vision)
    eth5 = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts", vision)
    for y in range(2021, 2026):
        run('BTC', btc5, f'BTC {y}', start=f'{y}-01-01', end=f'{y+1}-01-01')
    for y in range(2021, 2026):
        run('ETH', eth5, f'ETH {y}', start=f'{y}-01-01', end=f'{y+1}-01-01')

    print()
    print('=' * 110)
    print('  D) 混合年段抽检 (bull/bear/chop 各取一段 BTC)')
    print('=' * 110)
    run('BTC', btc5, 'BTC 2021牛尾 21Q4', start='2021-10-01', end='2022-01-01')
    run('BTC', btc5, 'BTC 2022熊 22Q2', start='2022-04-01', end='2022-07-01')
    run('BTC', btc5, 'BTC 2023震荡 23H1', start='2023-01-01', end='2023-07-01')
    run('BTC', btc5, 'BTC 2024牛 24H1', start='2024-01-01', end='2024-07-01')
