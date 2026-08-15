"""
Test script for LLM Market Radar & Guardian API Data Extractor
"""
import sys, sqlite3, json, pandas as pd
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')

DB_SEMI = 'd:/XNLH/data/semiconductor_data.db'
DB_LOG = 'd:/XNLH/data/trading_log.db'

def get_market_radar():
    conn = sqlite3.connect(DB_SEMI)
    symbols = ['SNDK', 'MU', 'SOXL', 'BTC', 'ETH']
    radar = []
    for s in symbols:
        df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{s}' ORDER BY ts DESC LIMIT 30", conn)
        if df.empty:
            continue
        df = df.iloc[::-1].reset_index(drop=True)
        curr_p = float(df['close'].iloc[-1])
        ret_1h = (curr_p / df['close'].iloc[-2] - 1.0) * 100 if len(df) >= 2 else 0.0
        ret_24h = (curr_p / df['close'].iloc[-25] - 1.0) * 100 if len(df) >= 25 else 0.0
        vol_ma24 = df['volume'].rolling(24).mean().iloc[-1]
        curr_vol = df['volume'].iloc[-1]
        vol_surge = round(curr_vol / vol_ma24, 2) if vol_ma24 > 0 else 1.0
        
        # Trend State
        ema20 = df['close'].ewm(span=20).mean().iloc[-1]
        if curr_p > ema20 and vol_surge >= 1.8:
            state = "🚀 放量主升突破"
            badge = "bull"
        elif curr_p < ema20 and vol_surge >= 1.8:
            state = "📉 放量破位下杀"
            badge = "bear"
        elif vol_surge < 0.8:
            state = "💤 缩量窄幅横盘"
            badge = "chop"
        else:
            state = "⚖️ 正常技术震荡"
            badge = "neutral"
            
        radar.append({
            "symbol": s,
            "price": curr_p,
            "ret_1h": round(ret_1h, 2),
            "ret_24h": round(ret_24h, 2),
            "vol_surge": vol_surge,
            "market_state": state,
            "badge": badge,
            "last_update": df['ts'].iloc[-1]
        })
    conn.close()
    return radar

def get_guardian_status():
    conn = sqlite3.connect(DB_LOG)
    # Check shadow positions
    positions = pd.read_sql("SELECT * FROM shadow_positions", conn)
    latest_decision = pd.read_sql("SELECT * FROM llm_decisions ORDER BY id DESC LIMIT 5", conn)
    conn.close()
    return {
        "active_positions": positions.to_dict('records') if not positions.empty else [],
        "latest_decisions": latest_decision.to_dict('records') if not latest_decision.empty else []
    }

print("=== Market Radar Data ===")
print(json.dumps(get_market_radar(), indent=2, ensure_ascii=False))

print("\n=== Guardian & LLM Decisions ===")
print(json.dumps(get_guardian_status(), indent=2, ensure_ascii=False))
