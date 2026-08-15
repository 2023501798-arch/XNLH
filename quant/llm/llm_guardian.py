"""
LLM Position Guardian Layer
===========================
5-minute interval inspector:
- Awakens ONLY when active positions exist
- Ingests recent 10 5m micro-bars + trade state via llm_features
- Calls MiMo-V2.5-Pro via llm_client with prompts/guardian_v1.md
- Outputs 3-tier health diagnosis: HEALTHY / WARNING / DANGER
- All inspections strictly persisted to llm_guardian_decisions table
"""
import os, sys, json
from datetime import datetime, timezone
from typing import Dict, Any, Optional
import pandas as pd

from trading.db import get_connection
from llm.llm_client import LLMClient
from llm.llm_features import build_guardian_micro_summary


class LLMPositionGuardian:
    def __init__(self, db_name: str = "trading_log.db"):
        self.db_name = db_name
        self.client = LLMClient()
        self.prompt_text, self.prompt_hash = self.client.load_prompt_template("guardian_v1.md")

    def evaluate_position(
        self,
        position: Dict[str, Any],
        df_5m_bars: pd.DataFrame,
        cluster_context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Evaluates active position health against 5m micro-timeframe stream.
        """
        symbol = position.get("symbol", "UNKNOWN")
        side = position.get("side", "LONG").upper()
        entry_price = float(position.get("entry_price", 0.0))
        current_price = float(position.get("current_price", df_5m_bars['close'].iloc[-1] if not df_5m_bars.empty else entry_price))
        
        pnl_pct = (current_price / entry_price - 1.0) * 100 if side == 'LONG' else (1.0 - current_price / entry_price) * 100

        # Section 2.5: Off-hours check for US Stock Tokens (Skip API call, 0 cost)
        from llm.llm_features import get_market_session
        session = get_market_session(symbol)
        if session == "US_CLOSED":
            now_utc = datetime.now(timezone.utc).isoformat()
            try:
                with get_connection(self.db_name) as conn:
                    conn.execute("""
                        INSERT INTO llm_guardian_decisions (
                            ts, symbol, position_side, entry_price, current_price, unrealized_pnl_pct,
                            action, confidence, diagnosis, suggested_action, executed_action,
                            prompt_tokens, completion_tokens, latency_s, model_version, prompt_hash,
                            raw_response, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        now_utc, symbol, side, entry_price, current_price, pnl_pct,
                        "HEALTHY", 1.0, "US Market is CLOSED. Guardian inspection skipped to save API cost.",
                        "NONE", "SKIPPED_OFFHOURS",
                        0, 0, 0.0, self.client.model, self.prompt_hash, "SKIPPED_OFFHOURS", now_utc
                    ))
            except Exception as e:
                print(f"[LLMPositionGuardian] DB Insert Error: {e}")
                
            return {
                "symbol": symbol,
                "action": "HEALTHY",
                "confidence": 1.0,
                "diagnosis": "US Market CLOSED (Inspection Skipped)",
                "suggested_action": "NONE",
                "executed_action": "SKIPPED_OFFHOURS",
                "latency_s": 0.0
            }

        # 1. Build compact feature snapshot
        micro_summary = build_guardian_micro_summary(position, df_5m_bars, cluster_context)
        user_prompt = f"Live 5-Minute Position & Microstructure Stream:\n```json\n{json.dumps(micro_summary, indent=2, ensure_ascii=False)}\n```\nAssess position health:"

        # 2. Call LLM Client (temperature=0, timeout=45s, retry=2)
        resp = self.client.call_structured(
            system_prompt=self.prompt_text,
            user_prompt=user_prompt,
            prompt_hash=self.prompt_hash
        )

        parsed = resp.get("parsed_json") or {}
        action = parsed.get("action", "HEALTHY").upper()
        if action not in ("HEALTHY", "WARNING", "DANGER"):
            action = "HEALTHY"
            
        confidence = float(parsed.get("confidence", 0.5))
        diagnosis = parsed.get("diagnosis", resp.get("error") or "No diagnosis available")
        suggested_action = parsed.get("suggested_action", "NONE").upper()
        
        # In V2 baseline phase prior to Task A statistical approval, executed_action is advisory (NONE)
        executed_action = "NONE"

        # 3. Log to llm_guardian_decisions DB (Guaranteed atomic WAL connection)
        now_utc = datetime.now(timezone.utc).isoformat()
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("""
                    INSERT INTO llm_guardian_decisions (
                        ts, symbol, position_side, entry_price, current_price, unrealized_pnl_pct,
                        action, confidence, diagnosis, suggested_action, executed_action,
                        prompt_tokens, completion_tokens, latency_s, model_version, prompt_hash,
                        raw_response, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    now_utc, symbol, side, entry_price, current_price, pnl_pct,
                    action, confidence, diagnosis, suggested_action, executed_action,
                    resp.get("prompt_tokens", 0), resp.get("completion_tokens", 0),
                    resp.get("latency_s", 0.0), resp.get("model_version", self.client.model),
                    self.prompt_hash, resp.get("raw_content", ""), now_utc
                ))
        except Exception as e:
            print(f"[LLMPositionGuardian] DB Insert Error: {e}")

        print(f"[Guardian 5m] {symbol} {side} => 【{action}】 (Conf: {confidence:.2f}, Latency: {resp.get('latency_s')}s)")
        print(f"   Diagnosis: {diagnosis}")

        return {
            "symbol": symbol,
            "action": action,
            "confidence": confidence,
            "diagnosis": diagnosis,
            "suggested_action": suggested_action,
            "executed_action": executed_action,
            "latency_s": resp.get("latency_s", 0.0)
        }
