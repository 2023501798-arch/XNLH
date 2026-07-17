import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'
from trading.engine import TradingEngine
engine = TradingEngine(mode='shadow')
engine.run(interval=300)
