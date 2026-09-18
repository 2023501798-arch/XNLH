"""
期权专用回测引擎 — 逐日事件驱动
================================
核心回测循环:
1. 每天开盘 → 检查策略信号 (开新仓/平仓)
2. BS 重新定价所有持仓 (spot + IV + 时间衰减)
3. 检查出场条件 (止损/止盈/到期/信号平仓)
4. 计算 Greeks 敞口
5. 计算保证金占用
6. 更新权益曲线

与 quant/backtest/engine.py (SLTPEngine) 的区别:
- SLTPEngine:             永续合约, 线性盈亏, 信号 = -1/0/1
- OptionsBacktestEngine:  期权多腿, 非线性盈亏, BS 定价

时区: 内部全 UTC (铁律)
"""

import numpy as np
import pandas as pd
from datetime import date, timedelta
from typing import Callable, List, Dict, Optional

from options.backtest.position import OptionLeg, OptionPosition
from options.backtest.iv_surface import IVSurface, IVMode
from options.backtest.margin import position_margin
from options.backtest.stats import BacktestStats


class OptionsBacktestEngine:
    """期权专用回测引擎

    Args:
        initial_capital:  初始资金 (USDT)
        risk_free_rate:   无风险利率 (年化)
        fee_rate:         手续费率 (单边; 币安 taker 0.03%)
        iv_surface:       IV 曲面模拟器 (默认 HV_PREMIUM)
        max_position_pct: 单个组合最大资金占比
        max_positions:    同时持有的最大组合数
        sl_pct:           止损 (期权价值跌幅 %, 0=不止损)
        tp_pct:           止盈 (期权价值涨幅 %, 0=不止盈)
        margin_rate:      卖方保证金比例

    用法:
        engine = OptionsBacktestEngine(initial_capital=10000)
        results = engine.run(price_df, signal_func)
        results.print_report()
    """

    def __init__(
        self,
        initial_capital: float = 10000,
        risk_free_rate: float = 0.045,
        fee_rate: float = 0.0003,
        iv_surface: Optional[IVSurface] = None,
        max_position_pct: float = 0.20,
        max_positions: int = 10,
        sl_pct: float = 0.0,
        tp_pct: float = 0.0,
        margin_rate: float = 0.10,
    ):
        self.initial_capital = initial_capital
        self.r = risk_free_rate
        self.fee_rate = fee_rate
        self.iv_surface = iv_surface or IVSurface(mode=IVMode.HV_PREMIUM)
        self.max_position_pct = max_position_pct
        self.max_positions = max_positions
        self.sl_pct = sl_pct
        self.tp_pct = tp_pct
        self.margin_rate = margin_rate

    def run(
        self,
        df: pd.DataFrame,
        signal_func: Callable,
        signal_kwargs: Optional[Dict] = None,
    ) -> BacktestStats:
        """执行回测

        Args:
            df: 标的价格 DataFrame, 必须含 columns:
                - date:  date 对象 (或 DatetimeIndex)
                - close: 收盘价
                - daily_vol: 日波动率 (可选, IV 曲面用)
                也可含 open/high/low 用于更精细的日内模拟

            signal_func: 信号函数, 签名:
                signal_func(
                    spot: float,
                    iv: float,            # ATM IV
                    current_date: date,
                    positions: List[OptionPosition],  # 当前持仓
                    equity: float,
                    **kwargs
                ) -> Optional[OptionPosition]
                    返回 OptionPosition 表示开仓, None 表示不操作

            signal_kwargs: 传给 signal_func 的额外参数

        Returns:
            BacktestStats 对象
        """
        signal_kwargs = signal_kwargs or {}

        # 确保 df 有 date 列
        df = self._prepare_df(df)

        # 状态变量
        capital = self.initial_capital
        positions: List[OptionPosition] = []  # 当前持仓
        trades: List[Dict] = []               # 已平仓交易记录
        equity_records: List[Dict] = []       # 逐日权益
        greeks_records: List[Dict] = []       # 逐日 Greeks

        # 预热: 跳过前 20 天 (给 HV 计算留窗口)
        start_idx = 20

        for i in range(start_idx, len(df)):
            row = df.iloc[i]
            current_date = row['date']
            spot = row['close']

            # 获取当日 HV (年化)
            hv = self._get_annual_hv(row)

            # IV 查询函数 (闭包, 每天更新)
            def iv_func(s, strike, dte, _hv=hv):
                return self.iv_surface.get_iv(s, strike, dte, _hv)

            # ATM IV (用于信号函数)
            atm_iv = iv_func(spot, spot, signal_kwargs.get("dte", 7))  # P7 修复 (2026-08-22 回炉): dte 不再硬编码 7, 与信号参数单一来源

            # ── Step 1: 检查出场 ──
            closed_positions = []
            for pos in positions:
                close_reason = self._check_exit(pos, spot, iv_func, current_date)
                if close_reason:
                    # 计算平仓 PnL
                    pnl = pos.pnl(spot, iv_func, self.r, current_date)
                    fee = self._calc_fee(pos, spot, iv_func, current_date)
                    net_pnl = pnl - fee - getattr(pos, "entry_fee", 0.0)  # P1 修复 (2026-08-22 回炉): 平仓净盈亏补扣开仓费, 交易记录含全程费用

                    pos.close(current_date, close_reason)
                    capital += net_pnl

                    trades.append(self._trade_record(
                        pos, spot, iv_func, current_date, net_pnl, fee
                    ))
                    closed_positions.append(pos)

            # 移除已平仓
            positions = [p for p in positions if not p.closed]

            # ── Step 2: 检查开仓信号 ──
            if len(positions) < self.max_positions:
                signal_kwargs.setdefault("r", self.r)  # P8 修复 (2026-08-22 回炉): r 单源下发, 无风险利率统一由引擎传入
                new_pos = signal_func(
                    spot=spot,
                    iv=atm_iv,
                    current_date=current_date,
                    positions=positions,
                    equity=capital,
                    **signal_kwargs,
                )

                if new_pos is not None:
                    # 检查资金是否足够
                    required = position_margin(
                        new_pos, spot, self.margin_rate
                    )
                    max_alloc = capital * self.max_position_pct
                    if required <= max_alloc and required <= capital:
                        # P1 修复 (2026-08-22 回炉): 入场费只在平仓 net_pnl 中扣一次并记入
                        # 交易记录 — 此处不得再从 capital 预扣, 否则同一笔费双计。
                        # 持仓期盯市不含该费(与不盯权利金成本的既有口径一致),
                        # 平仓日资金账与 Σtrades.pnl 精确对账。
                        entry_fee = self._calc_entry_fee(new_pos)
                        new_pos.entry_fee = entry_fee
                        positions.append(new_pos)

            # ── Step 3: 盯市 + 权益 ──
            unrealized = sum(
                pos.pnl(spot, iv_func, self.r, current_date)
                for pos in positions
            )
            equity = capital + unrealized

            equity_records.append({
                'date': current_date,
                'equity': equity,
                'capital': capital,
                'unrealized': unrealized,
                'positions_count': len(positions),
                'spot': spot,
            })

            # ── Step 4: Greeks 快照 ──
            total_greeks = {'delta': 0, 'gamma': 0, 'theta': 0, 'vega': 0}
            for pos in positions:
                g = pos.net_greeks(spot, iv_func, self.r, current_date)
                for k in total_greeks:
                    total_greeks[k] += g[k]

            greeks_records.append({
                'date': current_date,
                **total_greeks,
            })

        # 强制平掉所有未平仓 (回测结束)
        if positions:
            last_row = df.iloc[-1]
            last_date = last_row['date']
            last_spot = last_row['close']
            last_hv = self._get_annual_hv(last_row)

            def iv_func_final(s, strike, dte, _hv=last_hv):
                return self.iv_surface.get_iv(s, strike, dte, _hv)

            for pos in positions:
                pnl = pos.pnl(last_spot, iv_func_final, self.r, last_date)
                fee = self._calc_fee(pos, last_spot, iv_func_final, last_date)
                net_pnl = pnl - fee
                pos.close(last_date, 'backtest_end')
                capital += net_pnl
                trades.append(self._trade_record(
                    pos, last_spot, iv_func_final, last_date, net_pnl, fee
                ))

            # P2 修复 (2026-08-22 回炉): 强平循环后补最终权益点, 权益曲线收尾反映平仓后资金
            equity_records.append({
                'date': last_date,
                'equity': capital,
                'capital': capital,
                'unrealized': 0,
                'positions_count': 0,
                'spot': last_spot,  # 字段与 equity_records 既有结构一致
            })

        # 构建结果
        equity_df = pd.DataFrame(equity_records)
        greeks_df = pd.DataFrame(greeks_records)

        equity_series = pd.Series(
            equity_df['equity'].values,
            index=pd.to_datetime(equity_df['date']),
        ) if not equity_df.empty else pd.Series(dtype=float)

        return BacktestStats(
            trades=trades,
            equity_curve=equity_series,
            initial_capital=self.initial_capital,
            greeks_history=greeks_df if not greeks_df.empty else None,
        )

    # ═══════════════════════════════════════════════════════════════
    # 内部方法
    # ═══════════════════════════════════════════════════════════════

    def _prepare_df(self, df: pd.DataFrame) -> pd.DataFrame:
        """预处理价格 DataFrame"""
        # P3 修复 (2026-08-22 回炉): 空表或缺 close/date 列早失败, 避免 iloc(0) 越界 (保留 DatetimeIndex 兼容)
        if df.empty or 'close' not in df.columns or (
            'date' not in df.columns and not isinstance(df.index, pd.DatetimeIndex)
        ):
            raise ValueError("价格 DataFrame 为空或缺少 close/date 列")
        df = df.copy()

        # 确保有 date 列
        if 'date' not in df.columns:
            if isinstance(df.index, pd.DatetimeIndex):
                df['date'] = df.index.date
            else:
                raise ValueError("DataFrame 必须含 'date' 列或 DatetimeIndex")

        # 确保 date 是 date 对象
        if not isinstance(df.iloc[0]['date'], date):
            df['date'] = pd.to_datetime(df['date']).dt.date

        # 确保有 daily_vol 列
        if 'daily_vol' not in df.columns:
            if 'close' in df.columns:
                returns = df['close'].pct_change()
                df['daily_vol'] = returns.rolling(20).std()
            else:
                df['daily_vol'] = np.nan

        df = df.reset_index(drop=True)
        return df

    def _get_annual_hv(self, row) -> float:
        """从 row 获取年化历史波动率"""
        hv = row.get('daily_vol', 0)
        if pd.isna(hv) or hv <= 0:
            return 0.55  # 默认 55% IV
        return hv * np.sqrt(365)

    def _check_exit(
        self,
        pos: OptionPosition,
        spot: float,
        iv_func,
        current_date: date,
    ) -> str:
        """检查出场条件, 返回原因字符串或空串"""

        # 到期
        if pos.is_expired(current_date):
            return 'expired'

        # 止损 (基于组合 PnL 百分比)
        if self.sl_pct > 0:
            pnl_pct = pos.pnl_pct(spot, iv_func, self.r, current_date)
            if pnl_pct <= -self.sl_pct:
                return f'stop_loss({pnl_pct:.1f}%)'

        # 止盈
        if self.tp_pct > 0:
            pnl_pct = pos.pnl_pct(spot, iv_func, self.r, current_date)
            if pnl_pct >= self.tp_pct:
                return f'take_profit({pnl_pct:.1f}%)'

        return ''

    def _calc_fee(
        self,
        pos: OptionPosition,
        spot: float,
        iv_func,
        current_date: date,
    ) -> float:
        """计算平仓手续费"""
        total_fee = 0.0
        for leg in pos.legs:
            dte = leg.dte(current_date)
            iv = iv_func(spot, leg.strike, dte)
            price = leg.mark_price(spot, iv, self.r, current_date)
            notional = price * leg.quantity
            total_fee += notional * self.fee_rate
        return total_fee

    def _calc_entry_fee(self, pos: OptionPosition) -> float:
        """计算开仓手续费"""
        total_fee = 0.0
        for leg in pos.legs:
            notional = leg.entry_price * leg.quantity
            total_fee += notional * self.fee_rate
        return total_fee

    def _trade_record(
        self,
        pos: OptionPosition,
        spot: float,
        iv_func,
        current_date: date,
        net_pnl: float,
        fee: float,
    ) -> Dict:
        """生成交易记录"""
        entry_cost = pos.entry_cost()
        max_risk = pos.max_risk()

        record = {
            'position_id': pos.position_id,
            'name': pos.name,
            'entry_date': pos.entry_date,
            'exit_date': current_date,
            'hold_days': (current_date - pos.entry_date).days,
            'close_reason': pos.close_reason,
            'legs_count': len(pos.legs),
            'entry_cost': entry_cost,
            'pnl': net_pnl,
            'fee': fee,
            'entry_fee': getattr(pos, 'entry_fee', 0.0),  # P1 修复 (2026-08-22 回炉): 交易记录补记开仓费字段
            'pnl_pct': (net_pnl / max_risk * 100) if max_risk > 0 else 0,
            'spot_entry': pos.legs[0].entry_spot,
            'spot_exit': spot,
            'spot_return_pct': (
                (spot / pos.legs[0].entry_spot - 1) * 100
                if pos.legs[0].entry_spot > 0 else 0
            ),
        }

        # 单腿额外信息
        if len(pos.legs) == 1:
            leg = pos.legs[0]
            record['side'] = leg.side
            record['direction'] = 'Long' if leg.is_long else 'Short'
            record['strike'] = leg.strike
            record['expiry_date'] = leg.expiry_date
            record['entry_iv'] = leg.entry_iv
            record['entry_price'] = leg.entry_price

        # 多腿: 记录各腿行权价
        if len(pos.legs) > 1:
            for j, leg in enumerate(pos.legs):
                dir_str = 'L' if leg.is_long else 'S'
                record[f'leg{j}'] = f"{dir_str} {leg.side[0]} K={leg.strike:.0f}"

        return record
