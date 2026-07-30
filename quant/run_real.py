import sys
import os

# Add local path for import resolution
cur_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, cur_dir)
sys.path.insert(0, '/opt/xnlh')  # Remote server path

# Load environment variables
from dotenv import load_dotenv
load_dotenv(os.path.join(cur_dir, '.env'))
load_dotenv('/opt/xnlh/.env')  # Remote server fallback

os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from trading.engine import TradingEngine

api_key = os.getenv('BINANCE_API_KEY')
api_secret = os.getenv('BINANCE_API_SECRET')

if not api_key or not api_secret:
    print("CRITICAL: BINANCE_API_KEY or BINANCE_API_SECRET not found in environment!")
    sys.exit(1)

print("Starting REAL Trading Engine (Binance Futures)...")
# Singapore server has direct connection to Binance, no proxy needed
engine = TradingEngine(mode='real', api_key=api_key, api_secret=api_secret)
engine.run(interval=10)
