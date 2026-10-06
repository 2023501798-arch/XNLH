"""
Hyperliquid 去中心化 L1 量化子系统
===================================
长久化自托管交易基础设施:
- Agent Wallet 权限隔离 (冷钱包掌管资产, 仅授权交易权限)
- XYZ-* 美股/韩股标的映射与行情保鲜
- 链上极速订单簿撮合与同源策略执行

T-OPS-18 (2026-10-06): 本文件原先 re-export 了 signer / broker, 而 Python
导入 `from quant.hl.symbols import ...` 时**父包 `__init__.py` 必被执行**,
于是生产入口 (run_daily / dashboard / check_breadth) 每次启动都会把下单
签名与撮合代码一并载入内存 —— 这三个入口实际只用到 `hl.symbols` 做标的
归一化, 与下单无关。

现已移除 signer / broker 的顶层 re-export, 需要它们的调用方改为显式子模块导入:
    from quant.hl.signer import HyperliquidSigner
    from quant.hl.broker import HyperliquidBroker

2026-10-06 import 闭包重算 (T-OPS-23 前置, 只读核对):
  - 全仓无 `from quant.hl import X` / `import quant.hl.X` 写法, 移除不破坏
    任何现有调用方 (所有调用均已 `from quant.hl.<子模块> import ...`);
  - 真正需要 signer/broker 的只有 quant/tests/ 与 archive/scripts/ 下的
    测试与彩排脚本, 全部显式子模块导入, 不受影响;
  - 生产三个入口 (quant/universe/run_daily.py, quant/dashboard/app.py,
    quant/scripts/check_breadth.py) 只 import quant.hl.symbols。
"""

__version__ = "0.1.0"

from quant.hl.symbols import SymbolResolver, get_symbol_resolver

__all__ = [
    "SymbolResolver",
    "get_symbol_resolver",
]
