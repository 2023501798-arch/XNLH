"""Reproduce one failed NEWS call (E07_T0) with raw API call to see finish_reason."""
import sys, os, json, time, httpx
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')
sys.path.insert(0, 'd:/XNLH/quant/research')

load_dotenv()
from phase0e_event_exam import build_points, build_context, load_bars, news_feed_for, EVENT_LIB
from llm.llm_client import LLMClient

client = LLMClient(env_prefix="MIMO")
p_news, h_news = client.load_prompt_template("event_forced_choice_v1.md")

points, events = build_points()
pt = [p for p in points if p['point_id'] == 'E07_T0'][0]
df = load_bars(pt['symbol'])
ctx = build_context(pt['symbol'], df, pt['bar_idx'], pt['ts'])
feed = news_feed_for(pt, events)
user = (f"Blind 1-Hour Market Snapshot for {pt['symbol']}:\n```json\n"
        f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n\n"
        "RECENT HEADLINES (chronological, all published BEFORE this snapshot):\n"
        + "\n".join(f"- [{h['id']} | {h['date']}] {h['headline']}" for h in feed)
        + "\n\nDeliver your forced-choice verdict:")
print(f"user prompt len={len(user)} chars, headlines={len(feed)}")

def raw_call(max_tokens):
    payload = {
        "model": client.model,
        "messages": [
            {"role": "system", "content": p_news},
            {"role": "user", "content": user},
        ],
        "temperature": 0.0,
        "max_tokens": max_tokens,
    }
    headers = {"Authorization": f"Bearer {client.api_key}", "Content-Type": "application/json"}
    t0 = time.time()
    with httpx.Client(trust_env=False, timeout=120.0) as hc:
        r = hc.post(f"{client.base_url}/chat/completions", headers=headers, json=payload)
    lat = time.time() - t0
    data = r.json()
    ch = data['choices'][0]
    msg = ch['message']
    content = msg.get('content', '') or ''
    reasoning = msg.get('reasoning_content', '') or ''
    usage = data.get('usage', {})
    print(f"\n--- max_tokens={max_tokens} | lat={lat:.1f}s | finish_reason={ch.get('finish_reason')}")
    print(f"    ptok={usage.get('prompt_tokens')} ctok={usage.get('completion_tokens')} "
          f"rtok={usage.get('completion_tokens_details', {}).get('reasoning_tokens', 'n/a') if usage.get('completion_tokens_details') else 'n/a'}")
    print(f"    content len={len(content)} | reasoning len={len(reasoning)}")
    print(f"    content head: {content[:200]!r}")
    print(f"    reasoning tail: {reasoning[-200:]!r}")

raw_call(2048)
raw_call(6144)
