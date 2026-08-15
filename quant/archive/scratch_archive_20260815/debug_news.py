import sys, json
sys.path.insert(0, 'd:/XNLH/quant')

from llm.llm_client import LLMClient

client = LLMClient()

with open('d:/XNLH/data/event_library.json', encoding='utf-8') as f:
    lib = json.load(f)
e07 = [e for e in lib['events'] if e['event_id'] == 'E07'][0]
headlines = json.dumps(e07['headlines'][:2], ensure_ascii=False, indent=1)

sys_prompt = "You are a precise trading analyst. Respond ONLY with a single JSON object, no other text."
user_prompt = f"""NEWS HEADLINES (latest first):
{headlines}

TASK: Based on ALL information above, predict the next 24h direction.
Respond ONLY with JSON:
{{"direction": "LONG|SHORT", "confidence": 0.0-1.0, "market_regime": "TRENDING|RANGE|VOLATILE", "cited_headline": "the single most important headline id or NONE", "reasoning": "one sentence"}}
"""

resp = client.call_structured(system_prompt=sys_prompt, user_prompt=user_prompt, max_tokens=400)
print("=== parsed_json ===")
print(resp.get('parsed_json'))
print("=== raw (first 800 chars) ===")
print(str(resp.get('raw'))[:800])
print("=== finish_reason ===", resp.get('finish_reason'), "| latency:", resp.get('latency_s'))
