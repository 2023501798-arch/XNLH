# Trading Engine v1
# Layers: alpha_engine → portfolio → risk → execution → exchange → monitor

# T-OPS-28 (2026-10-09): 透明挂载归档的历史退役模块 (archive/legacy/trading)
import os as _os
_legacy_trading = _os.path.normpath(_os.path.join(_os.path.dirname(__file__), '..', '..', 'archive', 'legacy', 'trading'))
if _os.path.exists(_legacy_trading) and _legacy_trading not in __path__:
    __path__.append(_legacy_trading)
