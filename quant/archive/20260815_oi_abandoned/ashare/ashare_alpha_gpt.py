"""
A-Share Alpha-GPT Generator
===========================
Generates hypothesis-driven Alpha factor DSL expressions using LLM (Alpha-GPT).
Produces strictly parsable DSL AST dictionaries or expression strings.
"""
import os
import sys
import json
import re
from pathlib import Path
from typing import List, Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from llm.llm_client import LLMClient
from research.alpha_factory.operator_library import OPERATORS


SYSTEM_PROMPT = """You are an expert Quantitative Researcher specializing in China A-Share cross-sectional Alpha Factor Engineering (Alpha 101 / Alpha 191 / Barra CNE6).

Your task is to generate novel, economically intuitive Alpha factor expressions for A-share equities (CSI 300 / CSI 500 / CSI 1000).

Available Base Features:
- 'close', 'open', 'high', 'low', 'volume', 'amount', 'turnover' (换手率), 'vwap', 'hl_ratio' (振幅), 'ret_1d', 'ret_5d', 'ret_20d', 'vol_1d', 'vol_5d'

Available DSL Operators:
- Temporal/Rolling (unary + window):
  - ts_rank(x, w): Rolling rank 0-1 over window w (e.g. 5, 10, 20, 60)
  - rmean(x, w): Rolling mean
  - rstd(x, w): Rolling standard deviation
  - rmax(x, w), rmin(x, w)
  - decay(x, w): Linear decay weighted average
  - delta(x, w): x - x.shift(w)
  - delay(x, w): x.shift(w)
  - zscore(x, w): (x - mean) / std over window w
- Arithmetic (binary):
  - add(x, y), sub(x, y), mul(x, y), div(x, y)
- Math Transform (unary):
  - rank(x), log(x), sign(x), abs(x), square(x), sqrt(x), clip(x)
- Interaction (binary + window):
  - corr(x, y, w), cov(x, y, w)

Standard Windows: 3, 5, 10, 20, 60

A-Share Alpha Themes to Target:
1. Reversal on High Turnover (散户放量滞涨反转: high turnover with negative price acceleration)
2. Amihud Illiquidity & Volatility Squeeze (非流动性溢价与波动率压缩)
3. Volume-Price Divergence (量价背离: correlation between return rank and volume rank)
4. Momentum Decay & Acceleration (均线偏离与动量二阶导)
5. Range / Wick Pressure (长上影线压制与下影线支撑比)

OUTPUT FORMAT:
Return a valid JSON list of factor objects:
[
  {
    "name": "Alpha_Turnover_Reversal_20",
    "hypothesis": "High turnover acceleration with price deceleration indicates retail buying climax and high probability of mean reversion.",
    "expression": {
      "op": "mul",
      "args": [
        {"op": "sub", "args": [{"feature": "ret_5d"}, {"op": "rmean", "args": [{"feature": "ret_20d"}], "window": 20}]},
        {"op": "zscore", "args": [{"feature": "turnover"}], "window": 20}
      ]
    }
  }
]
Output ONLY valid JSON.
"""


class AShareAlphaGPT:
    """Generates factor expression candidates using LLM."""

    def __init__(self):
        self.client = LLMClient(env_prefix="MIMO")

    def generate_alpha_batch(self, count: int = 4, theme: str = "all") -> List[Dict[str, Any]]:
        """Request LLM to generate a batch of factor expressions."""
        user_prompt = f"Please generate {count} unique, high-potential A-Share Alpha factor expressions. Theme: {theme}. Follow the strict JSON output schema."
        
        try:
            resp = self.client.call_structured(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=2048,
                temperature=0.7
            )
            parsed = resp.get("parsed_json")
            if isinstance(parsed, list):
                return parsed
            elif isinstance(parsed, dict) and "factors" in parsed:
                return parsed["factors"]
            elif isinstance(parsed, dict):
                # single factor
                return [parsed]
            else:
                raw = resp.get("raw_content", "")
                data = self.client._extract_json(raw)
                if isinstance(data, list):
                    return data
                elif isinstance(data, dict) and "factors" in data:
                    return data["factors"]
                elif isinstance(data, dict):
                    return [data]
                return []
        except Exception as e:
            print(f"[AShareAlphaGPT] Generation error: {e}")
            return []


if __name__ == '__main__':
    gpt = AShareAlphaGPT()
    alphas = gpt.generate_alpha_batch(count=3)
    print(f"Generated {len(alphas)} alphas:")
    for a in alphas:
        print(f"\nName: {a.get('name')}")
        print(f"Hypothesis: {a.get('hypothesis')}")
        print(f"Expression: {a.get('expression')}")
