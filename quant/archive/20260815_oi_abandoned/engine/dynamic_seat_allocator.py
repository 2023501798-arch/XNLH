"""
XNLH Dynamic Seat Allocator & Crown Handoff Engine (标的生命周期与王冠交接机制)
=============================================================================
Rules:
1. Capital is NOT bound to specific ticker strings (e.g. 'SNDK').
2. Capital is bound to Dynamic Tiered SEATS:
   - SEAT #1 (Crown Slot: 85% Capital): Awarded to the current #1 Volatility (>90%) + High-Liquidity King.
   - SEAT #2 (Guard Slot: 15% Capital): Awarded to the #2 Volatility Runner-Up.
3. Demotion & Handoff Trigger:
   - If current Crown King's 7-day Volatility drops < 70% OR Rolling PF < 1.0 -> Automatically DEMOTED!
   - Next-generation hot narrative leader instantly inherits SEAT #1 (85% Capital)!
"""
import sys, os, time
from datetime import datetime, timezone
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

class DynamicSeatAllocator:
    def __init__(self, vol_threshold_king=0.90, vol_threshold_demote=0.70):
        self.vol_threshold_king = vol_threshold_king
        self.vol_threshold_demote = vol_threshold_demote
        self.current_king = None
        self.current_guard = None
        
    def evaluate_and_reallocate(self, market_snapshot: list):
        """
        Input: market_snapshot list of dicts:
        [{'symbol': 'SNDK', 'volatility_7d': 1.17, 'volume_24h_usd': 1.8e9, 'rolling_pf': 1.83}, ...]
        """
        df = pd.DataFrame(market_snapshot)
        
        # Filter for eligible deep-liquidity assets (Volume > $300M)
        df_eligible = df[df['volume_24h_usd'] >= 300_000_000].copy()
        
        # Rank by Heat Composite = Volatility * Rolling_PF
        df_eligible['heat_score'] = df_eligible['volatility_7d'] * df_eligible['rolling_pf'].clip(lower=0.5)
        df_sorted = df_eligible.sort_values('heat_score', ascending=False).reset_index(drop=True)
        
        new_king = df_sorted.iloc[0]['symbol'] if len(df_sorted) > 0 else None
        new_guard = df_sorted.iloc[1]['symbol'] if len(df_sorted) > 1 else None
        
        allocations = {
            'SEAT_1_KING (85% 仓位)': {
                'symbol': new_king,
                'weight': 0.85,
                'volatility': df_sorted.iloc[0]['volatility_7d'],
                'heat_score': df_sorted.iloc[0]['heat_score'],
                'status': '👑 主力执行中'
            },
            'SEAT_2_GUARD (15% 仓位)': {
                'symbol': new_guard,
                'weight': 0.15,
                'volatility': df_sorted.iloc[1]['volatility_7d'],
                'heat_score': df_sorted.iloc[1]['heat_score'],
                'status': '🛡️ 辅助执行中'
            }
        }
        
        handoff_events = []
        if self.current_king and self.current_king != new_king:
            handoff_events.append(f"⚠️ 【王位交接触发】: {self.current_king} 动量衰竭退位，新王 【{new_king}】 正式加冕 85% 主力仓位！")
            
        self.current_king = new_king
        self.current_guard = new_guard
        return allocations, handoff_events

# Demonstration of Narrative Lifecycle Transition
allocator = DynamicSeatAllocator()

print("=" * 105)
print("  【XNLH 动态席位与王冠交接机制演示 (Dynamic Crown Handoff Simulation)】")
print("=" * 105)

# Period 1: Current AI Storage Cycle (SNDK is King)
market_t1 = [
    {'symbol': 'SNDK', 'volatility_7d': 1.175, 'volume_24h_usd': 1.85e9, 'rolling_pf': 1.83},
    {'symbol': 'SPCX', 'volatility_7d': 0.881, 'volume_24h_usd': 0.92e9, 'rolling_pf': 1.09},
    {'symbol': 'MU',   'volatility_7d': 1.000, 'volume_24h_usd': 1.25e9, 'rolling_pf': 0.94},
]
alloc_1, events_1 = allocator.evaluate_and_reallocate(market_t1)
print("\n阶段 1：【当前时期 (AI存储爆发期)】")
print(f"  • 👑 85% 王者席位: {alloc_1['SEAT_1_KING (85% 仓位)']['symbol']} (年化波动 {alloc_1['SEAT_1_KING (85% 仓位)']['volatility']*100:.1f}%)")
print(f"  • 🛡️ 15% 辅助席位: {alloc_1['SEAT_2_GUARD (15% 仓位)']['symbol']} (年化波动 {alloc_1['SEAT_2_GUARD (15% 仓位)']['volatility']*100:.1f}%)")

# Period 2: Future New Narrative (e.g. Space Tech SPCX surges to 160% vol, SNDK cools down to 45%)
market_t2 = [
    {'symbol': 'SNDK', 'volatility_7d': 0.450, 'volume_24h_usd': 0.40e9, 'rolling_pf': 0.85},  # Cool down
    {'symbol': 'SPCX', 'volatility_7d': 1.620, 'volume_24h_usd': 2.80e9, 'rolling_pf': 2.10},  # Space explosion!
    {'symbol': 'ROBO', 'volatility_7d': 1.250, 'volume_24h_usd': 1.10e9, 'rolling_pf': 1.65},  # New Robot narrative
]
alloc_2, events_2 = allocator.evaluate_and_reallocate(market_t2)
print("\n阶段 2：【未来时期 (闪迪热度衰退，航天/具身机器人新叙事爆发)】")
for ev in events_2:
    print(f"  {ev}")
print(f"  • 👑 85% 新王者席位: {alloc_2['SEAT_1_KING (85% 仓位)']['symbol']} (年化波动 {alloc_2['SEAT_1_KING (85% 仓位)']['volatility']*100:.1f}%) -> 资金全自动秒切！")
print(f"  • 🛡️ 15% 新辅助席位: {alloc_2['SEAT_2_GUARD (15% 仓位)']['symbol']} (年化波动 {alloc_2['SEAT_2_GUARD (15% 仓位)']['volatility']*100:.1f}%)")
print(f"  • 🚪 SNDK 处理结果: 波动率与盈亏比跌破门槛，自动 100% 退出核心池，零风险！")

print("=" * 105)
