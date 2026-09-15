"""
XNLH 数据清洗机制 — alpha_os.db 统一质量管理
================================================
功能:
  1. 从币安 Vision 拉取最新 1H K线 写入 alpha_os.db
  2. 数据质量检查 (缺口/重复/价格异常/时间戳格式/OHLC逻辑)
  3. 自动修复 (去重/排序/删除异常行/格式统一)
  4. 每日增量更新 (拉取最近12个月+本月日度)

用法:
  python data_cleaner.py fetch SNDK     # 拉取/更新 SNDK 1H
  python data_cleaner.py fetch SPCX     # 拉取/更新 SPCX 1H
  python data_cleaner.py check          # 检查所有标的
  python data_cleaner.py check SNDK     # 检查单个标的
  python data_cleaner.py clean          # 清洗+修复所有数据
  python data_cleaner.py status         # 数据状态摘要
  python data_cleaner.py all            # fetch + check + clean 全流程
"""
import sys
import os
import io
import sqlite3
import zipfile
from datetime import datetime, timezone

import pandas as pd
import requests

try:
    from data.market_store import ensure_table  # OHLCV schema 唯一事实源 (2026-08-22 回炉)
except ImportError:  # 以脚本方式直接运行时的回退
    from market_store import ensure_table

sys.stdout.reconfigure(encoding='utf-8')

# ============================================================
# 配置
# ============================================================
_DEFAULT_DATA_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get('XNLH_DATA_DIR', _DEFAULT_DATA_DIR)
DB_PATH = os.path.join(DATA_DIR, 'alpha_os.db')
BINANCE_DB_PATH = os.path.join(DATA_DIR, 'binance_tradifi.db')
TABLE = 'ohlcv_1h'
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
VISION_BASE = 'https://data.binance.vision/data/futures/um'

# 当前 universe (dual_mode_1h)
SYMBOLS = ['SNDK', 'SPCX']


def _build_urls(symbol_usdt, tf='1h'):
    """构建最近 12 个月月度 + 本月日度的下载 URL"""
    now = datetime.now(timezone.utc)
    months = []
    y, m = now.year, now.month
    for _ in range(12):
        months.append(f'{y}-{m:02d}')
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()

    today = now.day
    days = [f'{now.year}-{now.month:02d}-{d:02d}' for d in range(1, today + 1)]

    urls = [f'{VISION_BASE}/monthly/klines/{symbol_usdt}/{tf}/{symbol_usdt}-{tf}-{mo}.zip'
            for mo in months]
    urls += [f'{VISION_BASE}/daily/klines/{symbol_usdt}/{tf}/{symbol_usdt}-{tf}-{d}.zip'
             for d in days]
    return urls


# ============================================================
# 1. 数据拉取
# ============================================================
def _fetch_zip(url):
    r = requests.get(url, headers=HEADERS, timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return zipfile.ZipFile(io.BytesIO(r.content))


def _parse_candles(zf):
    name = zf.namelist()[0]
    with zf.open(name) as f:
        df = pd.read_csv(f, header=None)
    if str(df.iloc[0, 0]).startswith('open_time'):
        df = df.iloc[1:].reset_index(drop=True)
    df = df.iloc[:, :6]
    df.columns = ['open_time', 'open', 'high', 'low', 'close', 'volume']
    t = df['open_time'].astype('int64')
    t = t.where(t < 10**14, t // 1000)
    df['ts'] = pd.to_datetime(t, unit='ms', utc=True).dt.strftime('%Y-%m-%d %H:%M:%S')
    for c in ['open', 'high', 'low', 'close', 'volume']:
        df[c] = pd.to_numeric(df[c])
    return df[['ts', 'open', 'high', 'low', 'close', 'volume']]


def fetch_symbol(symbol, tf='1h', db_path=None):
    """从币安 Vision 拉取 symbol 的 1H K线并写入 binance_tradifi.db (历史参考库)"""
    target_db = db_path or BINANCE_DB_PATH
    symbol_upper = symbol.upper()
    symbol_usdt = f'{symbol_upper}USDT'

    print(f'\n[FETCH] {symbol_usdt} {tf} -> {target_db}')

    urls = _build_urls(symbol_usdt, tf)
    frames = []
    failed_urls = []  # E1 修复: 记录失败月份, 任一失败则放弃替换 (防删全表写残缺)
    for url in urls:
        tag = url.split('/')[-1]
        try:
            zf = _fetch_zip(url)
            if zf is None:
                continue  # 源文件不存在 (如当月 zip 未发布) — 常态, 不视为失败
            df = _parse_candles(zf)
            frames.append(df)
            print(f'  {tag:36s} {len(df):5d} bars')
        except Exception as e:
            failed_urls.append(tag)
            print(f'  {tag:36s} ERROR {type(e).__name__}: {e}')

    if failed_urls:
        print(f'  ABORTED: {len(failed_urls)}/{len(urls)} source files failed '
              f'({failed_urls[:3]}...) — keep existing DB data untouched')
        return False

    if not frames:
        print(f'  WARNING: No data fetched for {symbol_usdt}')
        return False

    df_all = pd.concat(frames).drop_duplicates(subset='ts').sort_values('ts').reset_index(drop=True)
    df_all.insert(1, 'symbol', symbol_upper)

    print(f'  Total: {len(df_all)} bars  {df_all["ts"].iloc[0]} ~ {df_all["ts"].iloc[-1]}')

    conn = sqlite3.connect(target_db)
    try:
        # P0 对齐 (2026-08-22 回炉): 建表走 market_store 唯一定义
        ensure_table(conn, TABLE)
        # P1 修复: 只删除本次回写窗口内的旧数据 — 旧实现 DELETE 全部历史,
        # 会把 12 个月回写窗之外的存量静默截断。
        conn.execute(f"DELETE FROM {TABLE} WHERE symbol=? AND ts >= ?",
                     (symbol_upper, str(df_all['ts'].iloc[0])))
        df_all.to_sql(TABLE, conn, if_exists='append', index=False)
        conn.commit()

        row = conn.execute(
            f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM {TABLE} WHERE symbol='{symbol_upper}'"
        ).fetchone()
        print(f'  Written: {row[2]} bars  {row[0]} ~ {row[1]}')
    finally:
        conn.close()
    return True


# ============================================================
# 2. 数据质量检查
# ============================================================
def check_symbol(symbol):
    """检查单个标的的数据质量"""
    symbol = symbol.upper()
    conn = sqlite3.connect(DB_PATH)
    try:
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM {TABLE} "
            f"WHERE symbol='{symbol}' ORDER BY ts", conn
        )
    finally:
        conn.close()

    if df.empty:
        print(f'  [{symbol}] NO DATA')
        return {'symbol': symbol, 'status': 'EMPTY', 'issues': ['no data']}

    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    issues = []

    # 重复时间戳
    dups = df['ts'].duplicated().sum()
    if dups > 0:
        issues.append(f'{dups} duplicate timestamps')
        print(f'  [{symbol}] DUP: {dups} duplicate timestamps')

    # 时间不单调
    if not df['ts'].is_monotonic_increasing:
        issues.append('timestamps not monotonic')
        print(f'  [{symbol}] ORDER: timestamps not monotonic')

    # 缺口检测 (>72h 报警, 允许周末停盘)
    if len(df) > 2:
        diffs = df['ts'].diff().dropna().dt.total_seconds() / 3600
        big_gaps = diffs[diffs > 72]
        if len(big_gaps) > 0:
            issues.append(f'{len(big_gaps)} gaps > 72h')
            print(f'  [{symbol}] GAP: {len(big_gaps)} gaps > 72h')
            for idx in big_gaps.index[:3]:
                print(f'    {df["ts"].iloc[idx-1]} -> {df["ts"].iloc[idx]} ({diffs.loc[idx]:.0f}h)')

    # 价格异常 (零/负)
    bad_prices = (df[['open', 'high', 'low', 'close']] <= 0).any(axis=1).sum()
    if bad_prices > 0:
        issues.append(f'{bad_prices} zero/negative prices')
        print(f'  [{symbol}] PRICE: {bad_prices} zero/negative prices')

    # 价格突变 (>30%, 可能拆股)
    pct = df['close'].pct_change().abs()
    splits = pct[pct > 0.30]
    if len(splits) > 0:
        issues.append(f'{len(splits)} price jumps >30% (possible split)')
        print(f'  [{symbol}] SPLIT: {len(splits)} jumps >30%:')
        for idx in splits.index[:3]:
            print(f'    {df["ts"].iloc[idx]}: {pct.loc[idx]*100:.1f}%')

    # OHLC 逻辑 (high>=low, high>=open/close, low<=open/close)
    bad_ohlc = ((df['high'] < df['low']) | (df['high'] < df['open']) |
                (df['high'] < df['close']) | (df['low'] > df['open']) |
                (df['low'] > df['close'])).sum()
    if bad_ohlc > 0:
        issues.append(f'{bad_ohlc} OHLC logic violations')
        print(f'  [{symbol}] OHLC: {bad_ohlc} logic violations')

    # 时间戳格式
    bad_fmt = df['ts'].astype(str).str.match(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}').sum()
    if bad_fmt < len(df):
        issues.append(f'{len(df) - bad_fmt} bad timestamp format')
        print(f'  [{symbol}] FMT: {len(df) - bad_fmt} bad timestamp format')

    status_val = 'OK' if not issues else 'ISSUES'
    bar_range = f'{df["ts"].iloc[0]} ~ {df["ts"].iloc[-1]}'
    print(f'  [{symbol}] {len(df)} bars, {bar_range} -> {status_val}')

    return {
        'symbol': symbol, 'status': status_val, 'bars': len(df),
        'range': bar_range, 'issues': issues
    }


def check_all():
    """检查 alpha_os.db 中所有标的"""
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(f"SELECT DISTINCT symbol FROM {TABLE}")
        symbols = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()

    print(f'\n{"="*60}')
    print(f'  Data Quality Check -- alpha_os.db')
    print(f'  Symbols: {symbols}')
    print(f'{"="*60}')

    results = []
    for sym in symbols:
        results.append(check_symbol(sym))

    ok = sum(1 for r in results if r['status'] == 'OK')
    print(f'\n{ok}/{len(results)} symbols OK')
    return results


# ============================================================
# 3. 自动修复
# ============================================================
def clean_all():
    """清洗 alpha_os.db: 去重 + 排序 + 删除异常行 + 格式统一"""
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(f"SELECT DISTINCT symbol FROM {TABLE}")
        symbols = [r[0] for r in cur.fetchall()]

        print(f'\n{"="*60}')
        print(f'  Data Cleaning -- alpha_os.db')
        print(f'  Symbols: {symbols}')
        print(f'{"="*60}')

        for sym in symbols:
            df = pd.read_sql(
                f"SELECT * FROM {TABLE} WHERE symbol='{sym}' ORDER BY ts", conn
            )
            before = len(df)

            # 去重 (同 ts+symbol 保留最后一条)
            df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
            df = df.drop_duplicates(subset=['ts', 'symbol'], keep='last')

            # 删除零/负价格
            df = df[(df['open'] > 0) & (df['high'] > 0) & (df['low'] > 0) & (df['close'] > 0)]

            # 删除 OHLC 逻辑违反
            df = df[(df['high'] >= df['low']) & (df['high'] >= df['open']) &
                    (df['high'] >= df['close']) & (df['low'] <= df['open']) &
                    (df['low'] <= df['close'])]

            # 排序
            df = df.sort_values('ts').reset_index(drop=True)

            # 时间戳格式统一
            df['ts'] = df['ts'].dt.strftime('%Y-%m-%d %H:%M:%S')

            after = len(df)
            removed = before - after

            # 写回
            conn.execute(f"DELETE FROM {TABLE} WHERE symbol='{sym}'")
            df.to_sql(TABLE, conn, if_exists='append', index=False)
            conn.commit()

            status_val = f'{before} -> {after} (removed {removed})' if removed > 0 else f'{after} (clean)'
            print(f'  [{sym}] {status_val}')

        print(f'\nCleaning complete.')
    finally:
        conn.close()


# ============================================================
# 4. 状态摘要
# ============================================================
def status():
    """打印 alpha_os.db 数据状态摘要"""
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(f"SELECT DISTINCT symbol FROM {TABLE}")
        symbols = [r[0] for r in cur.fetchall()]

        print(f'\n{"="*60}')
        print(f'  alpha_os.db -- ohlcv_1h Status')
        print(f'{"="*60}')
        print(f'  {"Symbol":<10} {"Bars":>8} {"Start":<22} {"End":<22}')
        print(f'  {"-"*10} {"-"*8} {"-"*22} {"-"*22}')

        for sym in symbols:
            cur = conn.execute(
                f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {TABLE} WHERE symbol='{sym}'"
            )
            r = cur.fetchone()
            if r and r[0] > 0:
                print(f'  {sym:<10} {r[0]:>8} {r[1]:<22} {r[2]:<22}')

        cur = conn.execute(f"SELECT COUNT(*) FROM {TABLE}")
        total = cur.fetchone()[0]
        print(f'\n  Total: {total} rows, {len(symbols)} symbols')

        # Freshness
        for sym in symbols:
            cur = conn.execute(
                f"SELECT MAX(ts) FROM {TABLE} WHERE symbol='{sym}'"
            )
            latest = cur.fetchone()[0]
            if latest:
                latest_dt = pd.to_datetime(latest, utc=True)
                age_hours = (datetime.now(timezone.utc) - latest_dt).total_seconds() / 3600
                age_str = f'{age_hours:.1f}h ago'
                stale = ' STALE!' if age_hours > 24 else ''
                print(f'  {sym}: latest={latest} ({age_str}){stale}')

    finally:
        conn.close()


# ============================================================
# 5. 全流程
# ============================================================
def run_all():
    """fetch + check + clean 全流程"""
    print('\n[STEP 1] Fetching data...')
    for sym in SYMBOLS:
        fetch_symbol(sym)

    print('\n[STEP 2] Checking quality...')
    check_all()

    print('\n[STEP 3] Cleaning...')
    clean_all()

    print('\n[STEP 4] Final status...')
    status()


# ============================================================
# CLI
# ============================================================
def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return

    cmd = sys.argv[1].lower()

    if cmd == 'fetch':
        if len(sys.argv) < 3:
            print('Usage: data_cleaner.py fetch SNDK')
            return
        fetch_symbol(sys.argv[2])

    elif cmd == 'check':
        if len(sys.argv) >= 3:
            check_symbol(sys.argv[2])
        else:
            check_all()

    elif cmd == 'clean':
        clean_all()

    elif cmd == 'status':
        status()

    elif cmd == 'all':
        run_all()

    else:
        print(f'Unknown command: {cmd}')
        print(__doc__)


if __name__ == '__main__':
    main()
