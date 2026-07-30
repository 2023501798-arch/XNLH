"""
Shadow Trading: FOMO Continuation (BTC 动量延续)

每 1 小时检查:
  BTC 1h 涨 >1.5% + 成交量 >1σ → 做多信号, 持有 24h

记录到数据库，不下单。

用法:
    python shadow/fomo_shadow.py              # 单次检查
    python shadow/fomo_shadow.py --loop       # 循环 (每 1h)
    python shadow/fomo_shadow.py --remote     # 从 OKX 拉数据
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

LOG_DIR = Path('D:/XNLH/quant/logs')
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / 'fomo_shadow.log'),
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger('fomo_shadow')

THRESHOLD = 0.015    # 涨 >1.5%
VOL_THRESH = 1.0     # 成交量 >1σ
HOLD_HOURS = 24
SYMBOL = 'BTC-USDT-SWAP'


def fetch_remote(limit=200):
    """从 OKX 拉取 1H 数据"""
    import ccxt
    ex = ccxt.okx({
        'enableRateLimit': True,
        'proxies': {'http': 'http://127.0.0.1:7892', 'https': 'http://127.0.0.1:7892'},
    })
    ohlcv = ex.fetch_ohlcv('BTC/USDT:USDT', '1h', limit=limit)
    import pandas as pd
    df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'vol'])
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
    df = df.set_index('timestamp')
    return df


def fetch_local():
    """从 DuckDB 加载"""
    from query import load
    return load('BTC', '4H')


def check_signal(df):
    """检查 FOMO continuation 信号"""
    import pandas as pd
    import numpy as np

    close = df['close']
    volume = df['vol']
    ret = close.pct_change()
    vol_z = (volume - volume.rolling(100).mean()) / (volume.rolling(100).std() + 1e-10)

    current_ret = ret.iloc[-1]
    current_vol_z = vol_z.iloc[-1]
    current_price = close.iloc[-1]
    current_time = df.index[-1]

    result = {
        'time': str(current_time),
        'price': current_price,
        'ret_1h': current_ret,
        'vol_z': current_vol_z,
        'signal': 'FLAT',
        'threshold': THRESHOLD,
        'vol_threshold': VOL_THRESH,
    }

    if not np.isnan(current_ret) and not np.isnan(current_vol_z):
        if current_ret > THRESHOLD and current_vol_z > VOL_THRESH:
            result['signal'] = 'LONG'
            result['reason'] = f'ret_1h={current_ret*100:.2f}% > {THRESHOLD*100:.0f}%, vol_z={current_vol_z:.2f} > {VOL_THRESH:.0f}'
            result['hold_until'] = str(current_time + timedelta(hours=HOLD_HOURS))
        else:
            result['reason'] = f'ret_1h={current_ret*100:.2f}%, vol_z={current_vol_z:.2f}'
    else:
        result['reason'] = 'insufficient data'

    return result


def record_to_db(result):
    """记录到数据库"""
    try:
        from db import TradeDB
        db = TradeDB()
        db.record_signal(
            strategy='BTC_FOMO_Continuation',
            time=result['time'],
            direction=result['signal'],
            price_at_signal=result['price'],
            reason=result['reason'],
            source='shadow',
            symbol=SYMBOL,
        )
        logger.info(f'Signal recorded: {result["signal"]}')
    except Exception as e:
        logger.error(f'DB record failed: {e}')


def format_report(result):
    """格式化报告"""
    lines = [
        '=' * 50,
        '  FOMO Continuation Shadow',
        '=' * 50,
        f'  Time: {result["time"]}',
        f'  BTC Price: ${result["price"]:,.2f}',
        f'  ret_1h: {result["ret_1h"]*100:.2f}%',
        f'  Vol Z-Score: {result["vol_z"]:.2f}',
        f'  Threshold: ret>{THRESHOLD*100:.1f}%, vol>{VOL_THRESH:.0f}',
        '',
        f'  Signal: {result["signal"]}',
        f'  Reason: {result["reason"]}',
    ]
    if result['signal'] == 'LONG':
        lines.append(f'  Hold Until: {result.get("hold_until", "N/A")}')
    lines.append('=' * 50)
    return '\n'.join(lines)


def run_once(use_remote=True):
    """运行一次检查"""
    logger.info('Checking FOMO Continuation signal...')

    df = fetch_remote() if use_remote else fetch_local()
    if df is None or len(df) < 100:
        logger.error('No data')
        return None

    result = check_signal(df)
    report = format_report(result)
    print(report)

    record_to_db(result)
    logger.info(f'Signal: {result["signal"]}, ret_1h={result["ret_1h"]*100:.2f}%')

    return result


def next_1h_boundary():
    """计算下一个 1H K 线收盘时间"""
    now = datetime.utcnow()
    next_h = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return next_h


def run_loop(use_remote=True):
    """循环运行，每 1H 检查一次"""
    logger.info('Starting FOMO shadow loop...')
    while True:
        try:
            run_once(use_remote=use_remote)
        except Exception as e:
            logger.error(f'Error: {e}')

        next_time = next_1h_boundary() + timedelta(minutes=2)
        wait = (next_time - datetime.utcnow()).total_seconds()
        if wait > 0:
            logger.info(f'Next check at {next_time.strftime("%H:%M")} UTC (wait {wait/60:.0f} min)')
            time.sleep(wait)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='FOMO Continuation Shadow')
    parser.add_argument('--loop', action='store_true', help='Run in loop mode (every 1h)')
    parser.add_argument('--remote', action='store_true', help='Fetch data from OKX')
    args = parser.parse_args()

    if args.loop:
        run_loop(use_remote=args.remote)
    else:
        run_once(use_remote=args.remote)


if __name__ == '__main__':
    main()
