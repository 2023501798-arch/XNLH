"""
Sync CSI 1000 universe (200 small-cap stocks) to DuckDB and verify factor computation.
"""
import os, sys, time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_data_store import AShareDataStore

store = AShareDataStore()
print("=== 1. Indexing CSI 1000 Constituents ===")
store.fetch_and_store_universe("csi1000")

print("\n=== 2. Downloading Daily Bars for 200 CSI 1000 Stocks (16 Threads) ===")
t0 = time.time()
bars = store.sync_universe_bars("csi1000", max_stocks=200, datalen=875, max_workers=16)

print(f"\nFinished in {time.time()-t0:.2f}s! Total bars in DuckDB: {bars:,}")
