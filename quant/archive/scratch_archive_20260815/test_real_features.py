import sys, os, sqlite3, json
sys.path.insert(0, 'd:/XNLH/quant')
from trading.llm_features import build_market_summary
import pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_k = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='HYPE' AND ts >= '2026-07-01' ORDER BY ts ASC LIMIT 30", conn)
sample_t = df_k['ts'].iloc[-1]
oi_val = conn.execute(f"SELECT oi_value FROM open_interest WHERE symbol='HYPE' AND ts <= '{sample_t}' ORDER BY ts DESC LIMIT 1").fetchone()[0]
fr_val = conn.execute(f"SELECT rate FROM funding_rate WHERE symbol='HYPE' AND ts <= '{sample_t}' ORDER BY ts DESC LIMIT 1").fetchone()[0]
fr_hist = [r[0] for r in conn.execute(f"SELECT rate FROM funding_rate WHERE symbol='HYPE' AND ts <= '{sample_t}' ORDER BY ts DESC LIMIT 90").fetchall()]
conn.close()

summary = build_market_summary(
    symbol='HYPE',
    df_ohlcv_1h=df_k,
    current_oi=oi_val,
    funding_rate=fr_val,
    funding_history=fr_hist,
    market_cap_estimate=float(df_k['close'].iloc[-1]) * 333333333.0,
    timestamp_utc=sample_t
)

print(json.dumps(summary, indent=2))
