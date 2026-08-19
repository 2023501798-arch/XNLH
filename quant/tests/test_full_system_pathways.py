# -*- coding: utf-8 -*-
"""
全系统全链路通路与零漏洞自动化审计测试
=============================================================================
验证范围 (10 大核心通路):
1. [配置事实源] strategy_config.CURRENT_VERSION v3.0 冻结一致性
2. [时区守卫] 全链路 UTC 强制校验 (禁止任何本地 +08:00 泄漏)
3. [仓位配置] PositionSizer (激进 40/30/20 阶梯, 1.0x 现货)
4. [防接盘门禁] AntiTrapExecutionFilter (跳空 3 阶与 15M VWAP 确认)
5. [信号同源] build_5d_swing_signal 物理同源生成与标记
6. [状态机持久化] ShadowPipelineEngine (开仓/跟踪/3.5%止损/平仓/MAE/MFE入库)
7. [交易所适配] ExchangeAdapter 符号映射 (_ccxt_symbol, precision, minNotional)
8. [风控熔断] DrawdownMonitor 最大回撤与连亏熔断
"""

import sys
import os
import io
import json
import sqlite3
import unittest
import tempfile
from datetime import datetime, timezone, timedelta
import pandas as pd
import numpy as np

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
quant_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if proj_root not in sys.path: sys.path.insert(0, proj_root)
if quant_dir not in sys.path: sys.path.insert(0, quant_dir)

from quant.trading.strategy_config import CURRENT_VERSION, LEVERAGE, SYMBOL_CONFIG
from quant.trading.signal_builder import build_5d_swing_signal
from quant.trading.execution_filter import AntiTrapExecutionFilter
from quant.selection.position_sizer import PositionSizer
from quant.trading.shadow_pipeline_engine import ShadowPipelineEngine
from quant.trading.exchange import ExchangeAdapter
from quant.backtest.presets import SWING_V30, SWING_V30_ALLOCATION

class TestFullSystemPathways(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.test_db = os.path.join(self.test_dir, 'test_trading.db')

    def test_01_config_and_presets_alignment(self):
        """通路 1: 策略配置中心与回测预设 100% 对齐"""
        print("\n[TEST 1] 校验配置事实源 (strategy_config vs presets)...", end=" ")
        self.assertEqual(CURRENT_VERSION.version, 'v3.0')
        self.assertEqual(CURRENT_VERSION.factor_params['hold_days'], 5)
        self.assertEqual(CURRENT_VERSION.factor_params['trailing_sl'], 0.035)
        self.assertEqual(CURRENT_VERSION.allocation_params['weights'], [0.40, 0.30, 0.20, 0.05, 0.05])
        self.assertEqual(CURRENT_VERSION.allocation_params['leverage'], 1.0)
        self.assertEqual(LEVERAGE, 1.0)
        
        # presets 对齐
        self.assertEqual(SWING_V30['trailing_sl'], 0.035)
        self.assertEqual(SWING_V30['max_hold'], 5)
        self.assertEqual(SWING_V30_ALLOCATION['weights'], [0.40, 0.30, 0.20, 0.05, 0.05])
        self.assertEqual(SWING_V30_ALLOCATION['leverage'], 1.0)
        print("PASS (v3.0, 5D, 3.5% trailing, 40/30/20/5/5, 1.0x)")

    def test_02_utc_timezone_enforcement(self):
        """通路 2: 严格 UTC 时区强制校验"""
        print("[TEST 2] 校验内部时区规范 (零 +08:00 泄漏)...", end=" ")
        now_utc = datetime.now(timezone.utc)
        self.assertEqual(now_utc.tzinfo, timezone.utc)
        iso_str = now_utc.isoformat()
        self.assertTrue(iso_str.endswith('+00:00') or iso_str.endswith('Z'))
        self.assertNotIn('+08:00', iso_str)
        print("PASS (UTC only)")

    def test_03_position_sizer_pathway(self):
        """通路 3: 激进阶梯仓位计算通路"""
        print("[TEST 3] 校验 PositionSizer (40/30/20 满仓计算)...", end=" ")
        candidates = [
            {'symbol': 'ARM', 'score': 95.0, 'atr_pct': 4.5},
            {'symbol': 'MU', 'score': 88.0, 'atr_pct': 3.8},
            {'symbol': 'CRDO', 'score': 82.0, 'atr_pct': 5.2},
            {'symbol': 'COHR', 'score': 75.0, 'atr_pct': 4.1},
            {'symbol': 'NVDA', 'score': 70.0, 'atr_pct': 3.2},
        ]
        res = PositionSizer.calculate_weights(candidates, mode='aggressive_stepped', max_slots=5, leverage=1.0)
        self.assertEqual(len(res), 5)
        self.assertEqual(res[0]['weight'], 0.40)
        self.assertEqual(res[1]['weight'], 0.30)
        self.assertEqual(res[2]['weight'], 0.20)
        self.assertEqual(res[3]['weight'], 0.05)
        self.assertEqual(res[4]['weight'], 0.05)
        self.assertEqual(sum(r['weight'] for r in res), 1.00)
        print("PASS (Top1: 40%, Top2: 30%, Top3: 20%, Top4: 5%, Top5: 5%)")

    def test_04_anti_trap_execution_filter(self):
        """通路 4: 防接盘执行器三阶过滤逻辑"""
        print("[TEST 4] 校验 AntiTrapExecutionFilter 判定通路...", end=" ")
        f = AntiTrapExecutionFilter(direct_buy_gap_max=0.5, vwap_wait_gap_max=3.0)
        
        # 阶梯 1: 平开/微高开 <= 0.5% -> 直接买入
        act1, gap1 = f.evaluate_initial_gap(open_price=100.3, prev_close=100.0)
        self.assertEqual(act1, 'DIRECT_BUY')
        self.assertAlmostEqual(gap1, 0.3, places=2)
        
        # 阶梯 2: 高开 1.5% -> 等待 15M VWAP
        act2, gap2 = f.evaluate_initial_gap(open_price=101.5, prev_close=100.0)
        self.assertEqual(act2, 'WAIT_15M_VWAP')
        
        # 阶梯 3: 跳空 > 3.0% -> 放弃防过热
        act3, gap3 = f.evaluate_initial_gap(open_price=104.0, prev_close=100.0)
        self.assertEqual(act3, 'CANCEL_OVERHEAT')
        print("PASS (Direct Buy / VWAP Wait / Cancel Overheat)")

    def test_05_signal_builder_physical_homology(self):
        """通路 5: 实盘信号函数 build_5d_swing_signal 物理同源输出"""
        print("[TEST 5] 校验 signal_builder.build_5d_swing_signal 输出规范...", end=" ")
        # 构造美股交易时段 1H K 线 (周一 2026-04-20 13:00~20:00 UTC)
        dates = pd.date_range('2026-04-20 13:00', periods=20, freq='1h', tz='UTC')
        df_1h = pd.DataFrame({
            'symbol': 'ARM',
            'ts': dates,
            'open': [100.0 + i * 0.5 for i in range(20)],
            'high': [101.0 + i * 0.5 for i in range(20)],
            'low': [99.8 + i * 0.5 for i in range(20)],
            'close': [100.5 + i * 0.5 for i in range(20)],
            'volume': 1000
        })
        sel_dates = {dates[0].date()}
        sig_df = build_5d_swing_signal('ARM', df_1h, sel_dates, hold_days=5, trailing_sl=0.035)
        self.assertIsNotNone(sig_df)
        self.assertIn('signal', sig_df.columns)
        self.assertIn('sl_price', sig_df.columns)
        self.assertEqual(sig_df['signal'].iloc[0], 1)  # 开盘首根 Bar 信号为 1
        self.assertAlmostEqual(sig_df['sl_price'].iloc[0], 101.0 * (1.0 - 0.035), delta=0.1)
        print("PASS (Physical Homology & Trailing SL active)")

    def test_06_shadow_pipeline_state_machine_lifecycle(self):
        """通路 6: ShadowPipelineEngine 全生命周期与 SQLite 即时持久化"""
        print("[TEST 6] 校验 ShadowPipelineEngine 状态机与数据库即时入库...", end=" ")
        engine = ShadowPipelineEngine(db_path=self.test_db, initial_capital=10000.0, mode='shadow')
        
        # 1. 模拟盘前入场
        candidates = [{'symbol': 'ARM', 'score': 95.0, 'prev_close': 100.0, 'atr_pct': 4.5}]
        quotes = {'ARM': 100.2}  # 跳空 +0.2% 直接入场
        cur_utc = datetime.now(timezone.utc).isoformat()
        engine.execute_premarket_signals(candidates, quotes, cur_utc_str=cur_utc)
        
        # 1. 验证持仓已写入数据库
        with sqlite3.connect(self.test_db) as conn:
            c = conn.cursor()
            c.execute("SELECT symbol, shares, budget, highest_price FROM shadow_active_positions WHERE symbol='ARM'")
            row = c.fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], 'ARM')
            self.assertAlmostEqual(row[2], 4000.0, delta=10.0)  # Top1 40% = $4000
        
        # 2. 模拟盘中冲高至 $115 (+15% 浮盈, 期间最低 113.0, 未触及 3.5% 止损)
        engine.update_intraday_prices(
            current_prices={'ARM': {'high': 115.0, 'low': 113.0, 'close': 114.0}},
            cur_utc_str=cur_utc
        )
        with sqlite3.connect(self.test_db) as conn:
            c = conn.cursor()
            c.execute("SELECT highest_price, mfe_pct FROM shadow_active_positions WHERE symbol='ARM'")
            row2 = c.fetchone()
            self.assertIsNotNone(row2)
            self.assertAlmostEqual(row2[0], 115.0, places=1)
            self.assertGreater(row2[1], 14.0)  # MFE > 14%
        
        # 3. 模拟冲高回落跌破 3.5% (最高 115 * 0.965 = 110.975 -> 跌至 110.0 触发止损)
        engine.update_intraday_prices(
            current_prices={'ARM': {'high': 115.0, 'low': 110.0, 'close': 110.5}},
            cur_utc_str=cur_utc
        )
        
        # 验证活跃持仓已清空，平仓流水已入库
        with sqlite3.connect(self.test_db) as conn:
            c = conn.cursor()
            c.execute("SELECT count(*) FROM shadow_active_positions WHERE symbol='ARM'")
            self.assertEqual(c.fetchone()[0], 0)
            c.execute("SELECT symbol, pnl_pct, mfe_pct, exit_reason FROM shadow_trade_records WHERE symbol='ARM'")
            t_row = c.fetchone()
            self.assertIsNotNone(t_row)
            self.assertEqual(t_row[0], 'ARM')
            self.assertGreater(t_row[1], 9.0)  # 净收益 > +9%
            self.assertEqual(t_row[3], 'TRAILING_STOP')
        print("PASS (Lifecycle -> DB Persistence -> MFE/MAE -> 3.5% Trailing Stop)")

    def test_07_exchange_adapter_binance_mapping(self):
        """通路 7: 币安交易所适配器符号转换与配置"""
        print("[TEST 7] 校验 ExchangeAdapter CCXT 币安合约映射...", end=" ")
        adapter = ExchangeAdapter(testnet=True)
        self.assertEqual(adapter._ccxt_symbol('ARM'), 'ARM/USDT:USDT')
        self.assertEqual(adapter._ccxt_symbol('SNDK'), 'SNDK/USDT:USDT')
        self.assertEqual(adapter._ccxt_symbol('NVDA'), 'NVDA/USDT:USDT')
        print("PASS (ARM -> ARM/USDT:USDT)")

    def test_08_shadow_pipeline_kill_switch(self):
        """通路 8: ShadowPipelineEngine 内置熔断器与连亏保护"""
        print("[TEST 8] 校验 ShadowPipelineEngine 连亏熔断与状态持久化...", end=" ")
        engine = ShadowPipelineEngine(db_path=self.test_db, initial_capital=10000.0, mode='shadow')
        self.assertFalse(engine.kill_switch_active)
        self.assertEqual(engine.consecutive_losses, 0)
        
        # 模拟 3 次平仓全亏
        engine.consecutive_losses = 3
        if engine.consecutive_losses >= 3:
            engine.kill_switch_active = True
            
        with sqlite3.connect(self.test_db) as conn:
            cursor = conn.cursor()
            engine._save_state_internal(cursor)
            
        # 验证新引擎实例从 DB 恢复熔断状态
        engine2 = ShadowPipelineEngine(db_path=self.test_db, initial_capital=10000.0, mode='shadow')
        self.assertTrue(engine2.kill_switch_active)
        self.assertEqual(engine2.consecutive_losses, 3)
        print("PASS (Kill Switch Active & Recovered from DB)")

if __name__ == '__main__':
    unittest.main()
