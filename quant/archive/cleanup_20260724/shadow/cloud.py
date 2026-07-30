"""
Shadow Trader v2 — BTCTrendStrategy 集成

链路: OKX 行情 → BTCTrendStrategy → Signal → 报告
模式: SHADOW（只读，不下单）

本地运行: 从 DuckDB 加载数据
服务器运行: 从 OKX REST API 获取实时数据
"""

import sys

import json
import logging
import os
from datetime import datetime
from pathlib import Path

# 路径设置
quant_dir = Path(__file__).parent.parent.resolve()
if str(quant_dir) not in sys.path:
    sys.path.insert(0, str(quant_dir))

data_dir = quant_dir / 'data'
if str(data_dir) not in sys.path:
    sys.path.insert(0, str(data_dir))

import pandas as pd
import numpy as np

from strategies.btc_trend import BTCTrendStrategy
from shadow.config import MODE, STRATEGY_CONFIG, LOG_DIR, REPORT_DIR

# 日志
LOG_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / 'shadow.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('shadow')


def fetch_okx_klines(symbol='BTC-USDT-SWAP', bar='4H', limit=300):
    """从 OKX REST API 获取 K 线数据"""
    import requests

    url = 'https://www.okx.com/api/v5/market/candles'
    params = {
        'instId': symbol,
        'bar': bar,
        'limit': str(limit),
    }

    try:
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()

        if data.get('code') != '0':
            logger.error(f"OKX API error: {data.get('msg', 'unknown')}")
            return None

        rows = []
        for candle in data['data']:
            # OKX 返回: [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]
            rows.append({
                'timestamp': pd.to_datetime(int(candle[0]), unit='ms'),
                'open': float(candle[1]),
                'high': float(candle[2]),
                'low': float(candle[3]),
                'close': float(candle[4]),
                'vol': float(candle[5]),
            })

        df = pd.DataFrame(rows)
        df = df.sort_values('timestamp').reset_index(drop=True)
        df.set_index('timestamp', inplace=True)
        return df

    except Exception as e:
        logger.error(f"Failed to fetch OKX data: {e}")
        return None


def load_local_data(symbol='BTC-USDT-SWAP', bar='4H'):
    """从本地 DuckDB 加载数据（开发/测试用）"""
    try:
        from query import load
        df = load(symbol, bar)
        return df
    except Exception as e:
        logger.error(f"Failed to load local data: {e}")
        return None


class ShadowTrader:
    def __init__(self, use_remote=False):
        self.mode = MODE
        self.strategy = BTCTrendStrategy()
        self.use_remote = use_remote
        self.trader = None

        # 尝试连接 OKX（用于读取账户状态）
        if use_remote:
            self._init_okx()

    def _init_okx(self):
        """初始化 OKX 连接（只读）"""
        try:
            from shadow.config import OKX_CONFIG
            api_key = OKX_CONFIG['api_key']
            if not api_key:
                logger.warning("No OKX API key, account info disabled")
                return

            from execution.ccxt_trader import create_okx_trader
            self.trader = create_okx_trader(
                api_key=api_key,
                secret=OKX_CONFIG['secret_key'],
                passphrase=OKX_CONFIG['passphrase'],
                proxy='http://127.0.0.1:7892',
            )
            logger.info('OKX connected (ccxt)')
        except Exception as e:
            logger.error(f'OKX init failed: {e}')

    def get_account_info(self):
        """获取账户信息"""
        if not self.trader:
            return {'equity': 0, 'available': 0, 'frozen': 0}
        try:
            balance = self.trader.get_balance('USDT')
            return {
                'equity': balance.equity,
                'available': balance.available,
                'frozen': balance.frozen,
            }
        except Exception as e:
            logger.error(f'Balance failed: {e}')
            return {'equity': 0, 'available': 0, 'frozen': 0}

    def fetch_data(self):
        """获取 K 线数据"""
        symbol = STRATEGY_CONFIG['symbol']
        bar = STRATEGY_CONFIG['bar']
        limit = STRATEGY_CONFIG['warmup_bars']

        if self.use_remote and self.trader:
            # 使用 ccxt 获取数据
            try:
                ccxt_symbol = symbol.replace('-SWAP', '/USDT:USDT')
                timeframe = bar.lower()
                df = self.trader.get_ohlcv(ccxt_symbol, timeframe, limit)
                if not df.empty:
                    return df
            except Exception as e:
                logger.error(f'ccxt fetch failed: {e}')

            # 回退到自定义函数
            return fetch_okx_klines(symbol, bar, limit)
        else:
            return load_local_data(symbol, bar)

    def generate_signal(self, df):
        """运行策略生成信号"""
        if df is None or len(df) < self.strategy.warmup_bars():
            logger.warning(f"Insufficient data: {len(df) if df is not None else 0} bars")
            return None

        signal = self.strategy.generate(df)
        return signal

    def generate_report(self, signal, df):
        """生成 shadow 报告"""
        now = datetime.now()
        current_price = df['close'].iloc[-1] if df is not None and len(df) > 0 else 0

        report = {
            'timestamp': now.isoformat(),
            'mode': self.mode,
            'symbol': STRATEGY_CONFIG['symbol'],
            'current_price': current_price,
        }

        # 策略信号
        if signal is not None:
            report['signal'] = {
                'direction': signal.direction.name,
                'reason': signal.reason,
                'confidence': signal.confidence,
                'stop_loss': signal.stop_loss,
                'take_profit': signal.take_profit,
            }
        else:
            report['signal'] = {
                'direction': 'FLAT',
                'reason': 'No signal (warmup or no entry condition)',
                'confidence': 0.0,
                'stop_loss': 0.0,
                'take_profit': 0.0,
            }

        # 账户信息（如果可用）
        account = self.get_account_info()
        report['account'] = account

        return report

    def format_report(self, r):
        """格式化报告"""
        lines = []
        lines.append('=' * 50)
        lines.append('  BTCTrend Shadow Report')
        lines.append('=' * 50)
        lines.append(f"Time: {r['timestamp']}")
        lines.append(f"Mode: {r['mode']}")
        lines.append(f"Symbol: {r['symbol']}")
        lines.append('')
        lines.append(f"BTC Price: ${r['current_price']:,.2f}")
        lines.append('')

        sig = r.get('signal', {})
        lines.append(f"Signal: {sig.get('direction', 'UNKNOWN')}")
        lines.append(f"Reason: {sig.get('reason', '')}")
        if sig.get('stop_loss', 0) > 0:
            lines.append(f"Stop Loss: ${sig['stop_loss']:,.2f}")
        if sig.get('take_profit', 0) > 0:
            lines.append(f"Take Profit: ${sig['take_profit']:,.2f}")
        lines.append('')

        acc = r.get('account', {})
        if acc.get('equity', 0) > 0:
            lines.append(f"Account Equity: ${acc['equity']:,.2f}")
            lines.append(f"Available: ${acc['available']:,.2f}")
            lines.append('')

        lines.append('=' * 50)
        return '\n'.join(lines)

    def save_report(self, report):
        """保存报告到文件"""
        date_str = datetime.now().strftime('%Y%m%d_%H%M%S')

        # JSON 格式
        json_path = REPORT_DIR / f'shadow_{date_str}.json'
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, default=str)

        # 文本格式
        txt_path = REPORT_DIR / f'shadow_{date_str}.txt'
        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write(self.format_report(report))

        logger.info(f'Report saved: {json_path}')

    def run(self):
        """运行一次 shadow 检查"""
        logger.info(f'Running in {self.mode} mode')

        # 获取数据
        df = self.fetch_data()
        if df is None:
            logger.error('No data available')
            return

        logger.info(f'Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

        # 生成信号
        signal = self.generate_signal(df)

        # 生成报告
        report = self.generate_report(signal, df)

        # 输出
        print(self.format_report(report))
        self.save_report(report)

        logger.info(f'Signal: {report["signal"]["direction"]}')
        logger.info('Shadow check complete')


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Shadow Trader v2')
    parser.add_argument('--remote', action='store_true', help='Use OKX API for live data')
    args = parser.parse_args()

    trader = ShadowTrader(use_remote=args.remote)
    trader.run()


if __name__ == '__main__':
    main()
