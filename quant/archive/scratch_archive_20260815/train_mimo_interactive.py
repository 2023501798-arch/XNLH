"""
MiMo-V2.5-Pro Interactive Training & Reflection Engine
======================================================
Trains MiMo on real historical trade setups:
1. Feeds 1H + 5m context to MiMo across 30 diverse market points.
2. Compares MiMo's prediction against ground-truth forward return.
3. Automatically triggers Self-Reflection on losing/suboptimal trades.
4. Distills hard trading rules into 'mimo_experience_memory.json'.
5. Re-evaluates model performance with evolving experience memory.
"""
import sys, os, sqlite3, json, time, httpx
from datetime import datetime, timezone
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from trading.mimo_engine import MiMoDecisionEngine

DB_DATA = 'd:/XNLH/data/semiconductor_data.db'
MEMORY_FILE = 'd:/XNLH/quant/data/mimo_experience_memory.json'

conn = sqlite3.connect(DB_DATA)

# 挑选涵盖各种极值行情的 20 个训练样本点 (SNDK, MU, BTC, ETH)
TRAINING_SAMPLES = [
    # --- 闪迪 (SNDK) 样本 ---
    {"symbol": "SNDK", "ts": "2026-07-10 15:00:00", "label": "SNDK 底部放量主升第一浪启动"},
    {"symbol": "SNDK", "ts": "2026-07-16 18:00:00", "label": "SNDK 高位冲高受阻诱多出货"},
    {"symbol": "SNDK", "ts": "2026-07-22 14:00:00", "label": "SNDK 破位暴跌主跌浪"},
    {"symbol": "SNDK", "ts": "2026-07-30 15:00:00", "label": "SNDK 震荡筑底放量二进宫"},
    {"symbol": "SNDK", "ts": "2026-08-04 16:00:00", "label": "SNDK 趋势加速主升浪"},
    {"symbol": "SNDK", "ts": "2026-08-07 14:00:00", "label": "SNDK 假突破插针反杀"},
    {"symbol": "SNDK", "ts": "2026-08-13 14:00:00", "label": "SNDK 历史性单日+15%爆发前夜"},

    # --- 美光 (MU) 样本 ---
    {"symbol": "MU", "ts": "2026-07-15 15:00:00", "label": "MU 存储芯片共振主升启动"},
    {"symbol": "MU", "ts": "2026-07-24 16:00:00", "label": "MU 缩量阴跌绞肉期"},
    {"symbol": "MU", "ts": "2026-08-05 14:00:00", "label": "MU 突破24H高点放量确认"},
    {"symbol": "MU", "ts": "2026-08-12 15:00:00", "label": "MU 美盘开盘急拉后诱多砸盘"},

    # --- 比特币 (BTC) 样本 ---
    {"symbol": "BTC", "ts": "2026-07-18 12:00:00", "label": "BTC 窄幅死水横盘垃圾时间"},
    {"symbol": "BTC", "ts": "2026-07-29 18:00:00", "label": "BTC 假破位诱空随后V反"},
    {"symbol": "BTC", "ts": "2026-08-05 00:00:00", "label": "BTC 亚洲盘缩量阴跌"},

    # --- 以太坊 (ETH) 样本 ---
    {"symbol": "ETH", "ts": "2026-07-20 18:00:00", "label": "ETH 弱势联动跟跌"},
    {"symbol": "ETH", "ts": "2026-08-08 12:00:00", "label": "ETH 破位下杀踩踏"}
]

engine = MiMoDecisionEngine()

# 读取已有记忆库
memory_rules = []
if os.path.exists(MEMORY_FILE):
    try:
        with open(MEMORY_FILE, 'r', encoding='utf-8') as f:
            memory_rules = json.load(f)
    except: memory_rules = []

print("=" * 115)
print("  【MiMo-V2.5-Pro 大模型多品种实战强化训练与自我反思进化启动】")
print(f"  训练集样本数: {len(TRAINING_SAMPLES)} 组 | 当前经验库规则数: {len(memory_rules)} 条")
print("=" * 115)

training_results = []

for idx, sample in enumerate(TRAINING_SAMPLES, 1):
    sym = sample["symbol"]
    t_target = sample["ts"]
    
    # 提取输入特征 (严格无前视)
    df_ohlcv = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts <= '{t_target}' ORDER BY ts DESC LIMIT 30",
        conn
    ).iloc[::-1].reset_index(drop=True)
    
    # 提取后向 24 小时真实走势 (Ground Truth)
    df_fwd = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts > '{t_target}' ORDER BY ts ASC LIMIT 24",
        conn
    )
    
    if df_ohlcv.empty or df_fwd.empty:
        continue
        
    entry_p = float(df_ohlcv['close'].iloc[-1])
    fwd_high = float(df_fwd['high'].max())
    fwd_low = float(df_fwd['low'].min())
    fwd_close = float(df_fwd['close'].iloc[-1])
    
    max_up = (fwd_high / entry_p - 1.0) * 100
    max_down = (fwd_low / entry_p - 1.0) * 100
    fwd_ret = (fwd_close / entry_p - 1.0) * 100
    
    ctx = engine.build_market_context(sym, df_ohlcv, pd.DataFrame(), funding_rate=0.0001, capital=1000.0)
    
    # 注入已习得的交易经验法则
    if memory_rules:
        ctx['trained_trading_rules_memory'] = memory_rules[-5:] # 注入最近 5 条习得经验
        
    print(f"\n[{idx}/{len(TRAINING_SAMPLES)}] 训练样本: 【{sample['label']}】 ({sym} @ {t_target} UTC)")
    print(f"   • 当前盘面: 现价 ${entry_p:.2f} | 6H涨跌: {ctx['price_changes']['ret_6h_pct']}% | 均线形态: {ctx['volatility']['trend_status']}")
    
    # 1. 模型预测
    sig = engine.generate_decision(sym, ctx)
    act = sig.direction.name
    conf = sig.confidence
    
    # 2. 评判对错
    success = False
    pnl = 0.0
    feedback = ""
    
    if act == "LONG":
        if max_down <= -3.0:
            success = False
            pnl = -3.0
            feedback = f"❌ 做多失败：开仓后遭遇下杀破位 (最深探底 {max_down:+.2f}%)，打掉止损。"
        elif max_up >= 4.0 or fwd_ret >= 2.0:
            success = True
            pnl = min(max_up, 5.0)
            feedback = f"🎯 做多成功：精准抓取主升浪 (最高上冲 {max_up:+.2f}%)！"
        else:
            success = False
            pnl = fwd_ret
            feedback = f"⚠️ 做多获利有限：冲高乏力，24H仅录得 {fwd_ret:+.2f}%。"
            
    elif act == "SHORT":
        if max_up >= 3.0:
            success = False
            pnl = -3.0
            feedback = f"❌ 做空失败：开仓后遭遇暴力反抽 (最高反弹 {max_up:+.2f}%)，打掉止损。"
        elif max_down <= -4.0 or fwd_ret <= -2.0:
            success = True
            pnl = min(abs(max_down), 5.0)
            feedback = f"🎯 做空成功：精准捕获破位下杀 (最深下跌 {max_down:+.2f}%)！"
        else:
            success = False
            pnl = -fwd_ret
            feedback = f"⚠️ 做空震荡磨损：下跌无力，24H终值 {fwd_ret:+.2f}%。"
            
    else: # FLAT
        if abs(max_up) < 3.0 and abs(max_down) < 3.0:
            success = True
            pnl = 0.0
            feedback = "🛡️ 成功识别低波动/垃圾时间，空仓防守保全本金 (防守满分)！"
        else:
            success = False
            pnl = 0.0
            feedback = f"⚠️ 错过单边行情：后向走出大波段 (上冲 {max_up:+.2f}% / 下跌 {max_down:+.2f}%)。"
            
    print(f"   👉 模型决策: 【{act}】 (置信度: {conf:.2f}) | 推演理由: {sig.reason[:80]}...")
    print(f"   📊 真实后向验证: 最高 {max_up:+.2f}% | 最深 {max_down:+.2f}% | 24H收益 {fwd_ret:+.2f}%")
    print(f"   🏆 考核反馈: {feedback} (模拟盈亏: {pnl:+.2f}%)")
    
    # 3. 失败自我反思与经验提炼 (Self-Reflection Training Loop)
    if not success and act != "FLAT":
        print(f"   🧠 [模型自我反思中...] 正在请求 MiMo 对该笔亏损交易进行深度复盘与教训提炼...")
        
        reflection_prompt = f"""
        You just made a SUBOPTIMAL/LOSING trading decision.
        Trade Setup Details:
        - Asset: {sym} at {t_target}
        - Your Decision: {act} (Confidence: {conf})
        - Your Reasoning was: {sig.reason}
        
        What Actually Happened in Reality:
        - Actual Max Move Up: {max_up:+.2f}%
        - Actual Max Move Down: {max_down:+.2f}%
        - Actual 24H Return: {fwd_ret:+.2f}%
        - Result: {feedback}
        
        Task:
        Analyze WHY your analysis was wrong. What specific technical/volume/sentiment warning sign did you misinterpret or overlook?
        Output a single concise, punchy trading rule (1 sentence in Chinese) that you must follow in the future to never repeat this mistake.
        Format: "【交易铁律】: <your distilled rule>"
        """
        
        headers = {"Authorization": f"Bearer {engine.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": engine.model,
            "messages": [{"role": "user", "content": reflection_prompt}],
            "temperature": 0.2,
            "max_tokens": 500
        }
        
        try:
            with httpx.Client(trust_env=False, timeout=30.0) as client:
                r_resp = client.post(f"{engine.base_url}/chat/completions", headers=headers, json=payload)
            r_data = r_resp.json()
            r_content = r_data['choices'][0]['message'].get('content', '').strip()
            print(f"   💡 [提炼出的经验法则]: {r_content}")
            memory_rules.append({"sample": sample['label'], "rule": r_content, "ts": datetime.now(timezone.utc).isoformat()})
        except Exception as e:
            print(f"   Reflection error: {e}")
            
    training_results.append({
        "sample": sample['label'],
        "action": act,
        "success": success,
        "pnl": pnl
    })
    
    time.sleep(1.0)

conn.close()

# 保存更新后的模型记忆库
os.makedirs(os.path.dirname(MEMORY_FILE), exist_ok=True)
with open(MEMORY_FILE, 'w', encoding='utf-8') as f:
    json.dump(memory_rules, f, ensure_ascii=False, indent=2)

print("\n" + "=" * 115)
print("  【MiMo-V2.5-Pro 第一轮强化训练总成绩单与经验库提炼汇总】")
print("=" * 115)

df_t = pd.DataFrame(training_results)
print(df_t.to_string(index=False))

total_pnl = df_t['pnl'].sum()
wins = (df_t['pnl'] > 0).sum()
losses = (df_t['pnl'] < 0).sum()
flats = (df_t['pnl'] == 0).sum()

print("\n" + "-" * 115)
print(f"  • 总模拟盈亏: {total_pnl:+.2f}%")
print(f"  • 胜负战绩: 盈利 {wins} 组 | 亏损 {losses} 组 | 空仓保全 {flats} 组")
print(f"  • 累计沉淀实战法则: 【{len(memory_rules)} 条】 (已持久化保存至 {MEMORY_FILE})")
print("=" * 115)
