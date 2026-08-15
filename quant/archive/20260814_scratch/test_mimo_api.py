import os, sys, requests, json

API_KEY = "tp-cbp3iadbcb3ryxafrszlqwt39luwaebxv5cmg6xpdjngjj66"
BASE_URL = "https://token-plan-cn.xiaomimimo.com/v1"
MODEL = "mimo-v2.5-pro"

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

payload = {
    "model": MODEL,
    "messages": [
        {"role": "system", "content": "You are a quantitative trading decision engine. Reply in strict JSON."},
        {"role": "user", "content": "Analyze ETH: Price is $3650, 1H OI surged +4.5%, Funding Rate is +0.005%, 24H volume up 25%. Give a JSON trade decision."}
    ],
    "temperature": 0.2,
    "max_tokens": 500
}

print(f"Testing connection to {BASE_URL}/chat/completions with model {MODEL}...")
try:
    resp = requests.post(f"{BASE_URL}/chat/completions", headers=headers, json=payload, timeout=20)
    print(f"Status Code: {resp.status_code}")
    if resp.status_code == 200:
        data = resp.json()
        print("Response Success!")
        print("Model returned:")
        print(data['choices'][0]['message']['content'])
        print(f"Tokens used: {data.get('usage', {})}")
    else:
        print("Error response:", resp.text)
except Exception as e:
    print("Exception during request:", e)
