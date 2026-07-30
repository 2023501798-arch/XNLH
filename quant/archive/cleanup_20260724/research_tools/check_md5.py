"""比较本地和服务器文件的MD5"""
import hashlib

files = [
    'D:/XNLH/quant/trading/engine.py',
    'D:/XNLH/quant/trading/exchange.py',
    'D:/XNLH/quant/trading/risk.py',
    'D:/XNLH/quant/trading/alpha_engine.py',
    'D:/XNLH/quant/trading/drawdown_monitor.py',
    'D:/XNLH/quant/trading/monitor.py',
    'D:/XNLH/quant/trading/order_manager.py',
]

for f in files:
    with open(f, 'rb') as fp:
        md5 = hashlib.md5(fp.read()).hexdigest()
    print(f'{md5}  {f.split("/")[-1]}')
