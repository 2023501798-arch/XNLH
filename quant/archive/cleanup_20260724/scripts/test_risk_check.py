import sys, os
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
from trading.risk import RiskController
from trading.models import Direction
from datetime import datetime

risk = RiskController()

positions = {
    'HYPE': {
        'symbol': 'HYPE',
        'side': 'long',
        'entry_price': 60.813,
        'quantity': 3.03,
        'peak_price': 60.813,
        'entry_time': datetime.now().isoformat()
    }
}

prices = {
    'HYPE': 58.30
}

exits = risk.check_position_exits(positions, prices, mode='real')
print("Test Exits Result for HYPE @ 58.30:", exits)
