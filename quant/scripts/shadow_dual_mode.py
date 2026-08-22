"""
双模态 1H 开盘系统 — Shadow 双轨账本 runner (v1.0 参数冻结版)
================================================================
物理同源: 信号 = quant.trading.signal_builder.build_dual_mode_opening_signal (与回测同一函数)
          执行 = quant.backtest.engine.SLTPEngine (与回测同一引擎, reentry_block=True)

冻结参数 (2026-08-15 终审, 108组稳健性扫描确认平原中心):
  hold=3h, wick=0.38, body=0.55 | 硬SL 3% / TS 1.5% / 动态SL 极值±0.3% | 2x
  标的: SNDK (主仓) + SPCX (次仓)

用法:
  回放自检:   python quant/scripts/shadow_dual_mode.py replay 2026-08-01 2026-08-14
  每日运行:   python quant/scripts/shadow_dual_mode.py daily
  拉最新数据: python quant/scripts/shadow_dual_mode.py update
"""
import sys
import os   # P# 修复 (2026-08-22 回炉): MARKET_DB/LEDGER_DB 数据目录环境变量回退所需
import io
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import requests
from quant.backtest.engine import SLTPEngine
from quant.trading.signal_builder import build_dual_mode_opening_signal
from quant.data.market_store import upsert_klines   # P# 修复 (2026-08-22 回炉): K线写入收口 market_store

SYMBOLS = ['SNDK', 'SPCX']


def _default_db(name):
    # P# 修复 (2026-08-22 回炉): 硬编码盘符路径改 XNLH_DATA_DIR 环境变量优先, 缺省回退仓库 data 目录
    # (参照 scripts/oos_parity._default_db 风格; run_dual_shadow 先设 XNLH_DATA_DIR 再导入本模块, 行为不变)
    d = os.environ.get('XNLH_DATA_DIR', '')
    if d:
        return os.path.join(d, name)
    return str(PROJECT_ROOT / 'data' / name)


MARKET_DB = _default_db('semiconductor_data.db')
LEDGER_DB = _default_db('shadow_ledger.db')
VISION_1H = 'https://data.binance.vision/data/futures/um/daily/klines/{s}USDT/1h/{s}USDT-1h-{d}.zip'
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}

# ── 冻结参数 (禁止调整; 变更需重跑 108 组扫描 + 重新冻结) ──
FROZEN_SIG = dict(hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
# P0-FIX (2026-08-16): take_profit/max_hold 对齐实盘 strategy_config
# 旧值: take_profit=0.99 (等于关闭), max_hold=hold+2 (5h)
# 实盘: take_profit=0.15 (15%), max_hold_hours=3 (3h)
from quant.backtest.presets import DUAL_MODE_V20 as FROZEN_ENGINE, PARAM_HASH


def init_ledger():
    con = sqlite3.connect(LEDGER_DB)
    con.execute("""
        CREATE TABLE IF NOT EXISTS shadow_trades (
            date TEXT, symbol TEXT, direction INTEGER,
            entry_ts TEXT, entry_price REAL, sl_price REAL,
            exit_ts TEXT, exit_price REAL, exit_type TEXT,
            ret_pct REAL, mae REAL, mfe REAL,
            param_hash TEXT, recorded_at TEXT,
            UNIQUE(date, symbol, entry_ts)
        )""")
    con.execute("""
        CREATE TABLE IF NOT EXISTS shadow_runs (
            run_date TEXT, mode TEXT, symbols TEXT,
            n_trades INTEGER, note TEXT, recorded_at TEXT)""")
    con.commit()
    con.close()


def update_market_data(days_back=4):
    """从币安 vision 拉最近 N 天日度 1H zip, 增量合并进 market db"""
    today = datetime.now(timezone.utc).date()
    got = []
    for sym in SYMBOLS:
        con = sqlite3.connect(MARKET_DB)
        for k in range(1, days_back + 1):
            d = (today - timedelta(days=k)).isoformat()
            url = VISION_1H.format(s=sym, d=d)
            try:
                r = requests.get(url, headers=HEADERS, timeout=60)
                if r.status_code == 404:
                    continue
                r.raise_for_status()
                zf = zipfile.ZipFile(io.BytesIO(r.content))
                with zf.open(zf.namelist()[0]) as f:
                    df = pd.read_csv(f, header=None)
                if str(df.iloc[0, 0]).startswith('open_time'):
                    df = df.iloc[1:].reset_index(drop=True)
                df = df.iloc[:, :6]
                df.columns = ['open_time', 'open', 'high', 'low', 'close', 'volume']
                t = df['open_time'].astype('int64')
                t = t.where(t < 10**14, t // 1000)
                df['ts'] = pd.to_datetime(t, unit='ms', utc=True).dt.strftime('%Y-%m-%d %H:%M:%S')
                df.insert(1, 'symbol', sym)
                for c in ['open', 'high', 'low', 'close', 'volume']:
                    df[c] = pd.to_numeric(df[c])
                # 修复 (2026-08-16): 裁掉 open_time 列 — 源 CSV 8 列裁成 7 列规范行
                df = df[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']]
                con.execute("DELETE FROM ohlcv_1h WHERE symbol=? AND ts>=? AND ts<?",
                            (sym, f'{d} 00:00:00', f'{d} 23:59:59'))
                con.commit()
                # P# 修复 (2026-08-22 回炉): DELETE 后写入改调 market_store.upsert_klines
                # (强制空格规范格式+幂等去重), 不再手写 to_sql; 行序按 upsert 约定 ts 在前
                upsert_klines(MARKET_DB, '1h',
                              list(df[['ts', 'symbol', 'open', 'high', 'low', 'close', 'volume']]
                                   .itertuples(index=False, name=None)))
                got.append(f'{sym}/{d}: {len(df)}')
            except Exception as e:
                got.append(f'{sym}/{d}: ERR {type(e).__name__}')
        con.close()
    print('[update] ' + ' | '.join(got) if got else '[update] nothing fetched')


def run_day(day_str, verbose=True):
    """跑指定 UTC 日期: 数据切片(前5天缓冲算EMA) -> 同源信号+引擎 -> 该日 trades 写账本"""
    rows = []
    day = datetime.strptime(day_str, '%Y-%m-%d').date()
    start = (day - timedelta(days=5)).isoformat()
    end_next = (day + timedelta(days=1)).isoformat()
    con = sqlite3.connect(MARKET_DB)
    for sym in SYMBOLS:
        raw = pd.read_sql(
            f"SELECT * FROM ohlcv_1h WHERE symbol='{sym}' AND ts>='{start} 00:00:00' "
            f"AND ts<'{end_next} 00:00:00' ORDER BY ts", con)
        if len(raw) < 72:
            if verbose:
                print(f'  {sym} {day_str}: 数据不足 ({len(raw)} bars), skip')
            continue
        df_sig = build_dual_mode_opening_signal(sym, raw, **FROZEN_SIG)
        # P2: 空 df 守卫 — 信号函数可能返回 None/空 (如时间跨度不足)
        if df_sig is None or df_sig.empty:
            if verbose:
                print(f'  {sym} {day_str}: 信号集为空, skip')
            continue
        d = df_sig.set_index('ts')
        engine = SLTPEngine(**FROZEN_ENGINE)
        stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])
        for tr in trades:
            entry_ts = d.index[tr['entry_idx']]
            if entry_ts.date() != day:
                continue
            exit_ts = d.index[tr['exit_idx']] if tr['exit_idx'] is not None else entry_ts
            rows.append(dict(
                date=day_str, symbol=sym, direction=int(tr['direction']),
                entry_ts=str(entry_ts), entry_price=float(tr['entry_price']),
                sl_price=float(tr['initial_stop']),
                exit_ts=str(exit_ts), exit_price=float(tr['exit_price']),
                exit_type=str(tr['exit_type']), ret_pct=float(tr['return']) * 100,
                mae=float(tr['mae']) if tr.get('mae') is not None else None,
                mfe=float(tr['mfe']) if tr.get('mfe') is not None else None,
                param_hash=PARAM_HASH,
                recorded_at=datetime.now(timezone.utc).isoformat()))
    con.close()

    led = sqlite3.connect(LEDGER_DB)
    n = 0
    for r in rows:
        cur = led.execute("""
            INSERT OR REPLACE INTO shadow_trades
            (date, symbol, direction, entry_ts, entry_price, sl_price,
             exit_ts, exit_price, exit_type, ret_pct, mae, mfe, param_hash, recorded_at)
            VALUES (:date, :symbol, :direction, :entry_ts, :entry_price, :sl_price,
                    :exit_ts, :exit_price, :exit_type, :ret_pct, :mae, :mfe,
                    :param_hash, :recorded_at)""", r)
        n += cur.rowcount
    led.execute("INSERT INTO shadow_runs VALUES (?,?,?,?,?,?)",
                (day_str, 'day', ','.join(SYMBOLS), len(rows), '', 
                 datetime.now(timezone.utc).isoformat()))
    led.commit()
    led.close()
    if verbose:
        for r in rows:
            print(f"  {r['symbol']} {r['entry_ts'][11:16]} "
                  f"{'LONG ' if r['direction']==1 else 'SHORT'} -> {r['exit_type']:18s} "
                  f"{r['ret_pct']:+.2f}%")
        print(f'  [{day_str}] 入账 {n} 笔')
    return len(rows)


def replay(d0, d1):
    d = datetime.strptime(d0, '%Y-%m-%d').date()
    end = datetime.strptime(d1, '%Y-%m-%d').date()
    total = 0
    while d <= end:
        total += run_day(d.isoformat())
        d += timedelta(days=1)
    print(f'\n[replay {d0}..{d1}] 共 {total} 笔入账')
    report()


def daily():
    """每日例行: 拉数据(T+1) -> 跑昨日 -> 报告"""
    update_market_data()
    yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    run_day(yesterday)
    report()


def report():
    led = sqlite3.connect(LEDGER_DB)
    df = pd.read_sql(
        "SELECT * FROM shadow_trades ORDER BY date, symbol, entry_ts", led)
    if df.empty:
        print('[ledger] 空')
        led.close()
        return
    print('=' * 88)
    print(f'  Shadow 账本 | {len(df)} 笔 | 参数指纹 {df.param_hash.iloc[0]}')
    print('=' * 88)
    win = (df.ret_pct > 0).mean() * 100
    gross_w = df.loc[df.ret_pct > 0, 'ret_pct'].sum()
    gross_l = -df.loc[df.ret_pct < 0, 'ret_pct'].sum()
    cum = df.groupby('symbol').ret_pct.sum()
    eq = (1 + df.ret_pct / 100).prod() - 1
    # P# 修复 (2026-08-22 回炉): 无亏损交易时 gross_l=0 直接除会 ZeroDivisionError, 仅在 gross_l>0 时相除否则显示 inf
    pf = gross_w / gross_l if gross_l > 0 else float('inf')
    print(f'  WR {win:.1f}% | PF {pf:.2f} | 等权累计 {eq*100:+.2f}%')
    for sym, g in df.groupby('symbol'):
        e = (1 + g.ret_pct / 100).prod() - 1
        print(f'  {sym}: {len(g)} 笔, 累计 {e*100:+.2f}%, WR {(g.ret_pct>0).mean()*100:.0f}%')
    print('\n  按月:')
    m = df.groupby(df.date.str[:7]).ret_pct.agg(['count', 'sum']).round(2)
    print(m.to_string())
    print('\n  最近 8 笔:')
    print(df.tail(8)[['date', 'symbol', 'direction', 'exit_type', 'ret_pct']]
          .to_string(index=False))
    led.close()


if __name__ == '__main__':
    init_ledger()
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'report'
    if cmd == 'update':
        update_market_data()
    elif cmd == 'replay':
        replay(sys.argv[2], sys.argv[3])
    elif cmd == 'daily':
        daily()
    elif cmd == 'day':
        run_day(sys.argv[2])
    else:
        report()
