# -*- coding: utf-8 -*-
"""
统一选标控制器 (Universe Selector) — v3.0 金字塔版
=======================================================
两层金字塔选股:
  第一层: 94 只美股 → SectorRadar 算行业动量 → 选 Top 2 板块
  第二层: Top 2 板块中的币安可交易标的 → PremarketScanner + StockRanker → Top 5

每日美股开盘前 12:59 UTC (盘前 30 分钟) 一站式调用。
"""

import os
import sys
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from .taxonomy import UniverseTaxonomy
from .sector_radar import SectorRadar
from .premarket_scanner import PremarketScanner
from .stock_ranker import StockRanker
from .position_sizer import PositionSizer

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from data.market_calendar import MarketCalendar

# v3.0: 统一数据源路径 — 从环境变量读取
_DATA_DIR = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
DEFAULT_BINANCE_DB = os.path.join(_DATA_DIR, 'market_universe_4m.db')
DEFAULT_US_DB = os.path.join(_DATA_DIR, 'us_market_100_universe.db')


class UniverseSelector:
    def __init__(self, binance_db=DEFAULT_BINANCE_DB, us_db=DEFAULT_US_DB):
        self.taxonomy = UniverseTaxonomy()
        self.sector_radar = SectorRadar(taxonomy=self.taxonomy, db_path=us_db)
        self.binance_db = binance_db
        self.us_db = us_db
        self._load_market_data()

    def _load_market_data(self):
        """加载两个数据源: 美股日线 (宏观) + 币安 1H (执行)"""
        # 1. 加载宏观 QQQ 日线
        con_us = sqlite3.connect(self.us_db)
        df_qqq = pd.read_sql_query("SELECT date, close FROM us_ohlcv_1d WHERE ticker='QQQ' ORDER BY date ASC", con_us)
        con_us.close()
        df_qqq['date'] = pd.to_datetime(df_qqq['date'])
        df_qqq.set_index('date', inplace=True)
        df_qqq['ema20'] = df_qqq['close'].ewm(span=20).mean()
        self.df_qqq = df_qqq

        # 2. 加载币安 1H 数据 (25 个可交易标的的 K 线)
        con_b = sqlite3.connect(self.binance_db)
        binance_syms = self.taxonomy.get_all_binance_tradable()
        if not binance_syms:
            # Fallback: 加载全部
            df_all = pd.read_sql_query("SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h ORDER BY ts ASC", con_b)
        else:
            placeholders = ','.join(f"'{s}'" for s in binance_syms)
            df_all = pd.read_sql_query(
                f"SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h WHERE symbol IN ({placeholders}) ORDER BY ts ASC",
                con_b
            )
        con_b.close()
        df_all['ts'] = pd.to_datetime(df_all['ts'], format='mixed', utc=True)

        symbols = df_all['symbol'].unique().tolist()
        self.market_by_sym = {s: df_all[df_all['symbol'] == s].sort_values('ts').reset_index(drop=True) for s in symbols}

    def select_for_date(self, target_date, top_k_stocks=5, sizing_mode='aggressive_stepped'):
        """
        在指定日期执行全流程选标与仓位分配 (严格零前视)
        target_date: datetime.date 对象
        top_k_stocks: 选出的最大标的数 (默认 5)
        """
        sess = MarketCalendar.get_session_times_utc(target_date)
        cutoff_utc = sess['utc_cutoff']
        cur_ts = pd.Timestamp(datetime.combine(target_date, datetime.min.time()))

        # -------------------------------------------------------------
        # 第一层: 宏观大盘门控 (Macro Regime Gate)
        # -------------------------------------------------------------
        qqq_hist = self.df_qqq[self.df_qqq.index < cur_ts]
        if len(qqq_hist) == 0:
            return {'status': 'NO_DATA', 'target_date': target_date, 'picks': []}

        qqq_close = qqq_hist['close'].iloc[-1]
        qqq_ema20 = qqq_hist['ema20'].iloc[-1]

        if qqq_close < qqq_ema20:
            return {
                'status': 'MARKET_BEARISH_CASH_PROTECT',
                'target_date': target_date,
                'reason': f'QQQ ({qqq_close:.2f}) < EMA20 ({qqq_ema20:.2f}), Stand Down',
                'picks': []
            }

        # -------------------------------------------------------------
        # 第一层: 行业资金流雷达 (Sector Radar — 从 94 只美股算)
        # -------------------------------------------------------------
        sector_ranks = self.sector_radar.evaluate_at_date(cur_ts)
        if not sector_ranks:
            return {'status': 'NO_SECTOR_DATA', 'target_date': target_date, 'picks': []}

        # v3.0: 自适应行业扩展 — 从 Top 2 开始, 如果可交易标的不够, 逐级扩展到 Top 3/4/5
        # 只选在币安数据库中实际有数据的标的
        available_binance_syms = set(self.market_by_sym.keys())
        allowed_binance_syms = set()
        leading_sector_ids = []
        top_sectors = []

        for sec_rank in sector_ranks:
            sec_id = sec_rank['sector_id']
            sec_tradable = self.taxonomy.get_binance_tradable_members(sec_id)
            sec_with_data = [s for s in sec_tradable if s in available_binance_syms]
            if sec_with_data:
                allowed_binance_syms.update(sec_with_data)
                leading_sector_ids.append(sec_id)
                top_sectors.append(sec_rank)
            if len(allowed_binance_syms) >= 5 or len(leading_sector_ids) >= 4:
                break

        if not allowed_binance_syms:
            return {
                'status': 'NO_TRADABLE_IN_TOP_SECTORS',
                'target_date': target_date,
                'leading_sectors': [s['sector_name'] for s in top_sectors],
                'picks': []
            }

        # -------------------------------------------------------------
        # 第二层: 盘前异动与多因子综合打分
        # -------------------------------------------------------------
        candidates = []
        for b_sym in allowed_binance_syms:
            if b_sym not in self.market_by_sym:
                continue
            df_sym = self.market_by_sym[b_sym]

            p_info = PremarketScanner.scan_symbol(df_sym, target_date, cutoff_utc)
            if not p_info:
                continue

            score = StockRanker.score_candidate(p_info)
            if score > 0.0:
                candidates.append({
                    'symbol': b_sym,
                    'sector_id': self.taxonomy.get_sector_id(b_sym),
                    'score': score,
                    'gap_pct': p_info['gap_pct'],
                    'vol_surge': p_info['vol_surge'],
                    'atr_pct': p_info['atr_pct'],
                    'trend_dist_pct': p_info['trend_dist_pct'],
                    'cur_price': p_info['cur_price'],
                    'prev_close': p_info['prev_close'],
                })

        if not candidates:
            return {
                'status': 'NO_QUALIFIED_STOCKS',
                'target_date': target_date,
                'leading_sectors': [s['sector_name'] for s in top_sectors],
                'picks': []
            }

        candidates.sort(key=lambda x: x['score'], reverse=True)
        final_picks = candidates[:top_k_stocks]

        # -------------------------------------------------------------
        # 第三层: 动态仓位配置 (40/30/20/5/5 激进阶梯满仓)
        # -------------------------------------------------------------
        final_picks = PositionSizer.calculate_weights(final_picks, mode=sizing_mode)

        return {
            'status': 'QUALIFIED_TRADING_TARGETS',
            'target_date': target_date,
            'decision_time_bjt': sess['bjt_cutoff'].strftime('%Y-%m-%d %H:%M'),
            'qqq_close': round(qqq_close, 2),
            'qqq_ema20': round(qqq_ema20, 2),
            'leading_sectors': [{'name': s['sector_name'], 'score': s['total_score']} for s in top_sectors],
            'candidate_pool_size': len(candidates),
            'picks': final_picks
        }
