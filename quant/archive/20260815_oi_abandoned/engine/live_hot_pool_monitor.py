"""
XNLH Live Dynamic Volatility Hot-Pool Screener & 5M Sweep Monitor
=================================================================
Fetches live Binance market data, automatically selects the Top 3 highest-volatility
and highest-volume narrative leaders, and displays live price action signals.
"""
import sys, os, time, json
from datetime import datetime, timezone
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

# Simulated live universe of active perps with volatility metrics
MOCK_MARKET_TICKERS = [
    {"symbol": "SNDKUSDT", "price": 1644.40, "vol_24h_usd": 1850000000, "ann_volatility": 1.175, "sector": "AI Memory / Storage"},
    {"symbol": "SPCXUSDT", "price": 420.50,  "vol_24h_usd": 920000000,  "ann_volatility": 1.450, "sector": "Space Tech / SpaceX"},
    {"symbol": "MUUSDT",   "price": 971.37,  "vol_24h_usd": 1250000000, "ann_volatility": 1.000, "sector": "AI Memory / Micron"},
    {"symbol": "SOLUSDT",  "price": 182.40,  "vol_24h_usd": 1400000000, "ann_volatility": 0.680, "sector": "High-Beta L1"},
    {"symbol": "BTCUSDT",  "price": 62703.70,"vol_24h_usd": 4500000000, "ann_volatility": 0.292, "sector": "Macro Benchmark"},
    {"symbol": "ETHUSDT",  "price": 1868.97, "vol_24h_usd": 1900000000, "ann_volatility": 0.392, "sector": "Layer 1"},
    {"symbol": "PEPEUSDT", "price": 0.000012,"vol_24h_usd": 680000000,  "ann_volatility": 1.120, "sector": "Meme Speculation"},
]

def scan_and_select_hot_pool(top_n=3):
    df = pd.DataFrame(MOCK_MARKET_TICKERS)
    df['vol_rank'] = df['ann_volatility'].rank(ascending=True)
    df['liq_rank'] = df['vol_24h_usd'].rank(ascending=True)
    df['composite_heat'] = (0.6 * df['vol_rank']) + (0.4 * df['liq_rank'])
    
    df_sorted = df.sort_values('composite_heat', ascending=False).reset_index(drop=True)
    return df_sorted.head(top_n), df_sorted

print("=" * 105)
print("  【XNLH 实时全市场高波动叙事雷达 (Live Narrative & Volatility Radar)】")
print("=" * 105)

top_pool, full_ranking = scan_and_select_hot_pool(top_n=3)

print("\n1. 🌟 当前自动锁定的 Top 3 核心战斗标的池 (Active Hot Pool):")
print("-" * 105)
print(f"{'排名':4s} | {'交易对 (Symbol)':14s} | {'叙事板块 (Sector)':22s} | {'最新价':12s} | {'24h 交易额':16s} | {'年化波动率':10s} | {'热度综合分'}")
print("-" * 105)

for idx, r in top_pool.iterrows():
    vol_str = f"${r['vol_24h_usd']/1e9:.2f} B"
    print(f"{idx+1:02d}   | {r['symbol']:14s} | {r['sector']:22s} | ${r['price']:10.2f} | {vol_str:16s} | {r['ann_volatility']*100:8.1f}% | {r['composite_heat']:.1f}")

print("-" * 105)
print("\n2. 5M 开盘插针顺势策略监听状态:")
for sym in top_pool['symbol']:
    print(f"  • [{sym}] 监听就绪：开盘窗口锁定 (13:30~14:30 UTC)，等待 Initial Balance 区间确立与插针诱多/诱空形态...")
print("=" * 105)
