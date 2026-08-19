# -*- coding: utf-8 -*-
"""
动态标的池扫描与市场状态检测器 (Dynamic Universe Scanner & Regime Detector)
======================================================================
核心功能:
1. 每日 13:00 UTC 自动扫描全币安 USDT-M 合约资产。
2. 四维量化评分体系:
   - 波动率门槛 (Volatility Intensity): ATR_20% >= 3.0%
   - 流动性安全 (Liquidity Guard): 24h 成交量 >= $30M USDT
   - 美股时段能量比 (Session Energy Ratio): 13:00-16:00 UTC 成交占比 >= 1.5x 基准
   - 动量与趋势强度 (Trend Strength): 24h 涨跌幅与均线发散度
3. 输出:
   - 优选标的白名单 (Top-N Candidates) 与 建议仓位权重
   - 全局市场状态判定 (Regime Status: EXPANSION / NORMAL / COMPRESSED_CHOP)
4. 审计入库: 持久化写入 alpha_os.db 的 universe_daily_snapshot 表。
"""

import os
import sys
import time
import sqlite3
import datetime
from typing import List, Dict, Tuple, Optional
import numpy as np
import pandas as pd
import ccxt

class UniverseScanner:
    def __init__(
        self,
        db_path: str = 'd:/XNLH/data/alpha_os.db',
        min_24h_volume_usd: float = 20_000_000,   # 最低 2000 万 USDT 日成交
        min_atr_pct: float = 2.5,                 # 最低 2.5% ATR 波动率
        min_session_energy_ratio: float = 1.2,    # 美股时段能量倍率
        top_n: int = 3                            # 优选前 N 个标的
    ):
        self.db_path = db_path if os.path.exists(db_path) else '/opt/xnlh/data/alpha_os.db'
        self.min_volume = min_24h_volume_usd
        self.min_atr = min_atr_pct
        self.min_session_energy = min_session_energy_ratio
        self.top_n = top_n
        self._init_db()

    def _init_db(self):
        """确保数据库快照表存在"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS universe_daily_snapshot (
                    scan_ts TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    rank INTEGER NOT NULL,
                    composite_score REAL NOT NULL,
                    atr_pct REAL NOT NULL,
                    volume_24h REAL NOT NULL,
                    session_energy_ratio REAL NOT NULL,
                    trend_24h_pct REAL NOT NULL,
                    regime_tier TEXT NOT NULL,
                    recommended_weight REAL NOT NULL,
                    PRIMARY KEY (scan_ts, symbol)
                )
            """)
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[UniverseScanner] DB Init Warning: {e}")

    def fetch_market_candidates(self, ex: ccxt.Exchange) -> List[Dict]:
        """拉取全市场活跃合约行情数据"""
        print("[UniverseScanner] Fetching 24h tickers from Binance USDT-M Futures...")
        tickers = ex.fetch_tickers()
        candidates = []
        
        for sym, t in tickers.items():
            if not sym.endswith('/USDT:USDT'):
                continue
            # 过滤日成交量不足的标的
            vol = t.get('quoteVolume', 0.0) or 0.0
            if vol < self.min_volume:
                continue
            
            candidates.append({
                'symbol': sym,
                'clean_sym': sym.split('/')[0],
                'last': t.get('last', 0.0) or 0.0,
                'change_24h': t.get('percentage', 0.0) or 0.0,
                'volume_usd': vol,
                'high_24h': t.get('high', 0.0) or 0.0,
                'low_24h': t.get('low', 0.0) or 0.0,
            })
            
        print(f"[UniverseScanner] Found {len(candidates)} liquid candidates with > ${self.min_volume/1e6:.0f}M volume.")
        return candidates

    def evaluate_symbol(self, ex: ccxt.Exchange, sym_info: Dict) -> Optional[Dict]:
        """对单个候选标的进行四维微观结构评分"""
        sym = sym_info['symbol']
        try:
            # 拉取最近 48 根 1H K线进行时段与波动率分析
            ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', limit=48)
            if len(ohlcv) < 30:
                return None
                
            df = pd.DataFrame(ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
            df['ts'] = pd.to_datetime(df['ts'], unit='ms', utc=True)
            df.set_index('ts', inplace=True)
            
            # 1. 真实波动率 (ATR_20 %)
            high = df['high']
            low = df['low']
            close = df['close']
            tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
            atr_20 = tr.rolling(20).mean().iloc[-1]
            last_price = df['close'].iloc[-1]
            atr_pct = (atr_20 / (last_price + 1e-8)) * 100.0
            
            # 2. 美股开盘时段能量聚焦度 (13:00 - 16:00 UTC)
            df['hour'] = df.index.hour
            us_session_mask = df['hour'].isin([13, 14, 15, 16])
            
            # 平均每小时成交量对比
            us_hourly_vol = df[us_session_mask]['volume'].mean() if us_session_mask.sum() > 0 else 0.0
            other_hourly_vol = df[~us_session_mask]['volume'].mean() if (~us_session_mask).sum() > 0 else 1.0
            session_energy_ratio = (us_hourly_vol / (other_hourly_vol + 1e-8))
            
            # 3. 24h 趋势发散度
            trend_24h = (df['close'].iloc[-1] / df['close'].iloc[-24] - 1.0) * 100.0 if len(df) >= 24 else sym_info['change_24h']
            
            # 4. 综合打分公式 (Composite Score)
            # 权重: 波动率 35%, 流动性 25%, 美股时段能量 25%, 趋势强度 15%
            vol_score = min(atr_pct / 4.0, 2.5) * 35.0
            liq_score = min(np.log10(max(sym_info['volume_usd'], 1e6)) / 8.0, 1.5) * 25.0
            energy_score = min(session_energy_ratio / 1.5, 2.5) * 25.0
            mom_score = min(abs(trend_24h) / 5.0, 2.0) * 15.0
            
            composite_score = vol_score + liq_score + energy_score + mom_score
            
            # 状态分级 (Regime Tier)
            if atr_pct >= 3.0 and session_energy_ratio >= 1.3:
                tier = 'TIER_1_PRIME'
            elif atr_pct >= 2.2 and sym_info['volume_usd'] >= 50_000_000:
                tier = 'TIER_2_LIQUID'
            elif atr_pct < 1.8:
                tier = 'REJECT_LOW_VOL'
            else:
                tier = 'TIER_3_NORMAL'
                
            return {
                'symbol': sym,
                'clean_sym': sym_info['clean_sym'],
                'last_price': last_price,
                'composite_score': round(composite_score, 2),
                'atr_pct': round(atr_pct, 2),
                'volume_usd': sym_info['volume_usd'],
                'session_energy_ratio': round(session_energy_ratio, 2),
                'trend_24h_pct': round(trend_24h, 2),
                'regime_tier': tier
            }
        except Exception as e:
            return None

    def run_scan(self, ex: Optional[ccxt.Exchange] = None) -> Tuple[pd.DataFrame, str]:
        """执行完整扫描并返回排序后的推荐标的池与全局状态"""
        if ex is None:
            ex = ccxt.binance({'options': {'defaultType': 'future'}})
            
        candidates = self.fetch_market_candidates(ex)
        evaluated = []
        
        print(f"[UniverseScanner] Analyzing microstructure for {len(candidates)} candidates...")
        for c in candidates:
            res = self.evaluate_symbol(ex, c)
            if res:
                evaluated.append(res)
            time.sleep(0.02)
            
        df_res = pd.DataFrame(evaluated)
        if df_res.empty:
            return pd.DataFrame(), 'REGIME_COMPRESSED_CHOP'
            
        # 排序
        df_res.sort_values(by='composite_score', ascending=False, inplace=True)
        df_res.reset_index(drop=True, inplace=True)
        df_res['rank'] = df_res.index + 1
        
        # 过滤合格标的
        qualified = df_res[df_res['regime_tier'].isin(['TIER_1_PRIME', 'TIER_2_LIQUID'])].copy()
        
        # 全局市场状态评估 (Regime Detection)
        top_avg_atr = df_res.head(10)['atr_pct'].mean()
        prime_count = len(df_res[df_res['regime_tier'] == 'TIER_1_PRIME'])
        
        if top_avg_atr >= 3.2 and prime_count >= 3:
            global_regime = 'REGIME_EXPANSION (高波动主升/动量黄金期)'
        elif top_avg_atr >= 2.2:
            global_regime = 'REGIME_NORMAL (正常震荡与分化期)'
        else:
            global_regime = 'REGIME_COMPRESSED_CHOP (低波动极度死水期)'
            
        # 分配推荐仓位
        df_res['recommended_weight'] = 0.0
        if not qualified.empty:
            top_df = qualified.head(self.top_n)
            # 按分数归一化权重
            scores = top_df['composite_score'].values
            weights = scores / scores.sum()
            df_res.loc[top_df.index, 'recommended_weight'] = np.round(weights, 2)
            
        # 持久化入库
        self._persist_snapshot(df_res.head(20))
        return df_res, global_regime

    def _persist_snapshot(self, df_top: pd.DataFrame):
        """将扫描结果写入 SQLite 数据库"""
        try:
            conn = sqlite3.connect(self.db_path)
            now_utc = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            for _, r in df_top.iterrows():
                conn.execute("""
                    INSERT OR REPLACE INTO universe_daily_snapshot (
                        scan_ts, symbol, rank, composite_score, atr_pct,
                        volume_24h, session_energy_ratio, trend_24h_pct,
                        regime_tier, recommended_weight
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    now_utc, r['clean_sym'], int(r['rank']), float(r['composite_score']),
                    float(r['atr_pct']), float(r['volume_usd']), float(r['session_energy_ratio']),
                    float(r['trend_24h_pct']), str(r['regime_tier']), float(r['recommended_weight'])
                ))
            conn.commit()
            conn.close()
            print(f"[UniverseScanner] Saved {len(df_top)} universe ranks to DB at {now_utc} UTC.")
        except Exception as e:
            print(f"[UniverseScanner] DB Save Error: {e}")
