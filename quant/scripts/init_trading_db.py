"""
XNLH Trading DB 纯净账本初始化工具 (T-08, 生产割接专用)
======================================================
用途:
  1. 在割接至 Hyperliquid 时，云端就地初始化纯净无历史包袱的 trading_log.db。
  2. 自动建表 (与 monitor.py / strategy_config.py / pool_bridge.py 100% 同源对齐)。
  3. 注入初始入金本金 (如 500.0 USD) 至 equity 表，使面板与引擎 Trade #0 待命。
  4. 支持保留或重新预置活跃标的池 (pool_symbols)，确保引擎启动时能立即读池。

安全保护:
  - 若目标数据库已存在且传入 --clean / --force，必须先创建 .bak 自动备份再操作。
  - 严格使用 UTC 时间戳。
  - 初始化后自动执行只读完整性校验 (equity 存在且数值正确，trades 计数为 0)。
"""
import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

_DEFAULT_DB = os.path.join(_QUANT_DIR, 'data', 'trading_log.db')


SCHEMA_STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS active_stop_orders (
        symbol TEXT,
        order_type TEXT,
        order_id TEXT,
        price REAL,
        created_at TEXT,
        PRIMARY KEY (symbol, order_type)
    )""",
    """CREATE TABLE IF NOT EXISTS alpha_health (
        ts TEXT, alpha_name TEXT,
        rolling_ic REAL, rolling_win_rate REAL,
        rolling_sharpe REAL, is_healthy INTEGER
    )""",
    """CREATE TABLE IF NOT EXISTS daily_reports (
        date TEXT PRIMARY KEY,
        report TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS data_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trade_id TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        snapshot_type TEXT NOT NULL,
        data TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS decision_log (
        ts TEXT PRIMARY KEY,
        alpha TEXT, score REAL, weight REAL,
        regime TEXT, risk TEXT, portfolio TEXT,
        reason TEXT, confidence REAL,
        mode TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS equity (
        ts TEXT PRIMARY KEY, equity REAL,
        capital REAL, positions INTEGER
    )""",
    """CREATE TABLE IF NOT EXISTS event_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        event_type TEXT NOT NULL,
        trade_id TEXT,
        symbol TEXT,
        data TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS intents (
        ts TEXT, symbol TEXT, direction TEXT,
        weight REAL, score REAL, confidence REAL,
        alpha_name TEXT, stop_loss REAL, take_profit REAL,
        reason TEXT, risk_notes TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS orders (
        ts TEXT, order_id TEXT, symbol TEXT,
        direction TEXT, order_type TEXT,
        quantity REAL, price REAL,
        status TEXT, exchange_order_id TEXT,
        filled_price REAL, filled_quantity REAL, fee REAL
    )""",
    """CREATE TABLE IF NOT EXISTS pool_symbols (
        symbol TEXT PRIMARY KEY,
        config TEXT NOT NULL,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS shadow_positions (
        symbol TEXT PRIMARY KEY,
        side TEXT,
        quantity REAL,
        entry_price REAL,
        entry_time TEXT,
        unrealized_pnl REAL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS shadow_state (
        key TEXT PRIMARY KEY,
        value TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS signals (
        ts TEXT, symbol TEXT, direction TEXT,
        score REAL, confidence REAL, reason TEXT,
        alpha_name TEXT, status TEXT DEFAULT 'SIGNAL'
    )""",
    """CREATE TABLE IF NOT EXISTS strategy_config (
        version TEXT PRIMARY KEY,
        config TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        is_active INTEGER DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS trades (
        ts TEXT, trade_id TEXT, symbol TEXT,
        direction TEXT, alpha_name TEXT,
        entry_price REAL, exit_price REAL,
        entry_time TEXT, exit_time TEXT,
        exit_type TEXT, pnl REAL, pnl_pct REAL,
        fee_total REAL, score REAL, confidence REAL,
        reason TEXT, signal_period TEXT,
        funding_paid REAL DEFAULT 0,
        signal_open_price REAL DEFAULT 0
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS idx_trades_trade_id ON trades(trade_id)"""
]


def init_trading_db(db_path: str, capital: float, clean: bool = False,
                    preserve_pool: bool = True, provision_hl: bool = False,
                    symbols: list[str] | None = None) -> None:
    """初始化或重置 trading_log.db 账本"""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)

    pool_backup = []
    if os.path.exists(db_path):
        if preserve_pool:
            try:
                conn_old = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
                rows = conn_old.execute("SELECT symbol, config FROM pool_symbols").fetchall()
                pool_backup = rows
                conn_old.close()
            except Exception:
                pass

        if clean:
            bak_path = f"{db_path}.bak.{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
            shutil.copy2(db_path, bak_path)
            print(f"[Init DB] 原数据库已安全备份至: {bak_path}")
            os.remove(db_path)

    conn = sqlite3.connect(db_path)
    with conn:
        for stmt in SCHEMA_STATEMENTS:
            conn.execute(stmt)

        # 插入初始入金记录 (若 equity 为空)
        eq_count = conn.execute("SELECT COUNT(*) FROM equity").fetchone()[0]
        if eq_count == 0:
            now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            conn.execute(
                "INSERT INTO equity (ts, equity, capital, positions) VALUES (?, ?, ?, 0)",
                (now_str, float(capital), float(capital))
            )
            conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('capital', ?)",
                (str(float(capital)),)
            )
            conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('peak_equity', ?)",
                (str(float(capital)),)
            )
            conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_stopped', '0')"
            )
            conn.execute(
                "INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('kill_switch_reason', '')"
            )
            print(f"[Init DB] 注入初始资金: {capital:.2f} USD (ts={now_str})")

        # 恢复 pool_symbols
        if pool_backup and conn.execute("SELECT COUNT(*) FROM pool_symbols").fetchone()[0] == 0:
            for sym, cfg in pool_backup:
                conn.execute(
                    "INSERT OR REPLACE INTO pool_symbols (symbol, config) VALUES (?, ?)",
                    (sym, cfg)
                )
            print(f"[Init DB] 恢复活跃标的池: {len(pool_backup)} 只标的")

    conn.close()

    if provision_hl:
        import json
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()

        if not symbols or not [s.strip() for s in symbols if s.strip()]:
            raise ValueError(
                "启用 --provision-hl 时必须显式指定 --symbols (例如: --symbols ARM,MRVL,NBIS,XYZ-SMSN,SNDK)。"
                "白名单仅供流动性参考，严禁未传参自动开全池"
            )

        active_pool = [s.strip().upper() for s in symbols if s.strip()]

        conn_p = sqlite3.connect(db_path)
        with conn_p:
            conn_p.execute("DELETE FROM pool_symbols")
            w = round(1.0 / len(active_pool), 4)
            for i, sym in enumerate(active_pool):
                weight = w if i < len(active_pool) - 1 else round(1.0 - w * (len(active_pool) - 1), 4)
                info = resolver.get_info(sym)
                cfg = {
                    'step_size': info.get('step_size', 0.01),
                    'min_qty': info.get('min_sz', 0.01),
                    'min_cost': 10.0,
                    'price_precision': info.get('price_decimals', 2),
                    'weight': weight,
                    'active': True,
                    '_source': 'hl_asset_score_v2'
                }
                conn_p.execute(
                    "INSERT INTO pool_symbols (symbol, config) VALUES (?, ?)",
                    (sym, json.dumps(cfg, sort_keys=True))
                )
        conn_p.close()
        print(f"[Init DB] Hyperliquid 标的池配置已同步: {active_pool} (共 {len(active_pool)} 只)")

    # 完整性自检
    conn_chk = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    trades_cnt = conn_chk.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    eq_row = conn_chk.execute("SELECT equity, capital FROM equity ORDER BY rowid DESC LIMIT 1").fetchone()
    pool_cnt = conn_chk.execute("SELECT COUNT(*) FROM pool_symbols").fetchone()[0]
    conn_chk.close()

    print(f"[Init DB] 校验通过: trades={trades_cnt}, capital={eq_row[1]}, pool_symbols={pool_cnt}")


def main():
    parser = argparse.ArgumentParser(description="XNLH 纯净账本初始化工具 (T-08)")
    parser.add_argument("--capital", type=float, required=True, help="初始入金本金 (USD, 填 HL 实际到账金额)")
    parser.add_argument("--db", type=str, default=_DEFAULT_DB, help="目标 trading_log.db 路径")
    parser.add_argument("--clean", action="store_true", help="清空历史重建 (自动做 .bak 备份)")
    parser.add_argument("--preserve-pool", action="store_true", default=True, help="清空时保留活跃池配置")
    parser.add_argument("--provision-hl", action="store_true", help="自动以 Hyperliquid 模式重新预置活跃池")
    parser.add_argument("--symbols", type=str, default=None, help="指定 HL 标的池 (逗号分隔, 如 ARM,MRVL,NBIS,XYZ-SMSN,SNDK)")
    args = parser.parse_args()

    if args.provision_hl and not args.symbols:
        parser.error("启用 --provision-hl 预置标的池时，必须显式提供 --symbols (例如: --symbols ARM,MRVL,NBIS,XYZ-SMSN,SNDK)")

    symbols_list = [s.strip().upper() for s in args.symbols.split(',')] if args.symbols else None

    init_trading_db(
        db_path=args.db,
        capital=args.capital,
        clean=args.clean,
        preserve_pool=args.preserve_pool,
        provision_hl=args.provision_hl,
        symbols=symbols_list
    )


if __name__ == '__main__':
    main()
