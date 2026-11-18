# Backtest 公共 API — 架构地图: docs/BACKTEST_ARCHITECTURE.md
# 冻结参数唯一事实源: backtest/presets.py
#
# 惰性导出 (PEP 562): `quant.backtest.engine` 等子模块在项目根寻径下可独立导入
# (不触发兄弟模块的 trading.* 依赖); `from backtest import X` 在 quant/ 寻径下全量可用。
# 注: PortfolioBacktestEngine 依赖 trading.strategy_config, 需要 quant/ 在 sys.path
# (本仓库全部入口的既定约定, 见 BACKTEST_ARCHITECTURE.md §六)。

_EXPORTS = {
    'SLTPEngine': ('.engine', 'SLTPEngine'),
    'walk_forward': ('.engine', 'walk_forward'),
    'check_signal_causality': ('.engine', 'check_signal_causality'),
    'PortfolioBacktestEngine': ('.portfolio_engine', 'PortfolioBacktestEngine'),
    'BREAKOUT_V20': ('.presets', 'BREAKOUT_V20'),
    'BREAKOUT_V20_SIGNAL': ('.presets', 'BREAKOUT_V20_SIGNAL'),
    'PARAM_HASH': ('.presets', 'PARAM_HASH'),
    'EXPECTED_REAL_PARAM_HASH': ('.presets', 'EXPECTED_REAL_PARAM_HASH'),
    'REAL_PARAM_HASH': ('.presets', 'REAL_PARAM_HASH'),
    'calculate_real_params_hash': ('.presets', 'calculate_real_params_hash'),
    'assert_real_params_hash': ('.presets', 'assert_real_params_hash'),
    'PipelineBacktestEngine': ('.pipeline', 'PipelineBacktestEngine'),
    'ExperimentStore': ('.pipeline', 'ExperimentStore'),
    'SignalEvent': ('.pipeline', 'SignalEvent'),
    'DuckDBCatalog': ('.adapter', 'DuckDBCatalog'),
}


def __getattr__(name):
    if name in _EXPORTS:
        import importlib
        mod_name, attr = _EXPORTS[name]
        return getattr(importlib.import_module(mod_name, __package__), attr)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


__all__ = list(_EXPORTS)
