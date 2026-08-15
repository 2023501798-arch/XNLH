"""
Comprehensive Project Scanner
"""
import sys, os, sqlite3, glob
from pathlib import Path
import pandas as pd

ROOT = Path("d:/XNLH")
QUANT = ROOT / "quant"
sys.path.insert(0, str(QUANT))

print("=" * 80)
print("  XNLH 量化交易系统 - 全项目扫描")
print("=" * 80)

# 1. 数据库状态
print("\n[1] 数据库资产扫描:")
db_candidates = [
    ROOT / "data" / "alpha_os.db",
    QUANT / "data" / "alpha_os.db",
    ROOT / "data" / "market_data.duckdb"
]
for p in db_candidates:
    if p.exists():
        size_mb = p.stat().st_size / (1024 * 1024)
        print(f"  - {p} ({size_mb:.2f} MB)")
        if p.suffix == ".db":
            try:
                conn = sqlite3.connect(str(p))
                tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                print(f"    表列表: {tables}")
                for t in ['ohlcv_1h', 'open_interest', 'trades', 'signals', 'regime_state']:
                    if t in tables:
                        cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                        print(f"      {t}: {cnt:,} 行")
                conn.close()
            except Exception as e:
                print(f"    读取失败: {e}")
    else:
        print(f"  - {p} [不存在]")

# 2. 配置与参数
print("\n[2] 核心配置扫描 (trading/strategy_config.py):")
try:
    from trading.strategy_config import STRATEGY_CONFIG, UNIVERSE_SYMBOLS
    print(f"  Universe Symbols: {UNIVERSE_SYMBOLS}")
    print(f"  Strategy Config: {STRATEGY_CONFIG}")
except Exception as e:
    print(f"  读取配置失败: {e}")

# 3. 门控与因子状态
print("\n[3] 因子库与门控状态:")
try:
    from trading.signal_builder import build_signal
    print("  trading.signal_builder.build_signal: 可正常加载 (实盘与回测同源)")
except Exception as e:
    print(f"  build_signal 加载异常: {e}")

try:
    from trading.regime_gate import RegimeGate
    print("  trading.regime_gate.RegimeGate: 可正常加载")
except Exception as e:
    print(f"  RegimeGate 加载异常: {e}")

# 4. 回测引擎与组合引擎
print("\n[4] 回测引擎状态:")
try:
    from backtest.engine import SLTPEngine
    from backtest.portfolio_engine import PortfolioBacktestEngine
    print("  SLTPEngine & PortfolioBacktestEngine: 正常加载")
except Exception as e:
    print(f"  引擎加载失败: {e}")

print("\n" + "=" * 80)
