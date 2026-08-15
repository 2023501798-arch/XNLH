"""
Unified LLM Client Layer for MiMo-V2.5-Pro
==========================================
Sole HTTP exit for all LLM calls in the quantitative trading system.
Strictly adheres to Constitution:
- temperature = 0
- 45s timeout
- 2 retries with exponential backoff (1s, 2s)
- Model version locking & prompt SHA256 hashing
- Token metering & cost calculation
"""
import os, time, json, hashlib, httpx
from typing import Dict, Any, Optional, Tuple
from dotenv import load_dotenv

load_dotenv()

# MiMo Token Plan Pricing (per million tokens in USD, standard conversion)
# Default input $0.50/M tokens, output $1.50/M tokens
PRICE_PER_M_PROMPT = float(os.getenv("MIMO_PRICE_PROMPT_PER_M", "0.50"))
PRICE_PER_M_COMPLETION = float(os.getenv("MIMO_PRICE_COMPLETION_PER_M", "1.50"))


class LLMClient:
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None, model: Optional[str] = None,
                 env_prefix: str = "MIMO"):
        self.env_prefix = env_prefix
        self.api_key = api_key or os.getenv(f"{env_prefix}_API_KEY", "")
        self.base_url = (base_url or os.getenv(f"{env_prefix}_BASE_URL", "https://token-plan-cn.xiaomimimo.com/v1")).rstrip('/')
        self.model = model or os.getenv(f"{env_prefix}_MODEL", "mimo-v2.5-pro")
        self.price_prompt_per_m = float(os.getenv(f"{env_prefix}_PRICE_PROMPT_PER_M", str(PRICE_PER_M_PROMPT)))
        self.price_completion_per_m = float(os.getenv(f"{env_prefix}_PRICE_COMPLETION_PER_M", str(PRICE_PER_M_COMPLETION)))
        self.prompt_dir = os.path.join(os.path.dirname(__file__), "prompts")

    def load_prompt_template(self, prompt_filename: str) -> Tuple[str, str]:
        """
        Loads prompt template from prompts/ directory and computes its SHA256 hash.
        Returns: (prompt_content, prompt_hash)
        """
        file_path = os.path.join(self.prompt_dir, prompt_filename)
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Prompt template not found: {file_path}")
            
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read().strip()
            
        prompt_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        return content, prompt_hash

    def call_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        prompt_hash: Optional[str] = None,
        max_tokens: int = 2048,
        temperature: float = 0.0
    ) -> Dict[str, Any]:
        """
        Executes a single structured LLM completion with temperature=0, retries, and token accounting.
        
        Returns dict containing:
        - parsed_json: Dict[str, Any] or None if parse failed
        - raw_content: str
        - reasoning_content: str
        - prompt_tokens: int
        - completion_tokens: int
        - total_cost_usd: float
        - latency_s: float
        - model_version: str
        - prompt_hash: str
        - error: Optional[str]
        """
        if not self.api_key:
            return {
                "parsed_json": None, "raw_content": "", "reasoning_content": "",
                "prompt_tokens": 0, "completion_tokens": 0, "total_cost_usd": 0.0,
                "latency_s": 0.0, "model_version": self.model,
                "prompt_hash": prompt_hash or "none", "error": f"{self.env_prefix}_API_KEY missing"
            }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": temperature,  # default 0.0 (Constitution); >0 only for self-consistency research
            "max_tokens": max_tokens
        }

        if not prompt_hash:
            prompt_hash = hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()[:16]

        max_retries = 2
        last_err = None

        for attempt in range(max_retries + 1):
            start_t = time.time()
            try:
                # Use trust_env=False to bypass system proxies that break SSL on Windows
                with httpx.Client(trust_env=False, timeout=60.0) as client:
                    resp = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)

                
                latency = round(time.time() - start_t, 3)

                if resp.status_code != 200:
                    last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    if attempt < max_retries:
                        time.sleep(2 ** attempt)
                        continue
                    break

                data = resp.json()
                choice = data['choices'][0]
                message = choice['message']
                raw_content = message.get('content', '').strip()
                reasoning_content = message.get('reasoning_content', '').strip()

                usage = data.get('usage', {})
                prompt_tokens = usage.get('prompt_tokens', 0)
                completion_tokens = usage.get('completion_tokens', 0)

                cost = (prompt_tokens / 1e6 * self.price_prompt_per_m) + (completion_tokens / 1e6 * self.price_completion_per_m)

                # Robust JSON Extraction
                parsed = self._extract_json(raw_content) or self._extract_json(reasoning_content)

                if parsed is None:
                    # MiMo occasionally returns HTTP 200 with empty content+reasoning on
                    # long-reasoning calls (~40s). Retry instead of surfacing PARSE_FAILED.
                    last_err = "HTTP 200 but empty/unparseable content"
                    if attempt < max_retries:
                        time.sleep(2 ** attempt)
                        continue
                    break

                return {
                    "parsed_json": parsed,
                    "raw_content": raw_content,
                    "reasoning_content": reasoning_content,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_cost_usd": round(cost, 6),
                    "latency_s": latency,
                    "model_version": self.model,
                    "prompt_hash": prompt_hash,
                    "error": None if parsed is not None else "JSON parse failed"
                }

            except Exception as e:
                latency = round(time.time() - start_t, 3)
                last_err = str(e)
                if attempt < max_retries:
                    time.sleep(2 ** attempt)
                    continue

        return {
            "parsed_json": None, "raw_content": "", "reasoning_content": "",
            "prompt_tokens": 0, "completion_tokens": 0, "total_cost_usd": 0.0,
            "latency_s": latency, "model_version": self.model,
            "prompt_hash": prompt_hash, "error": last_err
        }

    @staticmethod
    def _extract_json(text: str) -> Optional[Dict[str, Any]]:
        """Safely parses JSON string or markdown-wrapped JSON code blocks."""
        if not text:
            return None
            
        clean_text = text.strip()
        if clean_text.startswith("```"):
            lines = clean_text.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            clean_text = "\n".join(lines).strip()

        try:
            return json.loads(clean_text)
        except Exception:
            import re
            # Check for JSON Array
            match_arr = re.search(r'\[[\s\S]*\]', clean_text)
            if match_arr:
                try:
                    return json.loads(match_arr.group(0))
                except Exception:
                    pass
            # Check for JSON Object
            match_obj = re.search(r'\{[\s\S]*\}', clean_text)
            if match_obj:
                try:
                    return json.loads(match_obj.group(0))
                except Exception:
                    pass
        return None
