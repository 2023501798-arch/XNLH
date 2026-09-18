"""
IV 曲面模拟器
=============
为回测提供不同精度的隐含波动率估算。

模式:
1. FLAT:       固定 IV (调试用)
2. HV_PREMIUM: 历史波动率 × 溢价系数 (与旧 backtest.py 兼容)
3. SMILE:      ATM IV + Skew + Smile 二次拟合 (模拟真实市场)

所有 IV 值均为年化小数 (如 0.55 = 55%)。
"""

import numpy as np
from enum import Enum
from typing import Optional


class IVMode(Enum):
    """IV 模拟模式"""
    FLAT = 'flat'
    HV_PREMIUM = 'hv_premium'
    SMILE = 'smile'


class IVSurface:
    """IV 曲面模拟器

    Args:
        mode:         模拟模式
        flat_iv:      FLAT 模式下的固定 IV
        hv_premium:   HV_PREMIUM 模式下的溢价系数 (IV = HV × premium)
        smile_steepness: SMILE 模式下微笑曲率 (行权价偏离 ATM 时 IV 上升幅度)
        skew_slope:   SMILE 模式下偏斜斜率 (负值 = OTM Put IV > OTM Call IV)
        term_slope:   期限结构斜率 (负值 = 近月 IV > 远月 IV, 即贴水)
        iv_floor:     IV 下限
        iv_cap:       IV 上限
    """

    def __init__(
        self,
        mode: IVMode = IVMode.HV_PREMIUM,
        flat_iv: float = 0.55,
        hv_premium: float = 1.15,
        smile_steepness: float = 0.8,
        skew_slope: float = -0.10,
        term_slope: float = -0.02,
        iv_floor: float = 0.15,
        iv_cap: float = 1.50,
    ):
        mode = IVMode(mode)
        if not all(np.isfinite(v) for v in [flat_iv, hv_premium, smile_steepness, skew_slope, term_slope, iv_floor, iv_cap]):
            raise ValueError('IV parameters must be finite')
        if not 0 <= iv_floor <= iv_cap or flat_iv < 0 or hv_premium <= 0:
            raise ValueError('Invalid IV bounds/premium')
        self.mode = mode
        self.flat_iv = flat_iv
        self.hv_premium = hv_premium
        self.smile_steepness = smile_steepness
        self.skew_slope = skew_slope
        self.term_slope = term_slope
        self.iv_floor = iv_floor
        self.iv_cap = iv_cap

    def get_iv(
        self,
        spot: float,
        strike: float,
        dte: int,
        hv: Optional[float] = None,
    ) -> float:
        """获取特定行权价/到期日的 IV

        Args:
            spot:   标的现价
            strike: 行权价
            dte:    到期剩余天数
            hv:     当日年化历史波动率 (HV_PREMIUM 和 SMILE 模式需要)

        Returns:
            年化隐含波动率
        """
        if not all(np.isfinite(v) for v in [spot, strike, dte]) or spot <= 0 or strike <= 0 or dte < 0:
            raise ValueError('Invalid IV query')
        if hv is not None and (not np.isfinite(hv) or hv < 0):
            raise ValueError('Invalid historical volatility')
        if self.mode == IVMode.FLAT:
            return self._clip(self.flat_iv)

        if self.mode == IVMode.HV_PREMIUM:
            return self._from_hv(hv)

        if self.mode == IVMode.SMILE:
            return self._smile(spot, strike, dte, hv)

        return self._clip(self.flat_iv)

    def _from_hv(self, hv: Optional[float]) -> float:
        """HV_PREMIUM 模式: IV = HV × premium"""
        if hv is None or hv <= 0 or np.isnan(hv):
            return self._clip(self.flat_iv)
        # hv 已是年化值
        return self._clip(hv * self.hv_premium)

    def _smile(
        self,
        spot: float,
        strike: float,
        dte: int,
        hv: Optional[float],
    ) -> float:
        """SMILE 模式: ATM IV + Skew + Smile + Term Structure

        公式:
            ATM IV = HV × premium
            moneyness = ln(K/S)
            IV = ATM + skew × moneyness + steepness × moneyness²
            term_adj = term_slope × (dte/30 - 1)   # 30天为基准
        """
        atm_iv = self._from_hv(hv)

        # moneyness: 正值 = OTM Call, 负值 = OTM Put
        if spot <= 0:
            return self._clip(atm_iv)
        moneyness = np.log(strike / spot)

        # Skew: OTM Put (moneyness < 0) IV 更高 (skew_slope 为负)
        skew_adj = self.skew_slope * moneyness

        # Smile: 远离 ATM 时 IV 上升 (二次项)
        smile_adj = self.smile_steepness * moneyness ** 2

        # Term Structure: 近月 IV > 远月 IV (典型贴水)
        dte_safe = max(dte, 1)
        term_adj = self.term_slope * (dte_safe / 30.0 - 1.0)

        iv = atm_iv + skew_adj + smile_adj + term_adj
        return self._clip(iv)

    def _clip(self, iv: float) -> float:
        """限制 IV 在合理范围"""
        return float(np.clip(iv, self.iv_floor, self.iv_cap))

    def __repr__(self) -> str:
        return f"IVSurface(mode={self.mode.value})"
