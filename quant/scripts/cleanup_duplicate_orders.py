"""
清理 币安上重复提交的 HYPE 止盈�?(修复�?
"""
import sys
import os
import sqlite3
from dotenv import load_dotenv

load_dotenv('/opt/xnlh/.env')
sys.path.insert(0, '/opt/xnlh')

from trading.exchange import ExchangeAdapter

def cleanup():
    api_key = os.environ.get('BINANCE_API_KEY', '')
    api_secret = os.environ.get('BINANCE_API_SECRET', '')
    ex = ExchangeAdapter(api_key=api_key, api_secret=api_secret, testnet=False)

    print("=== 1. 查询 HYPE 所有未成交挂单 ===")
    orders = ex.fetch_open_orders('HYPE')
    print(f"当前 HYPE 开仓挂单数�? {len(orders)}")
    for o in orders:
        print(f"Order ID: {o['id']}, Type: {o['type']}, Side: {o['side']}, Price: {o.get('price')}")

    limit_sells = [o for o in orders if o['side'] == 'sell' and o['type'] == 'limit']
    if len(limit_sells) > 1:
        print(f"\n发现 {len(limit_sells)} 个重复的止盈单，保留最新的一个，撤销旧单...")
        limit_sells_sorted = sorted(limit_sells, key=lambda x: str(x['id']))
        to_cancel = limit_sells_sorted[:-1]
        keep = limit_sells_sorted[-1]
        print(f"保留最新单: {keep['id']}")
        ccxt_sym = ex._ccxt_symbol('HYPE')
        for o in to_cancel:
            print(f"正在撤销旧止盈单: {o['id']}...")
            try:
                ex.exchange.cancel_order(o['id'], ccxt_sym)
                print(f"成功撤销 {o['id']}")
            except Exception as e:
                print(f"撤销 {o['id']} 失败: {e}")
        
        conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
        c = conn.cursor()
        c.execute("UPDATE active_stop_orders SET order_id = ? WHERE symbol = 'HYPE' AND order_type = 'tp';", (str(keep['id']),))
        conn.commit()
        conn.close()
        print("数据�?active_stop_orders 已同步更新！")
    else:
        print("无重复止盈单需要清理�?)

if __name__ == '__main__':
    cleanup()

