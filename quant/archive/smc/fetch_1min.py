"""
获取 BTC 1分钟K线数据

数据源：OKX API
时间范围：最近 30 天
"""

import requests
import duckdb
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

DB_PATH = Path(r'D:\lianghua\data_hub\market_data.duckdb')


def fetch_1min_candles(inst_id='BTC-USDT-SWAP'):
    """获取全部1分钟K线数据"""
    url = 'https://www.okx.com/api/v5/market/history-candles'

    all_candles = []
    after = None

    print(f'获取 {inst_id} 全部1分钟数据')
    print()

    batch = 0
    while True:
        params = {
            'instId': inst_id,
            'bar': '1m',
            'limit': '300',
        }
        if after:
            params['after'] = str(after)

        try:
            r = requests.get(url, params=params, timeout=15)
            data = r.json()

            if data['code'] != '0':
                print(f'API Error: {data}')
                break

            candles = data['data']
            if not candles:
                break

            all_candles.extend(candles)
            batch += 1

            # 检查数据
            oldest_ts = int(candles[-1][0])
            oldest_dt = datetime.fromtimestamp(oldest_ts / 1000, tz=timezone.utc)

            print(f'Batch {batch}: {len(candles)} candles, oldest: {oldest_dt.strftime("%Y-%m-%d %H:%M")}')

            # 下一批
            after = oldest_ts
            time.sleep(0.2)  # 限流

        except Exception as e:
            print(f'Error: {e}')
            break

    return all_candles


def save_to_db(candles, inst_id='BTC-USDT-SWAP'):
    """保存到数据库"""
    db = duckdb.connect(str(DB_PATH))

    count = 0
    for c in candles:
        ts = datetime.fromtimestamp(int(c[0]) / 1000)
        db.execute('''
            INSERT OR REPLACE INTO klines (inst_id, bar, ts, open, high, low, close, vol)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', [inst_id, '1m', ts, float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])])
        count += 1

    db.close()
    return count


def main():
    # 获取数据
    candles = fetch_1min_candles('BTC-USDT-SWAP')
    print(f'\n获取 {len(candles)} 根K线')

    # 保存到数据库
    count = save_to_db(candles)
    print(f'保存 {count} 条记录')

    # 验证
    db = duckdb.connect(str(DB_PATH), read_only=True)
    r = db.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1m'").fetchone()
    print(f'\n数据库验证:')
    print(f'  总数: {r[0]}')
    print(f'  最早: {r[1]}')
    print(f'  最新: {r[2]}')
    db.close()


if __name__ == '__main__':
    main()
