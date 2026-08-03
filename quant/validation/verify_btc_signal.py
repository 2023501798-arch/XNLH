"""
BTC 信号计算验证 — 逐步拆解
============================
从 alpha_os.db 读取原始数据，逐步执行 signal_builder.build_signal 的每一步，
打印中间结果，验证信号是否正确。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from trading.signal_builder import build_signal


def main():
    conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')

    # ============================================================
    # Step 1: 读取原始数据
    # ============================================================
    print('='*70)
    print('  BTC 信号计算验证 — 逐步拆解')
    print('='*70)

    # 读取最近的 OHLCV 数据 (足够 24+48 根 6H bar)
    limit = (24 + 48) * 6
    ohlcv = pd.read_sql(
        'SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT ?',
        conn, params=('BTC', limit)
    )
    oi = pd.read_sql(
        'SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?',
        conn, params=('BTC', limit)
    )

    print(f'\n  原始数据:')
    print(f'    OHLCV: {len(ohlcv)} 行, {ohlcv["ts"].iloc[-1]} → {ohlcv["ts"].iloc[0]}')
    print(f'    OI:    {len(oi)} 行, {oi["ts"].iloc[-1]} → {oi["ts"].iloc[0]}')

    # 检查 OI 数据有效性
    oi_vals = oi['oi_value'].values
    print(f'\n  OI 数据检查:')
    print(f'    oi_value 范围: {oi_vals.min():,.2f} ~ {oi_vals.max():,.2f}')
    print(f'    oi_value <= 0: {(oi_vals <= 0).sum()} 条')
    print(f'    oi_value 样本 (最后5条):')
    for _, row in oi.head(5).iterrows():
        print(f'      {row["ts"]}  oi_value={row["oi_value"]:,.2f}')

    # ============================================================
    # Step 2: 调用 build_signal (与实盘完全相同)
    # ============================================================
    print(f'\n{"="*70}')
    print('  Step 2: 调用 build_signal (与实盘 alpha_engine.py 完全相同)')
    print(f'{"="*70}')

    d6 = build_signal('BTC', ohlcv, oi, lookback=24, threshold=20)

    if d6 is None or d6.empty:
        print('  ❌ build_signal 返回 None/empty!')
        conn.close()
        return

    print(f'  6H bars 总数: {len(d6)}')

    # ============================================================
    # Step 3: 检查最新 bar 是否未闭合 (与 alpha_engine.py 一致)
    # ============================================================
    now_utc = datetime.now(timezone.utc)
    current_6h_start = now_utc.replace(hour=(now_utc.hour // 6) * 6, minute=0, second=0, microsecond=0)
    print(f'\n  当前 UTC: {now_utc}')
    print(f'  当前 6H bar 起点: {current_6h_start}')
    print(f'  最新 bar 时间戳: {d6.index[-1]}')

    if len(d6) >= 2 and d6.index[-1] >= current_6h_start:
        print(f'  → 最新 bar 未闭合，去掉 (与 alpha_engine.py 一致)')
        d6 = d6.iloc[:-1]

    print(f'  闭合 bars 数: {len(d6)}')

    # ============================================================
    # Step 4: 逐步显示最近 10 根 bar 的计算过程
    # ============================================================
    print(f'\n{"="*70}')
    print('  Step 4: 最近 10 根 6H bar 的计算过程')
    print(f'{"="*70}')
    print(f'  {"时间":<26} {"OI Value":>14} {"chg":>10} {"ph(80%)":>10} {"pl(20%)":>10} {"signal":>8}')
    print(f'  {"-"*26} {"-"*14} {"-"*10} {"-"*10} {"-"*10} {"-"*8}')

    for idx in range(max(0, len(d6) - 10), len(d6)):
        row = d6.iloc[idx]
        ts = d6.index[idx]
        oiv = row['oiv']
        chg = row['chg']
        ph = row['ph']
        pl = row['pl']
        sig = int(row['signal'])
        sig_str = 'LONG' if sig == 1 else ('SHORT' if sig == -1 else 'FLAT')
        print(f'  {str(ts):<26} {oiv:>14,.2f} {chg:>+10.4%} {ph:>+10.4%} {pl:>+10.4%} {sig_str:>8}')

    # ============================================================
    # Step 5: 最新信号分析
    # ============================================================
    print(f'\n{"="*70}')
    print('  Step 5: 最新信号分析')
    print(f'{"="*70}')

    latest = d6.iloc[-1]
    latest_ts = d6.index[-1]
    latest_chg = float(latest['chg'])
    latest_sig = int(latest['signal'])
    latest_ph = float(latest['ph'])
    latest_pl = float(latest['pl'])

    print(f'  最新闭合 bar: {latest_ts}')
    print(f'  OI 变化率 (chg): {latest_chg:+.4%}')
    print(f'  80分位阈值 (ph): {latest_ph:+.4%}')
    print(f'  20分位阈值 (pl): {latest_pl:+.4%}')
    print(f'  chg >= ph? {"是" if latest_chg >= latest_ph else "否"}')
    print(f'  chg <= pl? {"是" if latest_chg <= latest_pl else "否"}')
    print(f'  退化 (ph==pl)? {"是" if latest_ph == latest_pl else "否"}')

    if latest_sig == 1:
        direction = 'LONG'
    elif latest_sig == -1:
        direction = 'SHORT'
    else:
        direction = 'FLAT'

    print(f'\n  → 最终信号: {direction}')
    print(f'  → Score (|chg|): {abs(latest_chg):.4f}')

    # ============================================================
    # Step 6: 手动验证分位数计算
    # ============================================================
    print(f'\n{"="*70}')
    print('  Step 6: 手动验证分位数 (最近24根 bar)')
    print(f'{"="*70}')

    # 取最近 24+1 根 (lookback window + current)
    window = d6['chg'].iloc[-25:-1]  # 不含当前 bar
    print(f'  窗口: {len(window)} 根 bar (不含当前)')
    print(f'  窗口 chg 统计:')
    print(f'    min:  {window.min():+.4%}')
    print(f'    max:  {window.max():+.4%}')
    print(f'    mean: {window.mean():+.4%}')
    print(f'    std:  {window.std():.4%}')

    manual_ph = np.percentile(window.values, 80)
    manual_pl = np.percentile(window.values, 20)
    print(f'\n  手动计算:')
    print(f'    80分位: {manual_ph:+.4%}  (build_signal: {latest_ph:+.4%})  {"✅ 一致" if abs(manual_ph - latest_ph) < 1e-10 else "❌ 不一致"}')
    print(f'    20分位: {manual_pl:+.4%}  (build_signal: {latest_pl:+.4%})  {"✅ 一致" if abs(manual_pl - latest_pl) < 1e-10 else "❌ 不一致"}')

    # 当前 chg 在窗口中的排名
    rank = (window < latest_chg).sum() / len(window) * 100
    print(f'\n  当前 chg 在窗口中的分位: {rank:.1f}%')
    print(f'  (>= 80% → LONG, <= 20% → SHORT, 其他 → FLAT)')

    # ============================================================
    # Step 7: OI 数据质量检查
    # ============================================================
    print(f'\n{"="*70}')
    print('  Step 7: OI 数据质量检查')
    print(f'{"="*70}')

    # 检查最近几天的 OI 值是否合理 (USDT 价值)
    recent_oi = d6['oiv'].iloc[-30:]
    print(f'  最近 30 根 6H bar 的 OI 值:')
    print(f'    min:  {recent_oi.min():,.2f}')
    print(f'    max:  {recent_oi.max():,.2f}')
    print(f'    mean: {recent_oi.mean():,.2f}')
    print(f'    最新: {recent_oi.iloc[-1]:,.2f}')

    # 检查是否有异常跳变
    oi_changes = d6['oiv'].pct_change().iloc[-30:]
    max_jump = oi_changes.abs().max()
    max_jump_ts = d6.index[oi_changes.abs().argmax()]
    print(f'\n  最大 OI 跳变: {max_jump:.2%} @ {max_jump_ts}')

    if max_jump > 0.5:
        print(f'    ⚠️ OI 跳变 > 50%，可能数据异常')
    else:
        print(f'    ✅ OI 跳变在合理范围内')

    # ============================================================
    # Step 8: 对比修复前后
    # ============================================================
    print(f'\n{"="*70}')
    print('  Step 8: OI 数据修复前后对比')
    print(f'{"="*70}')

    # 找修复时间点 (2026-08-03 09:45 UTC)
    fix_time = pd.Timestamp('2026-08-03 09:45', tz='UTC')
    before_fix = d6[d6.index < fix_time]['oiv']
    after_fix = d6[d6.index >= fix_time]['oiv']

    if len(before_fix) > 0 and len(after_fix) > 0:
        print(f'  修复前 (bug期, {len(before_fix)} bars):')
        print(f'    OI 范围: {before_fix.min():,.2f} ~ {before_fix.max():,.2f}')
        print(f'    OI 均值: {before_fix.mean():,.2f}')
        print(f'  修复后 ({len(after_fix)} bars):')
        print(f'    OI 范围: {after_fix.min():,.2f} ~ {after_fix.max():,.2f}')
        print(f'    OI 均值: {after_fix.mean():,.2f}')
    else:
        print(f'  修复前: {len(before_fix)} bars, 修复后: {len(after_fix)} bars')

    # 最近5根bar的详细OI
    print(f'\n  最近5根 bar 的 OI 值:')
    for idx in range(max(0, len(d6) - 5), len(d6)):
        ts = d6.index[idx]
        oiv = d6['oiv'].iloc[idx]
        chg = d6['chg'].iloc[idx]
        print(f'    {str(ts):<26}  OI={oiv:>14,.2f}  chg={chg:+.4%}')

    print(f'\n{"="*70}')
    print('  验证完成')
    print(f'{"="*70}')

    conn.close()


if __name__ == '__main__':
    main()
