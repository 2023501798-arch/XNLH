import sqlite3, os, sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
sys.path.insert(0, 'quant')
from trading.health import AlphaHealthCenter

def main():
    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'quant/trading/trading_log.db'
    h = AlphaHealthCenter(db_path=db_path)
    res = h.check_signal_frequency()
    print("Signal Frequency Check Result:")
    print(res)

if __name__ == '__main__':
    main()
