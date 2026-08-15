"""
Search entire D: and C: drives for missing research databases
"""
import os
from pathlib import Path

target_names = [
    'binance_metrics.db', 'features.db', 'okx_klines.db', 
    'binance_klines.db', 'funding_binance.db', 'orderbook_local.db',
    'alpha_registry.db', 'fng.db', 'knowledge.db'
]

print("Searching D: drive...")
found_d = []
for root, dirs, files in os.walk("D:\\"):
    # Skip System Volume Information, $RECYCLE.BIN if inaccessible
    for f in files:
        if f.lower() in [t.lower() for t in target_names] or f.endswith('.db'):
            try:
                p = Path(root) / f
                sz = p.stat().st_size / (1024*1024)
                if sz > 0.5 or f.lower() in [t.lower() for t in target_names]:
                    found_d.append((p, sz))
            except:
                pass

print(f"Found on D: ({len(found_d)} files):")
for p, sz in sorted(found_d, key=lambda x: -x[1]):
    print(f"  {sz:>8.2f} MB | {p}")

# Also check user home / temp / desktop
print("\nSearching C:\\Users...")
found_c = []
user_root = Path("C:\\Users\\Man Shan Ji")
for root, dirs, files in os.walk(user_root):
    if 'AppData\\Local\\Packages' in root or '.git' in root or 'node_modules' in root:
        continue
    for f in files:
        if f.lower() in [t.lower() for t in target_names]:
            try:
                p = Path(root) / f
                sz = p.stat().st_size / (1024*1024)
                found_c.append((p, sz))
            except:
                pass

print(f"Found on C: ({len(found_c)} files):")
for p, sz in found_c:
    print(f"  {sz:>8.2f} MB | {p}")
