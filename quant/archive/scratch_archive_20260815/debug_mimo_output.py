import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')
import pandas as pd
from trading.mimo_engine import MiMoDecisionEngine

df_test = pd.DataFrame({
    "ts": [f"2026-08-01 {i:02d}:00:00" for i in range(30)],
    "open": [100.0 + i for i in range(30)],
    "high": [102.0 + i for i in range(30)],
    "low": [99.0 + i for i in range(30)],
    "close": [101.0 + i for i in range(30)],
    "volume": [1500.0 for _ in range(30)]
})

engine = MiMoDecisionEngine()
sig = engine.generate_decision("SNDK", df_test)
print("Signal direction:", sig.direction.name, "Confidence:", sig.confidence)
print("Reason:", sig.reason)
