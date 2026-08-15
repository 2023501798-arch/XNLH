import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')
from trading.llm_client import LLMClient

client = LLMClient()
prompt_text, p_hash = client.load_prompt_template("entry_v1.md")
user_p = "Test input. Please output structured JSON:\n```json\n{\"symbol\": \"BTC\"}\n```"

res = client.call_structured(system_prompt=prompt_text, user_prompt=user_p, prompt_hash=p_hash)
print("RAW CONTENT:\n", repr(res['raw_content']))
print("REASONING CONTENT:\n", repr(res['reasoning_content'][:200]))
print("PARSED JSON:\n", res['parsed_json'])
