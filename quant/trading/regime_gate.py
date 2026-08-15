"""
Regime Gate — 已弃用 (oiv_chg_6h 因子已完全抛弃)
==============================================
此模块保留为空壳, 防止外部 import 报错。
dual_mode_1h 不需要 OI 门控, engine.py 已移除所有 regime_gate 调用。

如需为新因子重新引入门控, 请基于新因子的 IC 指标重新实现。
"""


class RegimeGate:
    """空壳实现 — 始终返回 True (不拦截)。"""
    def __init__(self):
        self.states = {}
        self._last_check = None

    def check(self, symbol: str) -> bool:
        return True

    def get_status(self) -> dict:
        return {}

    def get_tradeable_symbols(self) -> list:
        return []


# 懒加载单例 — import 时不触发任何数据库查询
regime_gate = RegimeGate()
