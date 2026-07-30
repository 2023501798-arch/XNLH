"""
Shadow Trading: BTC ret_6h Mean Reversion

每 4 小时检查一次:
  ret_6h < -3% → 做多信号, 持有 20h (5 bars)

记录到数据库，不下单。

用法:
    cd D:/XNLH/quant
    python shadow/ret6h_shadow.py              # 单次检查
    python shadow/ret6h_shadow.py --loop       # 循环 (每 4h)
    python shadow/ret6h_shadow.py --remote     # 从 OKX 拉数据
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import argparse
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
        logging.FileHandler(LOG_DIR / 'ret6h_shadow.log'),
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger('ret6h_shadow')

# 配置
THRESHOLD = -0.03    # ret_6h < -3%
HOLD_BARS = 5        # 20h = 5 bars of 4H
SYMBOL = 'BTC-USDT-SWAP'


def fetch_remote(limit=300):
    """从 OKX 拉取 4H 数据"""
    import ccxt
    ex = ccxt.okx({
        'enableRateLimit': True,
        'proxies': {'http': 'http://127.0.0.1:7892', 'https': 'http://127.0.0.1:7892'},
    })
    ohlcv = ex.fetch_ohlcv('BTC/USDT:USDT', '4h', limit=limit)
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
    """检查 ret_6h 信号"""
    close = df['close']
    ret_6h = close.pct_change(6)
    current_ret = ret_6h.iloc[-1]
    current_price = close.iloc[-1]
    current_time = df.index[-1]

    result = {
        'time': str(current_time),
        'price': current_price,
        'ret_6h': current_ret,
        'signal': 'FLAT',
        'threshold': THRESHOLD,
    }

    if current_ret < THRESHOLD:
        result['signal'] = 'LONG'
        result['reason'] = f'ret_6h={current_ret*100:.2f}% < {THRESHOLD*100:.0f}%'
        result['hold_until'] = str(current_time + timedelta(hours=20))
    else:
        result['reason'] = f'ret_6h={current_ret*100:.2f}% >= {THRESHOLD*100:.0f}%'

    return result


def record_to_db(result):
    """记录到数据库"""
    try:
        from db import TradeDB
        db = TradeDB()
        db.record_signal(
            strategy='BTC_ret6h_MR',
            time=result['time'],
            direction=result['signal'],
            price_at_signal=result['price'],
            reason=result['reason'],
            source='shadow',
            symbol=SYMBOL,
        )
        logger.info(f'Signal recorded to DB: {result["signal"]}')
    except Exception as e:
        logger.error(f'DB record failed: {e}')


def format_report(result):
    """格式化报告"""
    lines = [
        '=' * 50,
        '  BTC ret_6h Mean Reversion Shadow',
        '=' * 50,
        f'  Time: {result["time"]}',
        f'  BTC Price: ${result["price"]:,.2f}',
        f'  ret_6h: {result["ret_6h"]*100:.2f}%',
        f'  Threshold: {result["threshold"]*100:.0f}%',
        '',
        f'  Signal: {result["signal"]}',
        f'  Reason: {result["reason"]}',
    ]
    if result['signal'] == 'LONG':
        lines.append(f'  Hold Until: {result.get("hold_until", "N/A")}')
    lines.append('=' * 50)
    return '\n'.join(lines)


def run_once(use_remote=False):
    """运行一次检查"""
    logger.info('Checking BTC ret_6h signal...')

    df = fetch_remote() if use_remote else fetch_local()
    if df is None or len(df) < 10:
        logger.error('No data')
        return None

    result = check_signal(df)
    report = format_report(result)
    print(report)

    record_to_db(result)
    logger.info(f'Signal: {result["signal"]}, ret_6h={result["ret_6h"]*100:.2f}%')

    return result


def next_4h_boundary():
    """计算下一个 4H K 线收盘时间"""
    now = datetime.utcnow()
    hour = now.hour
    next_h = (hour // 4 + 1) * 4
    if next_h >= 24:
        next_day = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return next_day
    return now.replace(hour=next_h, minute=0, second=0, microsecond=0)


def run_loop(use_remote=False):
    """循环运行，每 4H 检查一次"""
    logger.info('Starting ret_6h shadow loop...')
    while True:
        try:
            run_once(use_remote=use_remote)
        except Exception as e:
            logger.error(f'Error: {e}')

        next_time = next_4h_boundary() + timedelta(minutes=2)
        wait = (next_time - datetime.utcnow()).total_seconds()
        if wait > 0:
            logger.info(f'Next check at {next_time.strftime("%H:%M")} UTC (wait {wait/60:.0f} min)')
            time.sleep(wait)


def main():
    parser = argparse.ArgumentParser(description='BTC ret_6h Shadow')
    parser.add_argument('--loop', action='store_true', help='Run in loop mode (every 4h)')
    parser.add_argument('--remote', action='store_true', help='Fetch data from OKX')
    args = parser.parse_args()

    if args.loop:
        run_loop(use_remote=args.remote)
    else:
        run_once(use_remote=args.remote)


if __name__ == '__main__':
    main()
