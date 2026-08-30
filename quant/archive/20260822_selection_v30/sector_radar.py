# -*- coding: utf-8 -*-
"""
行业资金流与板块轮动雷达 (Sector Rotation Radar) — v3.0 统一版
==============================================
v3.0: 数据源统一为 us_market_100_universe.db (93 个美股日线, 1200 天)
从 expanded_100_taxonomy.json 读取行业成员列表。

计算维度 (严格开盘前零前视):
1. 相对动量 (50%): 板块内个股 3日中位数收益率相对 QQQ 的超额 Alpha
2. 板块广度 (30%): 板块内跑赢 QQQ 的标的比例 (N_outperform / N_total)
3. 资金放量 (20%): 板块成交量 / 过去 5 日基准均量
4. 龙头异常度排查: 识别单一妖股拉抬的假繁荣板块并降权
"""

import sqlite3
import pandas as pd
import numpy as np
import os
from .taxonomy import UniverseTaxonomy

# v3.0: 统一数据源路径
_DEFAULT_DATA_DIR = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
DEFAULT_US_DB = os.path.join(_DEFAULT_DATA_DIR, 'us_market_100_universe.db')


class SectorRadar:
    def __init__(self, taxonomy=None, db_path=DEFAULT_US_DB):
        self.taxonomy = taxonomy or UniverseTaxonomy()
        self.db_path = db_path
        self._load_data()

    def _load_data(self):
        con = sqlite3.connect(self.db_path)
        df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
        con.close()
        df_1d['date'] = pd.to_datetime(df_1d['date'])
        # Wave 2.1 修复 (2026-08-22): 不再全表 dropna — 旧实现任一标的缺数据就删除整行,
        # 历史起点被最晚上市标的推后, 且最近几日缺数据时评估日静默漂移。
        # 改为保留全部日期, 缺失值在使用处逐列容忍 (成员过滤 + dropna 局部处理)。
        self.piv_close = df_1d.pivot(index='date', columns='ticker', values='close')
        self.piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume')

    def evaluate_at_date(self, target_date):
        """
        在指定目标日期前夕计算行业综合得分 (零前视)
        target_date: pd.Timestamp 或 datetime.date
        """
        # P0 修复 (2026-08-22): 严格 < — 旧实现 <= 会把 target_date 当天收盘包进
        # "盘前"决策 (当日日线收盘 20:00 UTC 才存在), 构成前视。
        sub_close = self.piv_close[self.piv_close.index < target_date]
        sub_vol = self.piv_vol[self.piv_vol.index < target_date]

        if len(sub_close) < 6:
            return []

        qqq_ret_3d = (sub_close['QQQ'].iloc[-1] / sub_close['QQQ'].iloc[-4] - 1.0) * 100.0
        sector_results = []

        for sec_id, sec_data in self.taxonomy.sectors.items():
            # v3.0: 从 taxonomy 获取成员 ticker 列表 (兼容新旧格式)
            tickers = self.taxonomy.get_sector_members(sec_id)
            # 只保留在数据库中实际有数据的标的
            tickers = [t for t in tickers if t in sub_close.columns]
            tickers = list(set(tickers))
            if not tickers:
                continue

            # Wave 2.1 配套: 逐成员局部容错, 缺数据成员剔除而非整行删除
            sym_rets = []
            for t in tickers:
                series = sub_close[t].dropna()
                if len(series) < 4:
                    continue
                sym_rets.append((series.iloc[-1] / series.iloc[-4] - 1.0) * 100.0)
            if not sym_rets:
                continue
            median_ret = float(np.median(sym_rets))
            max_ret = float(np.max(sym_rets))

            # 1. 相对动量 (50%)
            rel_mom = median_ret - qqq_ret_3d

            # 2. 板块广度 (30%)
            breadth_cnt = sum(1 for r in sym_rets if r > qqq_ret_3d)
            breadth_pct = (breadth_cnt / len(sym_rets)) * 100.0

            # 3. 资金放量 (20%)
            vol_today = sub_vol[tickers].iloc[-1].sum()
            vol_5d_avg = sub_vol[tickers].iloc[-6:-1].mean().sum()
            vol_expansion = float(vol_today / (vol_5d_avg + 1e-8))

            # 4. 妖股排查
            is_single_pump = (max_ret > 3.0 * (median_ret + 1e-4)) and (breadth_pct < 40.0)

            # 打分归一化
            s_mom = np.clip(rel_mom / 4.0, -2.5, 2.5) * 50.0
            s_breadth = ((breadth_pct / 100.0) - 0.5) * 2.0 * 30.0
            s_vol = np.clip((vol_expansion - 1.0), -1.0, 1.5) * 20.0

            total_score = s_mom + s_breadth + s_vol
            if is_single_pump:
                total_score *= 0.50

            sector_results.append({
                'sector_id': sec_id,
                'sector_name': sec_data.get('name', sec_id),
                'total_score': round(total_score, 2),
                'rel_momentum_3d': round(rel_mom, 2),
                'breadth_pct': round(breadth_pct, 1),
                'vol_expansion': round(vol_expansion, 2),
                'is_healthy': not is_single_pump,
                'member_tickers': tickers
            })

        sector_results.sort(key=lambda x: x['total_score'], reverse=True)
        return sector_results
