import sys
sys.path.insert(0, '/opt/xnlh/quant')
import os
os.environ['OKX_SUB_API_KEY'] = '3644cd26-e05e-4ca4-acd0-66688c56da92'
os.environ['OKX_SUB_SECRET'] = '1D772FE979CD989029618F57C9F13947'
os.environ['OKX_SUB_PASSPHRASE'] = 'Ailassxx.1'

from execution.live_engine import LiveEngine
from execution.config import STRATEGY_CONFIG
import sqlite3

engine = LiveEngine(mode='live', use_websocket=False)

conn = sqlite3.connect('/opt/xnlh/data/orderbook.db', timeout=10)
conn.row_factory = sqlite3.Row
row = conn.execute("SELECT * FROM snapshots WHERE symbol='ETH/USDT:USDT' ORDER BY timestamp DESC LIMIT 1").fetchone()
conn.close()

if row:
    d = dict(row)
    imb = float(d['imbalance'])
    sig = imb < -0.3
    print(f'ETH: imb={imb:.3f} signal={sig}')

    recent = engine.data.get_recent_snapshots('ETH/USDT:USDT', n=450)
    if recent:
        prices = [float(r['last_price']) for r in recent[-450:]]
        high = max(prices)
        low = min(prices)
        current = prices[-1]
        range_15m = (high - low) / current if current > 0 else 0
        ranges = []
        for i in range(min(450, len(prices)), len(prices)):
            h = max(prices[i-min(450, i):i])
            l = min(prices[i-min(450, i):i])
            ranges.append((h - l) / prices[i] if prices[i] > 0 else 0)
        vol_median = sorted(ranges)[len(ranges)//2] if ranges else 0
        regime = 'high_vol' if range_15m > vol_median * 2 else 'normal'
        print(f'Regime: {regime} (range={range_15m:.4f}, median={vol_median:.4f})')

        balance = engine.exec.get_balance() if engine.exec else 0
        pos_pct = STRATEGY_CONFIG['pos_pct']
        leverage = STRATEGY_CONFIG['leverage']
        margin = balance * pos_pct
        notional = margin * leverage
        amount = notional / float(d['last_price'])
        print(f'Balance: {balance}U, margin: {margin}U, notional: {notional}U, amount: {amount:.6f}')

        if engine.exec:
            market = engine.exec.trader.get_market_info('ETH/USDT:USDT')
            if market:
                min_amt = market.get('limits', {}).get('amount', {}).get('min', 0)
                print(f'Min amount: {min_amt}, can trade: {amount >= min_amt}')
else:
    print('No ETH data')
