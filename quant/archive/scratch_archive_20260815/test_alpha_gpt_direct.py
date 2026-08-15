"""
Test AShareAlphaGPT generation directly.
"""
import sys, os, time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_alpha_gpt import AShareAlphaGPT

gpt = AShareAlphaGPT()
print("Requesting 2 factors from LLM...")
t0 = time.time()
alphas = gpt.generate_alpha_batch(count=2, theme="Reversal on High Turnover")
print(f"Generated {len(alphas)} alphas in {time.time()-t0:.2f}s:")
for a in alphas:
    print(f"\nName: {a.get('name')}")
    print(f"Hypothesis: {a.get('hypothesis')}")
    print(f"Expression: {a.get('expression')}")
