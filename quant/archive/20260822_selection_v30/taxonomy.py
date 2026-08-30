# -*- coding: utf-8 -*-
"""
资产分类与映射管理器 (Universe Taxonomy Manager) — v3.0 金字塔版
=============================================================================
两层金字塔结构:
  第一层: 94 只美股真实标的 → 宏观行业研判 (SectorRadar 用)
  第二层: 25 只币安可交易合约 → 实盘执行 (UniverseSelector 第二步筛选用)

taxonomy JSON 格式 (expanded_100_taxonomy.json):
  每个 sector 下的 tickers 数组, 每个元素含:
    - ticker: 标的代码 (美股 ticker = 币安 symbol, 统一)
    - binance_tradable: true/false (是否在币安有永续合约)
    - name: 标的名称
"""

import os
import json

DEFAULT_TAXONOMY_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'expanded_100_taxonomy.json')


class UniverseTaxonomy:
    def __init__(self, json_path=DEFAULT_TAXONOMY_PATH):
        self.json_path = os.path.abspath(json_path)
        with open(self.json_path, 'r', encoding='utf-8') as f:
            self.raw_data = json.load(f)

        self.version = self.raw_data.get('version', '1.0')
        self.sectors = self.raw_data.get('sectors', {})
        self._build_indices()

    def _build_indices(self):
        """构建索引 — 支持新格式 (tickers 数组含对象) 和旧格式 (symbols 数组)"""
        self.symbol_to_sector = {}
        self.symbol_info = {}  # ticker → {binance_tradable, name, sector_id}
        self.all_tickers = []  # 全部 94 个标的
        self.binance_tradable = []  # 仅 25 个币安可交易标的

        for sec_id, sec_data in self.sectors.items():
            # 新格式: tickers 数组 (含对象, 有 binance_tradable 字段)
            tickers = sec_data.get('tickers', [])
            for t in tickers:
                if isinstance(t, dict):
                    ticker = t.get('ticker', '')
                    binance_tradable = t.get('binance_tradable', False)
                    name = t.get('name', ticker)
                else:
                    # 纯字符串 (兼容)
                    ticker = t
                    binance_tradable = False
                    name = ticker

                if not ticker:
                    continue

                self.symbol_to_sector[ticker] = sec_id
                self.symbol_info[ticker] = {
                    'binance_tradable': binance_tradable,
                    'name': name,
                    'sector_id': sec_id,
                }

                if ticker not in self.all_tickers:
                    self.all_tickers.append(ticker)
                if binance_tradable and ticker not in self.binance_tradable:
                    self.binance_tradable.append(ticker)

            # 旧格式兼容: symbols 数组 (含 binance_symbol + us_cash_ticker)
            symbols = sec_data.get('symbols', [])
            for sym in symbols:
                b_sym = sym.get('binance_symbol', '')
                u_sym = sym.get('us_cash_ticker', b_sym)
                for ticker in [b_sym, u_sym]:
                    if ticker and ticker not in self.all_tickers:
                        self.all_tickers.append(ticker)
                        self.symbol_to_sector[ticker] = sec_id
                        self.symbol_info[ticker] = {
                            'binance_tradable': (ticker == b_sym),
                            'name': sym.get('name', ticker),
                            'sector_id': sec_id,
                        }

    def get_sector_id(self, symbol):
        return self.symbol_to_sector.get(symbol, 'unknown')

    def get_sector_members(self, sector_id):
        """返回该行业所有标的的 ticker 列表"""
        if sector_id in self.sectors:
            sec_data = self.sectors[sector_id]
            tickers = sec_data.get('tickers', [])
            if tickers:
                return [t.get('ticker', '') if isinstance(t, dict) else t for t in tickers]
            # 旧格式
            symbols = sec_data.get('symbols', [])
            if symbols:
                return [s.get('binance_symbol', '') for s in symbols]
        return []

    def get_binance_tradable_members(self, sector_id):
        """返回该行业中在币安有合约的标的列表 (第二层金字塔)"""
        members = self.get_sector_members(sector_id)
        return [t for t in members if self.symbol_info.get(t, {}).get('binance_tradable', False)]

    def is_binance_tradable(self, symbol):
        """判断某标的是否在币安有永续合约"""
        return self.symbol_info.get(symbol, {}).get('binance_tradable', False)

    def get_all_binance_tradable(self):
        """返回全部 25 个币安可交易标的"""
        return list(self.binance_tradable)
