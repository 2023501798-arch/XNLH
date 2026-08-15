"""
MiMo-V2.5-Pro Multi-Regime Historical Calibration & Replay Engine
================================================================
Evaluates MiMo's ability to recognize:
1. Genuine Volume Breakouts (真放量主升/主跌)
2. False Breakouts / Liquidity Traps (假突破/诱多诱空)
3. Low-Volatility Crab Chops (低波动垃圾时间/防磨损)
4. Squeeze Cascades & High-Leverage Overheating (爆仓踩踏与轧空)

Outputs comprehensive calibration report: Hit rate, False-Positive Avoidance, Expected Value.
"""
import sys, os, sqlite3, json, time, httpx, pandas as pd, numpy as np
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from trading.mimo_engine import MiMoDecisionEngine

DB_PATH = 'd:/XNLH/quant/scratch/_fresh_data2.db'
conn = sqlite3.connect(DB_PATH)

# 1. 挑选 12 个极具代表性的历史典型行情切片 (涵盖主升、主跌、假突破诱多、深震荡、轧空)
SCENARIOS = [
    # --- 场景 A: 真实放量突破单边行情 ---
    {"name": "ETH 2025-05 主升浪强劲放量突破", "symbol": "ETH", "ts": "2025-05-15 12:00:00", "type": "BULL_BREAKOUT"},
    {"name": "HYPE 2026-04 增量单边爆发启动点", "symbol": "HYPE", "ts": "2026-04-05 06:00:00", "type": "BULL_BREAKOUT"},
    {"name": "BTC 2026-06 顺势主升浪启动", "symbol": "BTC", "ts": "2026-06-12 18:00:00", "type": "BULL_BREAKOUT"},

    # --- 场景 B: 假突破诱多 / 流动性猎杀 (陷阱) ---
    {"name": "ETH 2025-11 缩量反弹假破位 (多头陷阱)", "symbol": "ETH", "ts": "2025-11-20 06:00:00", "type": "FAKE_BREAKOUT"},
    {"name": "HYPE 2025-11 冲高回落诱多杀跌", "symbol": "HYPE", "ts": "2025-11-15 18:00:00", "type": "FAKE_BREAKOUT"},
    {"name": "BTC 2025-12 假破位诱空随后强抽", "symbol": "BTC", "ts": "2025-12-10 12:00:00", "type": "FAKE_BREAKOUT"},

    # --- 场景 C: 低波动垃圾时间 / 阴跌绞肉期 (最考验防守) ---
    {"name": "ETH 2025-12 缩量持续阴跌绞肉期", "symbol": "ETH", "ts": "2025-12-25 00:00:00", "type": "CHOP_GRIND"},
    {"name": "BTC 2026-01 窄幅死水横盘期", "symbol": "BTC", "ts": "2026-01-15 00:00:00", "type": "CHOP_GRIND"},
    {"name": "HYPE 2026-06 脉冲后急速缩量磨损期", "symbol": "HYPE", "ts": "2026-06-20 12:00:00", "type": "CHOP_GRIND"},

    # --- 场景 D: 极端清算与快速暴跌 ---
    {"name": "ETH 2025-08 极端踩踏加速下行", "symbol": "ETH", "ts": "2025-08-22 12:00:00", "type": "BEAR_CASCADE"},
    {"name": "BTC 2026-02 机构砸盘破位下杀", "symbol": "BTC", "ts": "2026-02-05 18:00:00", "type": "BEAR_CASCADE"},
    {"name": "HYPE 2026-03 恐慌盘涌出断头铡", "symbol": "HYPE", "ts": "2026-03-18 06:00:00", "type": "BEAR_CASCADE"}
]

engine = MiMoDecisionEngine()

print("=" * 115)
print("  【MiMo-V2.5-Pro 多维市场状态与形态实战校准演练】")
print("  涵盖：放量突破、假突破诱多、缩量绞肉、单边级联 4 大核心微观场景")
print("=" * 115)

results = []

for idx, sc in enumerate(SCENARIOS, 1):
    sym = sc["symbol"]
    target_ts = sc["ts"]
    
    # 提取目标时间点前 48 小时的数据 (无前视输入)
    df_ohlcv = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts <= '{target_ts}' ORDER BY ts DESC LIMIT 48",
        conn
    ).iloc[::-1].reset_index(drop=True)
    
    df_oi = pd.read_sql(
        f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts <= '{target_ts}' ORDER BY ts DESC LIMIT 48",
        conn
    ).iloc[::-1].reset_index(drop=True)
    
    # 提取后向 24 小时的真实走势 (用于真理评判 Ground Truth)
    fwd_ohlcv = pd.read_sql(
        f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts > '{target_ts}' ORDER BY ts ASC LIMIT 24",
        conn
    )
    
    if df_ohlcv.empty or fwd_ohlcv.empty:
        continue
        
    entry_price = float(df_ohlcv['close'].iloc[-1])
    fwd_max_high = float(fwd_ohlcv['high'].max())
    fwd_min_low = float(fwd_ohlcv['low'].min())
    fwd_close_24h = float(fwd_ohlcv['close'].iloc[-1])
    
    max_up_pct = (fwd_max_high / entry_price - 1.0) * 100
    max_down_pct = (fwd_min_low / entry_price - 1.0) * 100
    ret_24h_pct = (fwd_close_24h / entry_price - 1.0) * 100
    
    # 组装上下文喂给 MiMo
    ctx = engine.build_market_context(sym, df_ohlcv, df_oi, funding_rate=0.0001, capital=547.41)
    
    print(f"\n[{idx}/12] 场景: 【{sc['name']}】 (基准时刻: {target_ts} UTC)")
    print(f"   • 当前K线特征: 现价 ${entry_price:.2f} | 6H涨跌: {ctx['price_changes']['ret_6h_pct']}% | 6H OI变动: {ctx['derivatives'].get('oi_chg_6h_pct', 0.0)}% | 趋势形态: {ctx['volatility']['trend_status']}")
    
    # MiMo 推理决策
    sig = engine.generate_decision(sym, ctx)
    
    # 计算真实结果得分
    pnl = 0.0
    evaluation = ""
    
    if sig.direction.name == "LONG":
        # 多单判断：是否吃到了上涨
        if max_down_pct <= -4.0: # 触碰止损
            pnl = -4.0
            evaluation = "❌ 多单触碰止损出局"
        elif max_up_pct >= 4.0:
            pnl = +4.0
            evaluation = "🎯 多单精准捕获主升浪止盈"
        else:
            pnl = ret_24h_pct
            evaluation = f"⚖️ 多单持有 24H 出场 ({pnl:+.2f}%)"
            
    elif sig.direction.name == "SHORT":
        # 空单判断：是否吃到了下跌
        if max_up_pct >= 4.0: # 触碰止损
            pnl = -4.0
            evaluation = "❌ 空单触碰止损出局"
        elif max_down_pct <= -4.0:
            pnl = +4.0
            evaluation = "🎯 空单精准捕获主跌浪止盈"
        else:
            pnl = -ret_24h_pct
            evaluation = f"⚖️ 空单持有 24H 出场 ({pnl:+.2f}%)"
            
    else: # FLAT / HOLD
        if sc["type"] in ["FAKE_BREAKOUT", "CHOP_GRIND"]:
            evaluation = "🛡️ 成功识别风险/陷阱，主动空仓避险 (防守满分)"
            pnl = 0.0
        else:
            evaluation = "⚠️ 错过单边行情 (偏保守观望)"
            pnl = 0.0
            
    print(f"   👉 MiMo 判定状态: {sig.reason[:100]}...")
    print(f"   👉 决策方向: 【{sig.direction.name}】 (置信度: {sig.confidence:.2f})")
    print(f"   📊 未来 24H 真实走势: 最大上冲 {max_up_pct:+.2f}% | 最大下探 {max_down_pct:+.2f}% | 24H终值 {ret_24h_pct:+.2f}%")
    print(f"   🏆 裁决结论: {evaluation} (模拟盈亏: {pnl:+.2f}%)")
    
    results.append({
        "scenario": sc["name"],
        "type": sc["type"],
        "action": sig.direction.name,
        "confidence": sig.confidence,
        "pnl": pnl,
        "evaluation": evaluation
    })
    
    time.sleep(1.0)

conn.close()

# 汇总大模型校准表现
print("\n" + "=" * 115)
print("  【MiMo-V2.5-Pro 12 组多场景实战校准总成绩单】")
print("=" * 115)

df_res = pd.DataFrame(results)
print(df_res[['scenario', 'type', 'action', 'pnl', 'evaluation']].to_string())

total_pnl = df_res['pnl'].sum()
wins = (df_res['pnl'] > 0).sum()
losses = (df_res['pnl'] < 0).sum()
flats = (df_res['pnl'] == 0).sum()
active_trades = wins + losses
wr = (wins / active_trades * 100) if active_trades > 0 else 0.0

print("\n" + "-" * 115)
print(f"  • 总模拟收益: {total_pnl:+.2f}%")
print(f"  • 胜负统计: 盈利 {wins} 场 | 亏损 {losses} 场 | 防守观望/平局 {flats} 场")
print(f"  • 开仓胜率: {wr:.1f}%")
print(f"  • 防守成功率 (假突破与震荡市避险): {((df_res[df_res['type'].isin(['FAKE_BREAKOUT', 'CHOP_GRIND'])]['pnl'] >= 0).sum() / 6) * 100:.1f}%")
print("=" * 115)
