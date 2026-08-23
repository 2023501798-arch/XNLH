"""风险包络模拟器 — 验证线① (2026-08-23)
================================================
回答: "连亏熔断 N 笔在历史上会触发几次、锁机多久、错过多少盈利?"
      以及 MDD 10% / 日亏 5% 两道闸的历史触发密度。

方法:
  1. 取当前池 5 标的在 stock_perp.db 的全部 1H 历史 (本地库, 截至库内最新)
  2. 用冻结信号 build_dual_mode_opening_signal 生成信号 (物理同源)
  3. SLTPEngine 逐标的撮合 → 合并为全局交易流 (按入场时间排序)
  4. 叠加风险包络做路径回放:
     - 连亏 N 笔 → 锁机 12h (只禁新开仓, 存量仓走到自然出场, 对齐实盘语义)
     - 权益回撤 >10% → 同样锁机
     - 单日已实现亏损 ≤-5% → 当日剩余新开仓全禁
  5. 扫描 consec_limit ∈ {3,4,5,6} + 基线(无包络), 输出对比表

已知近似 (诚实声明):
  - 池固定为当前 Top5 标的的全历史, 未模拟历史池轮换
  - 数据截至本地 stock_perp.db 库内最新 (~08-20), 非最新
  - 被拦截交易的"放弃盈亏"按拦截时点权益即时重算 (路径依赖)

用法: python quant/scripts/risk_envelope_sim.py [--capital 500]
"""
import argparse
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
QUANT_DIR = os.path.dirname(HERE)
if QUANT_DIR not in sys.path:
    sys.path.insert(0, QUANT_DIR)

import sqlite3
import pandas as pd

from backtest.engine import SLTPEngine
from backtest.presets import DUAL_MODE_V20
from trading.signal_builder import build_dual_mode_opening_signal

DB = os.path.join(QUANT_DIR, 'data', 'stock_perp.db')
POOL = ['AAOI', 'KORU', 'NBIS', 'SAMSUNG', 'SKHYNIX']


def load_all_trades():
    """逐标的跑冻结信号+SLTPEngine, 返回按入场时间排序的全局交易流"""
    conn = sqlite3.connect(DB)
    all_trades = []
    for sym in POOL:
        rows = conn.execute(
            'SELECT ts, open, high, low, close, volume FROM ohlcv '
            'WHERE symbol=? AND interval=? ORDER BY ts',
            (sym + 'USDT', '1h')).fetchall()
        if len(rows) < 300:
            print(f'  [skip] {sym}: 仅 {len(rows)} 根')
            continue
        df = pd.DataFrame(rows, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
        df['ts'] = pd.to_datetime(df['ts'], unit='ms', utc=True)
        df['symbol'] = sym
        sig = build_dual_mode_opening_signal(sym, df)
        if sig is None:
            continue
        d = sig.set_index('ts')
        engine = SLTPEngine(**DUAL_MODE_V20)
        _, trades, _ = engine.run(d, d['signal'], sl_prices=d['sl_price'])
        idx = d.index
        for t in trades:
            all_trades.append({
                'symbol': sym,
                't_entry': idx[t['entry_idx']],
                't_exit': idx[t['exit_idx']],
                'net': t['net_return'],
                'cap': t['capital_return'],
                'exit_type': t['exit_type'],
            })
        print(f'  {sym:<9} {len(trades):>3} 笔  ({str(idx[0].date())} .. {str(idx[-1].date())})')
    conn.close()
    all_trades.sort(key=lambda t: (t['t_entry'], t['t_exit']))
    return all_trades


def simulate(all_trades, consec_limit=None, lock_hours=12, mdd_limit=0.10,
             daily_limit=0.05, capital=500.0, weight=0.2, leverage=2.0):
    """路径回放: 返回统计 dict。consec_limit=None 表示无连亏熔断 (基线)。"""
    eq = capital
    peak = eq
    consec = 0
    max_consec = 0
    lock_until = None
    trips = []
    blocked = []
    day = None
    day_pnl = 0.0
    day_base = eq

    for t in all_trades:
        te = t['t_entry']
        # 冷却到期 → 复位计数 (对齐实盘 reset() 清零语义)
        if lock_until is not None and te >= lock_until:
            consec = 0
            lock_until = None

        reason = None
        if lock_until is not None and te < lock_until:
            reason = 'breaker_lock'
        else:
            dd = (peak - eq) / peak if peak > 0 else 0.0
            if dd > mdd_limit:
                reason = 'mdd'
            else:
                if day != te.date():
                    day = te.date()
                    day_pnl = 0.0
                    day_base = eq
                if day_base > 0 and day_pnl <= -daily_limit * day_base:
                    reason = 'daily'

        if reason:
            foregone = eq * weight * leverage * t['net']
            blocked.append({'t': te, 'symbol': t['symbol'], 'foregone': foregone,
                            'reason': reason})
            continue

        eq_before = eq
        eq += eq * weight * leverage * t['net']
        peak = max(peak, eq)
        if te.date() != day:
            day = te.date()
            day_pnl = 0.0
            day_base = eq_before
        day_pnl += eq - eq_before

        if t['net'] < 0:
            consec += 1
            max_consec = max(max_consec, consec)
            if consec_limit is not None and consec >= consec_limit and lock_until is None:
                lock_until = t['t_exit'] + pd.Timedelta(hours=lock_hours)
                trips.append({'t': t['t_exit'], 'consec': consec,
                              'unlock': lock_until, 'eq_at_trip': round(eq, 2)})
        elif t['net'] > 0:
            consec = 0

    total_lock = sum((x['unlock'] - x['t']).total_seconds() / 3600 for x in trips)
    foregone_by_kind = {}
    for b in blocked:
        foregone_by_kind[b['reason']] = foregone_by_kind.get(b['reason'], 0.0) + b['foregone']
    return {
        'final_eq': round(eq, 2),
        'return_pct': round((eq / capital - 1) * 100, 2),
        'trips': len(trips),
        'trip_detail': trips,
        'lock_hours_total': round(total_lock, 1),
        'blocked_n': len(blocked),
        'foregone_total': round(sum(b['foregone'] for b in blocked), 2),
        'foregone_by_kind': {k: round(v, 2) for k, v in foregone_by_kind.items()},
        'max_consec': max_consec,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--capital', type=float, default=500.0)
    args = ap.parse_args()

    print('=' * 74)
    print('  风险包络模拟器 — 验证线①')
    print('  池:', ','.join(POOL), '| 数据源: stock_perp.db (本地)')
    print('=' * 74)

    all_trades = load_all_trades()
    n = len(all_trades)
    wins = sum(1 for t in all_trades if t['net'] > 0)
    print(f'\n  交易流合计: {n} 笔 | 胜率 {wins / n * 100:.1f}% | '
          f'区间 {all_trades[0]["t_entry"].date()} .. {all_trades[-1]["t_exit"].date()}')

    configs = [('基线 无包络', dict(consec_limit=None))]
    for c in (3, 4, 5, 6):
        configs.append((f'熔断 {c} 笔', dict(consec_limit=c)))

    rows = []
    print()
    header = f'  {"配置":<10} {"期末":>9} {"收益%":>8} {"触发":>4} {"锁机h":>6} {"拦截笔数":>8} {"放弃盈亏U":>9}'
    print(header)
    print('  ' + '-' * 66)
    for name, kw in configs:
        r = simulate(all_trades, capital=args.capital, **kw)
        rows.append((name, r))
        fg = r['foregone_total']
        print(f'  {name:<10} {r["final_eq"]:>9.2f} {r["return_pct"]:>8.2f} '
              f'{r["trips"]:>4} {r["lock_hours_total"]:>6.1f} {r["blocked_n"]:>8} {fg:>9.2f}')
    print('  ' + '-' * 66)
    print('  注: 放弃盈亏为被拦截交易的假设盈亏 (负值=拦对了/正值=错杀);')
    print('      各配置独立完整回放, 路径互不影响。')

    base_r = rows[0][1]
    print()
    for name, r in rows[1:]:
        d_ret = r['return_pct'] - base_r['return_pct']
        kinds = ' | '.join(f'{k}: 放弃 {v:+.2f}U' for k, v in r['foregone_by_kind'].items())
        print(f'  [{name}] 触发 {r["trips"]} 次 | 收益差 {d_ret:+.2f}pp '
              f'| 锁机 {r["lock_hours_total"]}h | 历史最大连亏 {r["max_consec"]}')
        print(f'             拦截明细 {kinds or "(无)"}')

    return 0


if __name__ == '__main__':
    sys.exit(main())
