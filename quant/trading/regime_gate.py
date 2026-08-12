"""
Regime Gate — 因子环境自动门控过滤系统
=====================================
双重门控: OI 活跃度 + 预测性 IC
V17: 无观察期, 条件达标直接 ACTIVE

使用方式:
  from trading.regime_gate import regime_gate

  # 在 run_cycle 中信号生成后、下单前
  for sig in signals:
      if sig.direction != Direction.FLAT:
          allowed = regime_gate.check(sig.symbol)
          if not allowed:
              sig.direction = Direction.FLAT  # 降级为 FLAT
              print(f"  [RegimeGate] {sig.symbol} blocked (environment not ready)")

设计原则:
  1. 安全优先: 门控失败时默认 BLOCK (宁可错过, 不可乱做)
  2. 不影响平仓: FLAT/出场信号不受门控影响
  3. 立即降级: 从 ACTIVE→DORMANT 立即阻断新开仓
  4. 条件达标即放行: V17 去掉观察期, act_pass AND ic_pass → 直接 ACTIVE
"""
import os
import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr
from datetime import datetime, timezone
from typing import Dict, Optional

from trading.strategy_config import UNIVERSE as SYMBOLS


# ===== 配置 =====
ACTIVITY_THRESHOLD = 0.014516    # P30 = 1.452%
IC_THRESHOLD = 0.10              # IC 有效性下限 (回测: IC>0.10 截掉噪音, 保留81%收益)
IC_SMOOTH_THRESHOLD = 0.08       # 平滑 IC 恢复线 (仅用于 oi_monitor 报告, 不影响门控决策)

DB_ALPHA = os.path.join(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'), 'alpha_os.db')
DB_TRADING = os.path.join(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'), 'trading_log.db')


class RegimeGate:
    """
    因子环境自动门控系统。

    状态机 (per symbol):
      DORMANT    → 活跃度或 IC 不达标
      ACTIVE     → 活跃度且 IC 均达标, 允许交易
      ACTIVE → DORMANT: 任一指标恶化, 立即降级
    """

    def __init__(self):
        self.states: Dict[str, dict] = {}
        self._last_check = None
        self._last_telegram = None

        # 从数据库恢复状态
        self._restore_state()

        # 首次检查
        self._update_all()

    def _restore_state(self):
        """从数据库恢复之前的门控状态"""
        try:
            with sqlite3.connect(DB_TRADING) as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS regime_gate_state (
                        symbol TEXT PRIMARY KEY,
                        state TEXT,
                        first_pass_ts TEXT,
                        last_check_ts TEXT,
                        activity REAL,
                        ic_7d REAL,
                        ic_smooth REAL,
                        updated_at TEXT
                    )
                """)
                rows = conn.execute("SELECT symbol, state, first_pass_ts, last_check_ts, activity, ic_7d, ic_smooth FROM regime_gate_state").fetchall()
                for row in rows:
                    sym, state, first_pass_ts, last_check_ts, activity, ic_7d, ic_smooth = row
                    self.states[sym] = {
                        'state': state or 'DORMANT',
                        'first_pass_ts': first_pass_ts,
                        'last_check_ts': last_check_ts,
                        'activity': activity,
                        'ic_7d': ic_7d,
                        'ic_smooth': ic_smooth,
                    }
                if rows:
                    print(f"  [RegimeGate] Restored states: {[(s, self.states[s]['state']) for s in self.states]}")
        except Exception as e:
            print(f"  [RegimeGate] Warning: Failed to restore state: {e}")

    def _save_state(self, symbol: str):
        """保存单个 symbol 的门控状态到数据库"""
        try:
            state = self.states.get(symbol, {})
            with sqlite3.connect(DB_TRADING) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO regime_gate_state
                    (symbol, state, first_pass_ts, last_check_ts, activity, ic_7d, ic_smooth, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    symbol,
                    state.get('state', 'DORMANT'),
                    state.get('first_pass_ts'),
                    state.get('last_check_ts'),
                    state.get('activity'),
                    state.get('ic_7d'),
                    state.get('ic_smooth'),
                    datetime.now(timezone.utc).isoformat(),
                ))
        except Exception as e:
            print(f"  [RegimeGate] Warning: Failed to save state for {symbol}: {e}")

    def _calc_activity(self, sym: str) -> Optional[float]:
        """从数据库计算 7日 OI 活跃度"""
        try:
            with sqlite3.connect(DB_ALPHA) as conn:
                data = pd.read_sql(
                    "SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 200",
                    conn, params=(sym,)
                )

            if len(data) < 170:
                return None

            data['ts'] = pd.to_datetime(data['ts'], format='mixed', utc=True)
            data = data.set_index('ts').sort_index()
            if data.index.has_duplicates:
                data = data[~data.index.duplicated(keep='last')]

            o6 = data['oi_value'].resample('6h').last().dropna()
            o6 = o6[o6 > 0]
            if len(o6) < 30:
                return None

            oi_chg = o6.pct_change().dropna()
            activity = oi_chg.abs().rolling(28).mean()
            latest = activity.iloc[-1]

            return latest if not np.isnan(latest) else None
        except Exception:
            return None

    def _calc_ic(self, sym: str) -> Optional[dict]:
        """从数据库计算预测性 IC (Spearman, 36h 前瞻)"""
        try:
            with sqlite3.connect(DB_ALPHA) as conn:
                data = pd.read_sql('''
                    SELECT oi.ts, oi.oi_value, p.close
                    FROM open_interest oi
                    JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol
                    WHERE oi.symbol=?
                    ORDER BY oi.ts DESC
                    LIMIT 800
                ''', conn, params=(sym,))

            if len(data) < 200:
                return None

            data['ts'] = pd.to_datetime(data['ts'], format='mixed', utc=True)
            data = data.set_index('ts').sort_index()
            if data.index.has_duplicates:
                data = data[~data.index.duplicated(keep='last')]

            d6 = data.resample('6h').last().dropna()
            d6['oi_chg'] = d6['oi_value'].pct_change(1)
            d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
            d6 = d6.dropna(subset=['oi_chg', 'fwd_ret'])

            if len(d6) < 28:
                return None

            recent = d6.iloc[-28:]
            ic_7d, p_7d = spearmanr(recent['oi_chg'], recent['fwd_ret'])
            ic_30d, p_30d = spearmanr(d6['oi_chg'], d6['fwd_ret'])

            # 平滑 IC (最近 12 个滚动 IC 的均值)
            ic_series = []
            for i in range(28, len(d6)):
                chunk = d6.iloc[i-28:i]
                valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
                if len(valid) >= 15:
                    ic, _ = spearmanr(valid['oi_chg'], valid['fwd_ret'])
                    ic_series.append(ic)

            ic_smooth = np.mean(ic_series[-12:]) if len(ic_series) >= 12 else ic_7d

            return {
                'ic_7d': ic_7d if not np.isnan(ic_7d) else None,
                'p_7d': p_7d if not np.isnan(p_7d) else 1,
                'ic_30d': ic_30d if not np.isnan(ic_30d) else None,
                'p_30d': p_30d if not np.isnan(p_30d) else 1,
                'ic_smooth': ic_smooth if not np.isnan(ic_smooth) else None,
            }
        except Exception:
            return None

    def _check_criteria(self, activity: float, ic_data: dict) -> tuple:
        """检查是否满足双重门控标准
        Returns: (activity_pass, ic_pass)
        """
        activity_pass = activity >= ACTIVITY_THRESHOLD

        ic_pass = False

        if ic_data:
            ic_7d = ic_data.get('ic_7d')
            # V17: 只看 7D IC, 不加 p 值和 30D (避免过拟合)
            # None = 计算失败, 不放行
            ic_pass = ic_7d is not None and ic_7d > IC_THRESHOLD

        return activity_pass, ic_pass

    def _update_symbol(self, sym: str):
        """更新单个 symbol 的门控状态"""
        activity = self._calc_activity(sym)
        ic_data = self._calc_ic(sym)

        if activity is None:
            # 数据获取失败 → 安全阻断
            self.states[sym] = {
                'state': 'DORMANT',
                'first_pass_ts': None,
                'last_check_ts': datetime.now(timezone.utc).isoformat(),
                'activity': None,
                'ic_7d': None,
                'ic_smooth': None,
            }
            self._save_state(sym)
            return

        act_pass, ic_pass = self._check_criteria(activity, ic_data)

        now = datetime.now(timezone.utc)
        prev_state = self.states.get(sym, {}).get('state', 'DORMANT')

        # 状态机转换 (V17: 无观察期, 双达标直接 ACTIVE)
        if act_pass and ic_pass:
            new_state = 'ACTIVE'
            if prev_state == 'DORMANT':
                print(f"  [RegimeGate] {sym}: DORMANT->ACTIVE")
            first_pass_ts = None
        else:
            new_state = 'DORMANT'
            if prev_state == 'ACTIVE':
                reason = []
                if not act_pass:
                    reason.append("activity below threshold")
                if ic_data and not ic_pass:
                    reason.append("IC below threshold")
                print(f"  [RegimeGate] {sym}: ACTIVE->DORMANT ({', '.join(reason) if reason else 'unknown'})")
            first_pass_ts = None

        self.states[sym] = {
            'state': new_state,
            'first_pass_ts': first_pass_ts,
            'last_check_ts': now.isoformat(),
            'activity': activity,
            # 修复: IC 计算失败时存 None 而非 0, 避免与真实 IC=0 混淆
            'ic_7d': ic_data.get('ic_7d') if ic_data else None,
            'ic_smooth': ic_data.get('ic_smooth') if ic_data else None,
        }
        self._save_state(sym)

    def _update_all(self):
        """更新所有 symbol 的门控状态"""
        for sym in SYMBOLS:
            self._update_symbol(sym)
        self._last_check = datetime.now(timezone.utc)

    def check(self, symbol: str) -> bool:
        """
        检查某个 symbol 是否允许交易。
        每 10 分钟刷新一次内部状态 (避免每次轮询都查数据库)。
        """
        if self._last_check is None or \
           (datetime.now(timezone.utc) - self._last_check).total_seconds() > 600:
            self._update_all()

        state = self.states.get(symbol, {}).get('state', 'DORMANT')
        return state == 'ACTIVE'

    def get_status(self) -> dict:
        """获取所有 symbol 的门控状态摘要"""
        if self._last_check is None or \
           (datetime.now(timezone.utc) - self._last_check).total_seconds() > 600:
            self._update_all()

        result = {}
        for sym in SYMBOLS:
            s = self.states.get(sym, {})
            result[sym] = {
                'state': s.get('state', 'DORMANT'),
                'activity': s.get('activity'),
                'ic_7d': s.get('ic_7d'),
                'ic_smooth': s.get('ic_smooth'),
                'first_pass_ts': s.get('first_pass_ts'),
                'last_check_ts': s.get('last_check_ts'),
            }
        return result

    def get_tradeable_symbols(self) -> list:
        """返回当前可交易的 symbol 列表"""
        return [s for s in SYMBOLS if self.check(s)]


# 单例
regime_gate = RegimeGate()
