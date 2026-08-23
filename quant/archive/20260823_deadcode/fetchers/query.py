"""
数据查询工具

返回 DataFrame，列名与 factor_library 对齐:
  ts (DatetimeIndex), open, high, low, close, vol

用法:
    from query import load
    df = load('BTC-USDT-SWAP', '4H')
    df = load('ETH-USDT-SWAP', '1H', start='2025-01-01')
"""

import duckdb
import pandas as pd
from pathlib import Path

# 数据库位置: 优先 config, 否则环境变量, 否则本地
try:
    from config.settings import DB_MARKET_DATA
    DB_PATH = DB_MARKET_DATA
except ImportError:
    _xnlh_data = Path(r'D:\XNLH\data\market_data.duckdb')
    _local_db = Path(__file__).parent / 'market_data.duckdb'
    _data_hub_db = Path(r'D:\lianghua\data_hub\market_data.duckdb')
    _xnlh_db = Path(r'D:\XNLH\quant_data.duckdb')
    DB_PATH = _xnlh_data if _xnlh_data.exists() else (_local_db if _local_db.exists() else (_data_hub_db if _data_hub_db.exists() else _xnlh_db))


def _detect_schema(db) -> str:
    """检测数据库 schema: 'hub' (ts/vol) 或 'xnlh' (timestamp/volume)"""
    cols = [r[0] for r in db.execute("DESCRIBE klines").fetchall()]
    if 'ts' in cols:
        return 'hub'
    return 'xnlh'


def _detect_bar(db, inst_id: str, bar: str) -> str:
    """检测 bar 格式 (hub: '1D' vs xnlh: '1Dutc')"""
    sample = db.execute(
        "SELECT DISTINCT bar FROM klines WHERE inst_id = ? LIMIT 20", [inst_id]
    ).fetchall()
    bars = [r[0] for r in sample]
    if bar in bars:
        return bar
    # 尝试 utc 后缀
    utc_bar = bar + 'utc'
    if utc_bar in bars:
        return utc_bar
    return bar


def load(inst_id: str, bar: str, start=None, end=None) -> pd.DataFrame:
    """
    加载K线数据

    Args:
        inst_id: 'BTC-USDT-SWAP' 或 'BTC'
        bar: '1H' / '4H' / '1D'
        start: 起始时间 (str 或 datetime), 可选
        end: 结束时间 (str 或 datetime), 可选

    Returns:
        DataFrame with DatetimeIndex, columns: open, high, low, close, vol
    """
    # 简写映射
    alias = {
        'BTC': 'BTC-USDT-SWAP', 'ETH': 'ETH-USDT-SWAP',
        'XAU': 'XAU-USDT-SWAP', 'XAG': 'XAG-USDT-SWAP',
        'CL': 'CL-USDT-SWAP', 'BZ': 'BZ-USDT-SWAP',
        'SPY': 'SPY-USDT-SWAP', 'QQQ': 'QQQ-USDT-SWAP',
        'NVDA': 'NVDA-USDT-SWAP', 'TSLA': 'TSLA-USDT-SWAP',
        'AMD': 'AMD-USDT-SWAP', 'INTC': 'INTC-USDT-SWAP',
        'COIN': 'COIN-USDT-SWAP', 'MSTR': 'MSTR-USDT-SWAP',
        # 新增
        'AAPL': 'AAPL-USDT-SWAP', 'MSFT': 'MSFT-USDT-SWAP',
        'GOOGL': 'GOOGL-USDT-SWAP', 'META': 'META-USDT-SWAP',
        'AMZN': 'AMZN-USDT-SWAP', 'AVGO': 'AVGO-USDT-SWAP',
        'TSM': 'TSM-USDT-SWAP', 'PLTR': 'PLTR-USDT-SWAP',
        'SHOP': 'SHOP-USDT-SWAP', 'XLE': 'XLE-USDT-SWAP',
        'DXY': 'DXY-USDT-SWAP', 'US10Y': 'US10Y-USDT-SWAP',
    }
    inst_id = alias.get(inst_id.upper(), inst_id)

    db = duckdb.connect(str(DB_PATH), read_only=True)

    # 自动检测 schema 和 bar 格式
    schema = _detect_schema(db)
    actual_bar = _detect_bar(db, inst_id, bar)

    if schema == 'hub':
        ts_col, vol_col = 'ts', 'vol'
    else:
        ts_col, vol_col = 'timestamp', 'volume'

    query = f"SELECT {ts_col}, open, high, low, close, {vol_col} FROM klines WHERE inst_id = ? AND bar = ?"
    params = [inst_id, actual_bar]

    if start:
        query += f" AND {ts_col} >= ?"
        params.append(start)
    if end:
        query += f" AND {ts_col} <= ?"
        params.append(end)

    query += f" ORDER BY {ts_col}"

    df = db.execute(query, params).fetchdf()
    db.close()

    if df.empty:
        return df

    # 统一列名
    df = df.rename(columns={ts_col: 'ts', vol_col: 'vol'})
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    df = df[~df.index.duplicated(keep='first')]

    return df


def coverage() -> pd.DataFrame:
    """返回数据覆盖矩阵"""
    db = duckdb.connect(str(DB_PATH), read_only=True)
    schema = _detect_schema(db)
    ts_col = 'ts' if schema == 'hub' else 'timestamp'
    df = db.execute(f"""
        SELECT inst_id, bar, COUNT(*) as count,
               MIN({ts_col}) as earliest, MAX({ts_col}) as latest
        FROM klines
        GROUP BY inst_id, bar
        ORDER BY inst_id, bar
    """).fetchdf()
    db.close()
    return df


def latest_ts(inst_id: str, bar: str):
    """获取最新时间戳"""
    alias = {'BTC': 'BTC-USDT-SWAP', 'ETH': 'ETH-USDT-SWAP'}
    inst_id = alias.get(inst_id.upper(), inst_id)

    db = duckdb.connect(str(DB_PATH), read_only=True)
    result = db.execute(
        "SELECT MAX(ts) FROM klines WHERE inst_id = ? AND bar = ?",
        [inst_id, bar]
    ).fetchone()
    db.close()
    return result[0] if result else None


if __name__ == '__main__':
    print("=== 数据覆盖 ===")
    print(coverage().to_string(index=False))
    print()

    for inst in ['BTC', 'ETH']:
        for bar in ['1H', '4H', '1D']:
            df = load(inst, bar)
            if not df.empty:
                print(f"{inst} {bar}: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
            else:
                print(f"{inst} {bar}: (无数据)")
