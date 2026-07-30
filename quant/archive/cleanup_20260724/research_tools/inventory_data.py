"""
全面盘点本地数据 — 分清币安/OKX/其他来源
"""
import sqlite3
import os

DB_DIR = 'D:/XNLH/data'

def check_sqlite(db_name):
    """检查SQLite数据库"""
    path = os.path.join(DB_DIR, db_name)
    if not os.path.exists(path):
        return None

    result = {'db': db_name, 'size_mb': os.path.getsize(path) / 1024 / 1024, 'tables': []}

    try:
        con = sqlite3.connect(path)
        tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()

        for t in tables:
            table_name = t[0]
            try:
                cols = [c[1] for c in con.execute(f"PRAGMA table_info({table_name})").fetchall()]
                count = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]

                # 检查时间范围
                time_range = None
                if 'ts' in cols:
                    time_range = con.execute(f"SELECT MIN(ts), MAX(ts) FROM {table_name}").fetchone()
                elif 'timestamp' in cols:
                    time_range = con.execute(f"SELECT MIN(timestamp), MAX(timestamp) FROM {table_name}").fetchone()

                # 检查symbol/distinct values
                symbols = []
                if 'symbol' in cols:
                    symbols = [s[0] for s in con.execute(f"SELECT DISTINCT symbol FROM {table_name} LIMIT 20").fetchall()]
                elif 'inst_id' in cols:
                    symbols = [s[0] for s in con.execute(f"SELECT DISTINCT inst_id FROM {table_name} LIMIT 20").fetchall()]

                # 检查时间框架
                timeframes = []
                if 'bar' in cols:
                    timeframes = [t[0] for t in con.execute(f"SELECT DISTINCT bar FROM {table_name} LIMIT 10").fetchall()]
                elif 'interval' in cols:
                    timeframes = [t[0] for t in con.execute(f"SELECT DISTINCT interval FROM {table_name} LIMIT 10").fetchall()]

                result['tables'].append({
                    'name': table_name,
                    'rows': count,
                    'columns': cols[:10],
                    'symbols': symbols,
                    'timeframes': timeframes,
                    'time_range': time_range,
                })
            except Exception as e:
                result['tables'].append({'name': table_name, 'error': str(e)})

        con.close()
    except Exception as e:
        result['error'] = str(e)

    return result


def main():
    print('='*90)
    print('LOCAL DATA INVENTORY')
    print('='*90)

    # 列出所有db文件
    db_files = [f for f in os.listdir(DB_DIR) if f.endswith('.db') or f.endswith('.duckdb')]

    # 分类
    binance_dbs = []
    okx_dbs = []
    other_dbs = []

    for db_name in sorted(db_files):
        result = check_sqlite(db_name)
        if result:
            # 根据内容判断来源
            is_binance = 'binance' in db_name.lower()
            is_okx = 'okx' in db_name.lower()

            # 检查内容
            for t in result.get('tables', []):
                for s in t.get('symbols', []):
                    if 'BINANCE' in str(s).upper():
                        is_binance = True
                    if 'OKX' in str(s).upper():
                        is_okx = True

            if is_binance:
                binance_dbs.append(result)
            elif is_okx:
                okx_dbs.append(result)
            else:
                other_dbs.append(result)

    # 打印币安数据
    print('\n' + '#'*90)
    print('# BINANCE DATA')
    print('#'*90)
    for db in binance_dbs:
        print_db(db)

    # 打印OKX数据
    print('\n' + '#'*90)
    print('# OKX DATA')
    print('#'*90)
    for db in okx_dbs:
        print_db(db)

    # 打印其他数据
    print('\n' + '#'*90)
    print('# OTHER / MIXED DATA')
    print('#'*90)
    for db in other_dbs:
        print_db(db)


def print_db(db):
    """打印数据库信息"""
    print(f'\n--- {db["db"]} ({db["size_mb"]:.1f} MB) ---')
    if 'error' in db:
        print(f'  ERROR: {db["error"]}')
        return

    for t in db.get('tables', []):
        if 'error' in t:
            print(f'  {t["name"]}: ERROR - {t["error"]}')
            continue

        print(f'\n  {t["name"]}: {t["rows"]:,} rows')
        print(f'    columns: {t["columns"]}')
        if t.get('symbols'):
            print(f'    symbols: {t["symbols"]}')
        if t.get('timeframes'):
            print(f'    timeframes: {t["timeframes"]}')
        if t.get('time_range') and t['time_range'][0]:
            print(f'    time range: {t["time_range"][0]} ~ {t["time_range"][1]}')


if __name__ == '__main__':
    main()
