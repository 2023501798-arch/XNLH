"""
End-to-End Test: MiMo-V2.5-Pro Decision Engine on Real Data
==========================================================
"""
import sys, os, sqlite3, pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from trading.mimo_engine import MiMoDecisionEngine

DB_DATA = 'd:/XNLH/quant/scratch/_fresh_data2.db'
DB_LOG = 'd:/XNLH/data/trading_log.db'

engine = MiMoDecisionEngine(db_path=DB_LOG)

conn_data = sqlite3.connect(DB_DATA)

print("=" * 110)
print("  【MiMo-V2.5-Pro 真实端到端实盘决策演练】")
print("=" * 110)

for sym in ['ETH', 'BTC', 'HYPE']:
    print(f"\n▶ 正在为标的 【{sym}】 提取最新市场状态特征...")
    
    ohlcv = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 50", conn_data)
    oi = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 50", conn_data)
    
    ohlcv = ohlcv.iloc[::-1].reset_index(drop=True)
    oi = oi.iloc[::-1].reset_index(drop=True)
    
    # 组装上下文
    ctx = engine.build_market_context(
        symbol=sym, ohlcv_1h=ohlcv, oi_1h=oi, 
        funding_rate=0.0001, active_position=None, capital=547.41
    )
    
    print(f"  • 当前价格: ${ctx['current_price']} | 6H涨跌: {ctx['price_changes']['ret_6h_pct']}% | 6H OI变动: {ctx['derivatives'].get('oi_chg_6h_pct', 0.0)}%")
    print(f"  • 正在请求 MiMo-V2.5-Pro 大模型进行微观结构推演与决策...")
    
    signal = engine.generate_decision(sym, ctx)
    
    print(f"  👉 MiMo 决策结果: 方向={signal.direction.name} | 置信度={signal.confidence:.2f} | 理由={signal.reason}")

conn_data.close()

# 验证持久化数据库记录
print("\n" + "=" * 110)
print("  【验证 trading_log.db 中 llm_decisions 表的持久化追溯记录】")
print("=" * 110)
conn_log = sqlite3.connect(DB_LOG)
df_log = pd.read_sql("SELECT id, ts, symbol, action, confidence, market_regime, reasoning, stop_loss_pct, take_profit_pct FROM llm_decisions ORDER BY id DESC LIMIT 3", conn_log)
print(df_log.to_string())
conn_log.close()
print("\n" + "=" * 110)
