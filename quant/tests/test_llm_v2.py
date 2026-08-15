"""
Unit Tests for XNLH LLM Trading Engine V2
=========================================
Verifies all Section 8 code-level acceptance criteria.
"""
import sys, os, unittest, json, tempfile, sqlite3
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone
import pandas as pd
import numpy as np

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from trading.models import Direction, AlphaSignal, PortfolioTarget, TradeIntent
from llm.llm_features import build_market_summary, build_guardian_micro_summary, calculate_atr_pct
from llm.llm_client import LLMClient
from llm.mimo_engine import MiMoDecisionEngine
from llm.llm_guardian import LLMPositionGuardian
from trading.risk import RiskController


class TestLLMEngineV2(unittest.TestCase):

    def setUp(self):
        # Create a deterministic fixed 30-bar DataFrame
        dates = pd.date_range("2026-08-01", periods=30, freq="1h")
        self.df_test = pd.DataFrame({
            "ts": [d.strftime("%Y-%m-%d %H:%M:%S") for d in dates],
            "open": np.linspace(100, 115, 30),
            "high": np.linspace(102, 118, 30),
            "low": np.linspace(99, 114, 30),
            "close": np.linspace(101, 116, 30),
            "volume": np.linspace(1000, 2000, 30)
        })

    def test_01_llm_features_pure_function(self):
        """Test 1: llm_features is a deterministic pure function with no oi_chg fields."""
        summary1 = build_market_summary("SNDK", self.df_test, current_oi=500000.0, funding_rate=0.0001)
        summary2 = build_market_summary("SNDK", self.df_test, current_oi=500000.0, funding_rate=0.0001)
        
        # Must be identical
        self.assertEqual(summary1, summary2)
        # Check required fields
        self.assertEqual(summary1["symbol"], "SNDK")
        self.assertIn("price_changes", summary1)
        self.assertIn("derivatives_crowding", summary1)
        # Check forbidden poisonous OI change fields are NOT present
        self.assertNotIn("oi_chg_1h", summary1)
        self.assertNotIn("oi_chg_6h", summary1)
        self.assertNotIn("oi_chg_24h", summary1)
        self.assertEqual(summary1["derivatives_crowding"]["nominal_open_interest_usd"], 500000.0)

    def test_02_hold_produces_no_intent(self):
        """Test 2: HOLD four-state semantic produces ZERO trade intent in risk controller and engine."""
        risk = RiskController()
        
        # Pass a HOLD target
        target_hold = PortfolioTarget(
            symbol="SNDK",
            direction=Direction.HOLD,
            weight=0.3,
            score=0.0,
            confidence=0.5,
            alpha_name="mimo_v2_5_pro"
        )
        
        approved = risk.approve([target_hold])
        # Assert that HOLD is completely skipped and produces NO intent
        self.assertEqual(len(approved), 0, "HOLD target must NOT produce any TradeIntent")

    def test_03_flat_produces_exit_intent(self):
        """Test 3: FLAT produces exit intent when position exists."""
        risk = RiskController()
        target_flat = PortfolioTarget(
            symbol="SNDK",
            direction=Direction.FLAT,
            weight=0.0,
            score=0.0,
            confidence=1.0,
            alpha_name="mimo_v2_5_pro"
        )
        
        approved = risk.approve([target_flat], current_positions={"SNDK": {"side": "long", "size": 1.0}})
        self.assertEqual(len(approved), 1)
        self.assertEqual(approved[0].direction, Direction.FLAT)
        self.assertEqual(approved[0].reason, "Signal FLAT - exit")

    def test_04_json_parse_failure_yields_hold(self):
        """Test 4: Malformed LLM response yields Direction.HOLD (no exception, no crash)."""
        engine = MiMoDecisionEngine()
        
        with patch.object(LLMClient, 'call_structured') as mock_call:
            mock_call.return_value = {
                "parsed_json": None,
                "raw_content": "Random unparseable garbage output",
                "reasoning_content": "",
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_cost_usd": 0.0001,
                "latency_s": 1.2,
                "model_version": "mimo-v2.5-pro",
                "prompt_hash": "test_hash",
                "error": "JSON parse failed"
            }
            
            sig = engine.generate_decision("SNDK", self.df_test)
            self.assertEqual(sig.direction, Direction.HOLD)
            self.assertEqual(sig.confidence, 0.0)
            self.assertIn("parse failure", sig.reason)

    def test_05_prompt_loading_and_hashing(self):
        """Test 5: Prompts load from prompts/ directory and generate SHA256 hashes."""
        client = LLMClient()
        content_entry, hash_entry = client.load_prompt_template("entry_v1.md")
        content_guard, hash_guard = client.load_prompt_template("guardian_v1.md")
        
        self.assertGreater(len(content_entry), 50)
        self.assertGreater(len(content_guard), 50)
        self.assertEqual(len(hash_entry), 16)
        self.assertEqual(len(hash_guard), 16)
        
        # Verify reference note disclaimer exists
        self.assertIn("Historical reference notes (unverified, advisory only)", content_entry)
        self.assertNotIn("You must NOT wait for the -3% hard stop loss", content_guard)


if __name__ == '__main__':
    unittest.main()
