"""
Task B: Shadow Mode Parallel Runner (LLM vs Random Baseline)
============================================================
Dual-Ledger Shadow Verification Engine:
- Ledger 1 (LLM Strategy): Generates decisions via MiMo-V2.5-Pro (mimo_engine.py).
- Ledger 2 (Random Baseline): Identical universe, sizing, risk, but random direction with fixed seed (42).
- Tracks equity curves, PnL, win rates, and 95% Confidence Interval difference.
- Zero live real capital risk during the 6-week observation period.
"""
import os, sys, time, sqlite3, json
from datetime import datetime, timezone
import pandas as pd
import numpy as np

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from trading.models import Direction, AlphaSignal
from llm.mimo_engine import MiMoDecisionEngine
from trading.db import get_connection

class ShadowDualRunner:
    def __init__(self, random_seed: int = 42, initial_capital: float = 547.40):
        self.rng = np.random.default_rng(random_seed)
        self.initial_capital = initial_capital
        self.symbols = ['SNDK', 'MU', 'BTC', 'ETH']
        self.engine = MiMoDecisionEngine()
        self.db_name = "trading_log.db"
        self._ensure_shadow_tables()

    def _ensure_shadow_tables(self):
        """Creates tables for dual-ledger shadow tracking."""
        with get_connection(self.db_name) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS shadow_llm_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL,
                    pnl_pct REAL,
                    confidence REAL,
                    reasoning TEXT,
                    created_at TEXT NOT NULL
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS shadow_random_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL,
                    pnl_pct REAL,
                    seed INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)

    def execute_cycle(self, df_dict: dict):
        """
        Executes one shadow cycle across the active universe:
        - Evaluates MiMo signal
        - Generates paired random signal
        """
        now_utc = datetime.now(timezone.utc).isoformat()

        for sym in self.symbols:
            if sym not in df_dict or df_dict[sym].empty:
                continue
            df_sym = df_dict[sym]
            curr_p = float(df_sym['close'].iloc[-1])

            # 1. LLM Decision
            sig = self.engine.generate_decision(sym, df_sym, capital=self.initial_capital)

            # 2. Random Baseline Decision (Fixed seed stream)
            rand_choice = self.rng.choice([Direction.LONG, Direction.SHORT, Direction.HOLD], p=[0.35, 0.35, 0.30])

            # Record to respective shadow ledgers if actionable signal produced
            if sig.direction in (Direction.LONG, Direction.SHORT):
                with get_connection(self.db_name) as conn:
                    conn.execute("""
                        INSERT INTO shadow_llm_trades (
                            ts, symbol, direction, entry_price, confidence, reasoning, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (now_utc, sym, sig.direction.name, curr_p, sig.confidence, sig.reason, now_utc))

            if rand_choice in (Direction.LONG, Direction.SHORT):
                with get_connection(self.db_name) as conn:
                    conn.execute("""
                        INSERT INTO shadow_random_trades (
                            ts, symbol, direction, entry_price, seed, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                    """, (now_utc, sym, rand_choice.name, curr_p, 42, now_utc))

    def compute_comparative_stats(self) -> dict:
        """
        Calculates comparative performance between LLM ledger and Random Baseline ledger.
        """
        with get_connection(self.db_name) as conn:
            df_llm = pd.read_sql("SELECT * FROM shadow_llm_trades WHERE pnl_pct IS NOT NULL", conn)
            df_rand = pd.read_sql("SELECT * FROM shadow_random_trades WHERE pnl_pct IS NOT NULL", conn)

        n_llm = len(df_llm)
        n_rand = len(df_rand)

        exp_llm = float(df_llm['pnl_pct'].mean()) if n_llm > 0 else 0.0
        exp_rand = float(df_rand['pnl_pct'].mean()) if n_rand > 0 else 0.0

        diff = exp_llm - exp_rand
        # 95% Confidence Interval for Difference of Means
        if n_llm >= 5 and n_rand >= 5:
            se = np.sqrt(df_llm['pnl_pct'].var() / n_llm + df_rand['pnl_pct'].var() / n_rand)
            ci_low = diff - 1.96 * se
            ci_high = diff + 1.96 * se
        else:
            ci_low, ci_high = -999.0, 999.0

        return {
            "llm_sample_count": n_llm,
            "random_sample_count": n_rand,
            "llm_mean_expectancy_pct": round(exp_llm, 2),
            "random_mean_expectancy_pct": round(exp_rand, 2),
            "expectancy_diff": round(diff, 2),
            "ci_95_diff": (round(ci_low, 2), round(ci_high, 2)),
            "pass_criteria_samples_met": n_llm >= 40,
            "pass_criteria_expectancy_met": exp_llm > 0,
            "pass_criteria_alpha_significance": ci_low > 0
        }
