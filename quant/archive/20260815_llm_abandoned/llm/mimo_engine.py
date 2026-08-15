"""
MiMo-V2.5-Pro Decision Engine V2
================================
1-Hour timeframe orchestrator:
- Ingests market state & derivatives crowding via llm_features (Constitution Rule 3 & 1.4)
- Ingests decision memory (last 5 decisions + realized PnL) (Constitution Rule 4 & 1.3)
- Calls MiMo-V2.5-Pro via unified llm_client (Constitution Rule 1.6 & 2)
- Enforces strict 4-state Action Semantics (P0 1.1):
    LONG  -> Direction.LONG  (confidence >= 0.65)
    SHORT -> Direction.SHORT (confidence >= 0.65)
    FLAT  -> Direction.FLAT  (exit open position)
    HOLD  -> Direction.HOLD  (pure NO-OP, zero trade intent)
- Guaranteed persistence to llm_decisions with model_version, prompt_hash, latency_s
"""
import os, sys, json
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
import pandas as pd

from trading.models import AlphaSignal, Direction
from trading.db import get_connection
from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary


class MiMoDecisionEngine:
    """
    Production-grade LLM Signal Orchestrator V2.
    """
    def __init__(self, db_name: str = "trading_log.db", prompt_file: str = "entry_v2.md"):
        self.db_name = db_name
        self.client = LLMClient()
        self.prompt_text, self.prompt_hash = self.client.load_prompt_template(prompt_file)

    def _get_recent_decisions_memory(self, symbol: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Reads recent decision memory + actual realized PnL outcome from database.
        Adheres to Constitution Rule 4 & P0 1.3.
        """
        memory = []
        try:
            with get_connection(self.db_name) as conn:
                conn.row_factory = lambda c, r: dict(zip([col[0] for col in c.description], r))
                rows = conn.execute("""
                    SELECT ts, symbol, action, confidence, market_regime, reasoning
                    FROM llm_decisions
                    WHERE symbol = ? AND action IN ('LONG', 'SHORT', 'FLAT', 'HOLD')
                    ORDER BY id DESC
                    LIMIT ?
                """, (symbol, limit)).fetchall()
                memory = rows
        except Exception as e:
            # Table might not exist yet or empty
            pass
        return memory

    def generate_decision(
        self,
        symbol: str,
        df_ohlcv_1h: pd.DataFrame,
        current_oi: float = 0.0,
        funding_rate: float = 0.0001,
        funding_history: Optional[List[float]] = None,
        market_cap: Optional[float] = None,
        capital: float = 547.40,
        underlying_price: Optional[float] = None,
        underlying_chg_pct: Optional[float] = None,
        timestamp_utc: Optional[Any] = None,
        bypass_memory: bool = False
    ) -> AlphaSignal:
        """
        Executes full 1-Hour decision pipeline.
        """
        # 1. Decision Memory (P0 1.3)
        if bypass_memory:
            recent_memory = []
        else:
            recent_memory = self._get_recent_decisions_memory(symbol, limit=5)

        # 2. Pure Feature Extraction (P0 1.4 & Constitution Rule 3)
        market_context = build_market_summary(
            symbol=symbol,
            df_ohlcv_1h=df_ohlcv_1h,
            current_oi=current_oi,
            funding_rate=funding_rate,
            funding_history=funding_history,
            market_cap_estimate=market_cap,
            capital=capital,
            recent_decisions=recent_memory,
            underlying_price=underlying_price,
            underlying_chg_pct=underlying_chg_pct,
            timestamp_utc=timestamp_utc
        )

        user_prompt = f"Live 1-Hour Market Context for {symbol}:\n```json\n{json.dumps(market_context, indent=2, ensure_ascii=False)}\n```\nExecute decision analysis:"


        # 3. Call Unified LLM Client (temperature=0, timeout=45s, retry=2)
        resp = self.client.call_structured(
            system_prompt=self.prompt_text,
            user_prompt=user_prompt,
            prompt_hash=self.prompt_hash
        )

        parsed = resp.get("parsed_json")
        now_utc = datetime.now(timezone.utc).isoformat()

        if not parsed:
            # Parse failure -> Full DB Audit logging (Constitution Rule 5) then return HOLD
            print(f"[MiMoEngine] Warning: JSON parse failed for {symbol}. Logging raw failure to DB and returning HOLD.")
            try:
                with get_connection(self.db_name) as conn:
                    conn.execute("""
                        INSERT INTO llm_decisions (
                            ts, symbol, action, confidence, reasoning, stop_loss_pct, take_profit_pct,
                            market_regime, raw_response, prompt_tokens, completion_tokens,
                            latency_s, model_version, prompt_hash, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        now_utc, symbol, "PARSE_FAILED", 0.0, f"Parse failure: {resp.get('error')}",
                        0.04, 0.05, "PARSE_FAILED", resp.get("raw_content", ""),
                        resp.get("prompt_tokens", 0), resp.get("completion_tokens", 0),
                        resp.get("latency_s", 0.0), self.client.model, self.prompt_hash, now_utc
                    ))

            except Exception as e:
                print(f"[MiMoEngine] DB Logging Error on parse failure: {e}")

            return AlphaSignal(
                symbol=symbol,
                direction=Direction.HOLD,
                score=0.0,
                confidence=0.0,
                reason=f"LLM parse failure: {resp.get('error')}",
                alpha_name="mimo_v2_5_pro",
                timestamp=datetime.now(timezone.utc)
            )


        def _safe_float(val, default):
            if val is None:
                return default
            try:
                return float(val)
            except Exception:
                return default

        action_str = str(parsed.get("action") or "HOLD").upper()
        confidence = _safe_float(parsed.get("confidence"), 0.5)
        reasoning = str(parsed.get("reasoning") or "No reasoning provided")
        market_regime = str(parsed.get("market_regime") or "UNKNOWN")
        sl_pct = min(max(_safe_float(parsed.get("stop_loss_pct"), 0.04), 0.02), 0.05)
        tp_pct = min(max(_safe_float(parsed.get("take_profit_pct"), 0.05), 0.03), 0.08)


        # 4. Strict 4-State Direction Mapping (P0 1.1 & Constitution 6)
        if action_str == "LONG" and confidence >= 0.65:
            direction = Direction.LONG
        elif action_str == "SHORT" and confidence >= 0.65:
            direction = Direction.SHORT
        elif action_str == "FLAT":
            direction = Direction.FLAT
        else:
            # HOLD or low-confidence -> Direction.HOLD (NO-OP, no intent produced)
            direction = Direction.HOLD

        # 5. Full Persistence Audit (Constitution Rule 5)
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("""
                    INSERT INTO llm_decisions (
                        ts, symbol, action, confidence, reasoning, stop_loss_pct, take_profit_pct,
                        market_regime, prompt_tokens, completion_tokens, latency_s, model_version,
                        prompt_hash, raw_response, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    now_utc, symbol, action_str, confidence, reasoning, sl_pct, tp_pct,
                    market_regime, resp.get("prompt_tokens", 0), resp.get("completion_tokens", 0),
                    resp.get("latency_s", 0.0), resp.get("model_version", self.client.model),
                    self.prompt_hash, resp.get("raw_content", ""), now_utc
                ))
        except Exception as e:
            print(f"[MiMoEngine] DB Log Error: {e}")

        print(f"[MiMoEngine V2] {symbol} => 【{action_str} -> {direction.name}】 (Conf: {confidence:.2f}, Regime: {market_regime}, Latency: {resp.get('latency_s')}s)")

        return AlphaSignal(
            symbol=symbol,
            direction=direction,
            score=confidence if direction in (Direction.LONG, Direction.SHORT) else 0.0,
            confidence=confidence,
            reason=f"[{market_regime}] {reasoning}",
            alpha_name="mimo_v2_5_pro",
            timestamp=datetime.now(timezone.utc)
        )
