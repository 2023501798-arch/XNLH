import sys
sys.path.insert(0, '/opt/xnlh')
import os
import sqlite3
import pandas as pd
from dotenv import load_dotenv

load_dotenv('/opt/xnlh/.env')

from trading.exchange import ExchangeAdapter

def check_report():
    print("======================================================================================")
    print("                 【XNLH 7月27日 每日对账与系统日志检查报告】")
    print("======================================================================================")

    # 1. 查币安实时账户与持仓
    api_key = os.getenv('BINANCE_API_KEY')
    api_secret = os.getenv('BINANCE_API_SECRET')
    
    try:
        ex = ExchangeAdapter(api_key=api_key, api_secret=api_secret, testnet=False)
        bal = ex.get_balance()
        margin = bal.get('margin', 0) if bal else 0
        positions = ex.get_positions()
        
        print(f"\n>>> 【一、 币安合约账户实时状态】:")
        print(f"  - 合约账户总权益 : {margin:.4f} USDT")
        print(f"  - 基准起点本金   : 536.4400 USDT (7月25日确立)")
        pnl_delta = margin - 536.44
        pct_delta = (pnl_delta / 536.44) * 100
        print(f"  - 真实净收益/浮动 : {pnl_delta:+.4f} USDT ({pct_delta:+.2f}%)")
        print(f"  - 当前活动持仓数量 : {len(positions) if positions else 0} 笔")
        if positions:
            for sym, pos in positions.items():
                print(f"    * [{sym}] {pos.get('side').upper()} | 数量: {pos.get('quantity')} | 成本价: {pos.get('entry_price')} | 未实现盈亏: {pos.get('unrealized_pnl'):+.4f} USDT")
    except Exception as e:
        print(f"  [ERROR] 获取币安账户失败: {e}")

    # 2. 查数据库交易记录
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    print("\n>>> 【二、 最新成交平仓记录 (最近 5 笔)】:")
    df_trades = pd.read_sql('SELECT rowid, trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason, ts, signal_period FROM trades ORDER BY rowid DESC LIMIT 5', conn)
    print(df_trades.to_string())

    print("\n>>> 【三、 最新信号评估记录 (最近 6 笔)】:")
    df_signals = pd.read_sql('SELECT ts, symbol, direction, score, reason FROM signals ORDER BY rowid DESC LIMIT 6', conn)
    print(df_signals.to_string())

    conn.close()

if __name__ == '__main__':
    check_report()
