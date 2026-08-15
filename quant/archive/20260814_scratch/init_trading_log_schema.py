"""
Initialize monitor tables in trading_log.db and verify
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

from trading.monitor import Monitor
from trading.shadow_exchange import ShadowExchange
from trading.event_log import EventLog

m = Monitor()
se = ShadowExchange()
el = EventLog()

print("Initialized trading_log.db schema successfully.")
