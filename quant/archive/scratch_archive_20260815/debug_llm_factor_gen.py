"""
Debug raw LLM generation from AShareAlphaGPT.
"""
import sys, os, json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_alpha_gpt import AShareAlphaGPT, SYSTEM_PROMPT

gpt = AShareAlphaGPT()
user_prompt = "Please generate 4 unique, high-potential A-Share Alpha factor expressions. Theme: Reversal on High Turnover. Follow the strict JSON output schema."

resp = gpt.client.call_structured(
    system_prompt=SYSTEM_PROMPT,
    user_prompt=user_prompt,
    max_tokens=2048,
    temperature=0.7
)

print("Parsed JSON:", type(resp.get('parsed_json')), resp.get('parsed_json'))
print("\nRaw Content Preview (first 500 chars):")
print(resp.get('raw_content', '')[:500])
print("\nReasoning Content Preview (first 300 chars):")
print(resp.get('reasoning_content', '')[:300])
