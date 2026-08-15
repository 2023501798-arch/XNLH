"""
Sync broad A-share universe (CSI 1000 + CSI 500 + CSI 300) into DuckDB in parallel.
"""
import os, sys, time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_data_store import AShareDataStore

store = AShareDataStore()
print("=== 1. Fetching CSI 1000 constituents ===")
store.fetch_and_store_universe("csi1000")

print("\n=== 2. Syncing CSI 1000 daily bars (Sample 100 stocks, 2023-2026) ===")
bars = store.sync_universe_bars("csi1000", max_stocks=100, start_date="20230101", max_workers=8)

print(f"\nSuccessfully populated DuckDB with {bars:,} rows!")
