import httpx, json

API_KEY = "tp-cbp3iadbcb3ryxafrszlqwt39luwaebxv5cmg6xpdjngjj66"
BASE_URL = "https://token-plan-cn.xiaomimimo.com/v1"
MODEL = "mimo-v2.5-pro"

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}

payload = {
    "model": MODEL,
    "messages": [
        {"role": "system", "content": "You are a quantitative trading decision engine. Reply in strict JSON."},
        {"role": "user", "content": "ETH 价格 3680 USDT, 6H OI 暴增 +4.5%, 资金费率 +0.008%, ATR 2.5%. 给出你的交易决策 JSON."}
    ],
    "temperature": 0.2,
    "max_tokens": 2048
}

with httpx.Client(trust_env=False, timeout=30.0) as client:
    resp = client.post(f"{BASE_URL}/chat/completions", headers=headers, json=payload)
    data = resp.json()
    msg = data['choices'][0]['message']
    print("Keys in message:", list(msg.keys()))
    if 'reasoning_content' in msg:
        print("Reasoning Content:\n", msg['reasoning_content'][:300], "...")
    print("Main Content:\n", msg.get('content'))
    print("Usage:", data.get('usage'))
