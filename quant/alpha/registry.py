"""
Alpha Registry — Alpha 注册表
================================
每个 Alpha 有唯一 ID、生命周期状态、评分历史。

用法:
    from alpha.registry import AlphaRegistry

    reg = AlphaRegistry()

    # 注册新 Alpha
    alpha = reg.register(
        name="ask_pressure_v1",
        type="orderbook",
        description="Orderbook imbalance short signal",
    )

    # 更新状态
    reg.update_status(alpha.id, "frozen", reason="horizon mismatch")

    # 记录实验结果
    reg.record_metrics(alpha.id, ic=0.03, pf=0.78, sharpe=0.3, mdd=-0.36, trades=1770)

    # 列出
    reg.list()
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any


DB_PATH = Path("D:/XNLH/data/alpha_registry.db")


# 状态流转规则
VALID_TRANSITIONS = {
    "candidate": ["research", "validated", "frozen", "dead"],
    "research": ["validated", "frozen", "dead"],
    "validated": ["shadow", "frozen", "dead"],
    "shadow": ["live", "frozen", "dead"],
    "live": ["decay", "frozen"],
    "decay": ["frozen", "dead"],
    "frozen": [],  # 终态
    "dead": [],    # 终态
}


class Alpha:
    """Alpha 数据对象。"""
    def __init__(self, id, name, type, description, created_at, updated_at,
                 status, conclusion, ic, pf, sharpe, mdd, win_rate, trades,
                 capital, experiment_count, notes,
                 independent_id=None, cluster_id=None, is_representative=0):
        self.id = id
        self.name = name
        self.type = type
        self.description = description
        self.created_at = created_at
        self.updated_at = updated_at
        self.status = status
        self.conclusion = conclusion
        self.ic = ic
        self.pf = pf
        self.sharpe = sharpe
        self.mdd = mdd
        self.win_rate = win_rate
        self.trades = trades
        self.capital = capital
        self.experiment_count = experiment_count
        self.notes = notes
        self.independent_id = independent_id
        self.cluster_id = cluster_id
        self.is_representative = is_representative


class AlphaRegistry:
    """Alpha 注册表。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alphas (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                type TEXT,
                description TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                status TEXT DEFAULT 'candidate',
                conclusion TEXT,
                ic REAL,
                pf REAL,
                sharpe REAL,
                mdd REAL,
                win_rate REAL,
                trades INTEGER,
                capital REAL DEFAULT 0,
                experiment_count INTEGER DEFAULT 0,
                notes TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alpha_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alpha_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                old_status TEXT,
                new_status TEXT,
                reason TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alpha_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alpha_id TEXT NOT NULL,
                experiment_id TEXT,
                ic REAL,
                pf REAL,
                sharpe REAL,
                mdd REAL,
                win_rate REAL,
                trades INTEGER,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()
        conn.close()

    def register(
        self,
        name: str,
        type: str = "unknown",
        description: str = "",
        status: str = "candidate",
    ) -> Alpha:
        """注册新 Alpha。"""
        now = datetime.now()
        alpha_id = name.lower().replace(" ", "_").replace("-", "_")

        # 检查是否已存在
        existing = self.get(alpha_id)
        if existing:
            print(f"Alpha already registered: {alpha_id}")
            return existing

        alpha = Alpha(
            id=alpha_id,
            name=name,
            type=type,
            description=description,
            created_at=now.isoformat(),
            updated_at=now.isoformat(),
            status=status,
            conclusion="",
            ic=0, pf=0, sharpe=0, mdd=0, win_rate=0, trades=0,
            capital=0, experiment_count=0, notes="",
        )

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """INSERT INTO alphas
            (id, name, type, description, created_at, updated_at, status,
             conclusion, ic, pf, sharpe, mdd, win_rate, trades, capital,
             experiment_count, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (alpha.id, alpha.name, alpha.type, alpha.description,
             alpha.created_at, alpha.updated_at, alpha.status,
             alpha.conclusion, alpha.ic, alpha.pf, alpha.sharpe,
             alpha.mdd, alpha.win_rate, alpha.trades, alpha.capital,
             alpha.experiment_count, alpha.notes),
        )
        conn.commit()
        conn.close()

        self._log_event(alpha.id, "registered", None, status, "Initial registration")
        print(f"Registered: {alpha.id} ({name})")
        return alpha

    def get(self, alpha_id: str) -> Optional[Alpha]:
        """获取 Alpha。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM alphas WHERE id = ?", (alpha_id,)
        ).fetchone()
        conn.close()
        if row:
            return Alpha(**dict(row))
        return None

    def list_all(self, status: str = None) -> List[Alpha]:
        """列出所有 Alpha。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        if status:
            rows = conn.execute(
                "SELECT * FROM alphas WHERE status = ? ORDER BY updated_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM alphas ORDER BY updated_at DESC"
            ).fetchall()
        conn.close()
        return [Alpha(**dict(r)) for r in rows]

    def update_status(self, alpha_id: str, new_status: str, reason: str = ""):
        """更新 Alpha 状态。"""
        alpha = self.get(alpha_id)
        if not alpha:
            raise ValueError(f"Alpha not found: {alpha_id}")

        old_status = alpha.status

        # 验证状态流转
        if new_status not in VALID_TRANSITIONS.get(old_status, []):
            valid = VALID_TRANSITIONS.get(old_status, [])
            raise ValueError(
                f"Invalid transition: {old_status} -> {new_status}. "
                f"Valid: {valid}"
            )

        now = datetime.now().isoformat()
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE alphas SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, now, alpha_id),
        )
        conn.commit()
        conn.close()

        self._log_event(alpha_id, "status_change", old_status, new_status, reason)
        print(f"{alpha_id}: {old_status} -> {new_status}")

    def record_metrics(
        self,
        alpha_id: str,
        experiment_id: str = "",
        ic: float = 0,
        pf: float = 0,
        sharpe: float = 0,
        mdd: float = 0,
        win_rate: float = 0,
        trades: int = 0,
    ):
        """记录实验指标。"""
        alpha = self.get(alpha_id)
        if not alpha:
            raise ValueError(f"Alpha not found: {alpha_id}")

        now = datetime.now().isoformat()

        conn = sqlite3.connect(self.db_path)
        # 记录到 metrics 表
        conn.execute(
            """INSERT INTO alpha_metrics
            (alpha_id, experiment_id, ic, pf, sharpe, mdd, win_rate, trades, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (alpha_id, experiment_id, ic, pf, sharpe, mdd, win_rate, trades, now),
        )

        # 更新 alpha 表（最新指标）
        conn.execute(
            """UPDATE alphas SET
            ic = ?, pf = ?, sharpe = ?, mdd = ?, win_rate = ?, trades = ?,
            experiment_count = experiment_count + 1, updated_at = ?
            WHERE id = ?""",
            (ic, pf, sharpe, mdd, win_rate, trades, now, alpha_id),
        )
        conn.commit()
        conn.close()

        print(f"{alpha_id}: IC={ic:.4f} PF={pf:.2f} WR={win_rate*100:.1f}% MDD={mdd*100:.1f}%")

    def set_conclusion(self, alpha_id: str, conclusion: str, notes: str = ""):
        """设置结论。"""
        now = datetime.now().isoformat()
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE alphas SET conclusion = ?, notes = ?, updated_at = ? WHERE id = ?",
            (conclusion, notes, now, alpha_id),
        )
        conn.commit()
        conn.close()

    def get_metrics_history(self, alpha_id: str) -> List[Dict]:
        """获取指标历史。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM alpha_metrics WHERE alpha_id = ? ORDER BY created_at DESC",
            (alpha_id,),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_events(self, alpha_id: str) -> List[Dict]:
        """获取事件历史。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM alpha_events WHERE alpha_id = ? ORDER BY created_at DESC",
            (alpha_id,),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def _log_event(self, alpha_id: str, event_type: str,
                   old_status: str, new_status: str, reason: str):
        """记录事件。"""
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """INSERT INTO alpha_events
            (alpha_id, event_type, old_status, new_status, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (alpha_id, event_type, old_status, new_status, reason,
             datetime.now().isoformat()),
        )
        conn.commit()
        conn.close()


def main():
    """CLI: python -m alpha.registry list|register <name>"""
    import sys

    reg = AlphaRegistry()

    if len(sys.argv) < 2 or sys.argv[1] == "list":
        alphas = reg.list_all()
        if not alphas:
            print("No alphas registered.")
            return
        print(f"{'ID':<30} {'Status':<12} {'PF':>6} {'WR':>6} {'IC':>8} {'MDD':>8} {'Trades':>7}")
        print("-" * 85)
        for a in alphas:
            wr = f"{a.win_rate*100:.0f}%" if a.win_rate else "-"
            pf = f"{a.pf:.2f}" if a.pf else "-"
            ic = f"{a.ic:.4f}" if a.ic else "-"
            mdd = f"{a.mdd*100:.1f}%" if a.mdd else "-"
            print(f"{a.id:<30} {a.status:<12} {pf:>6} {wr:>6} {ic:>8} {mdd:>8} {a.trades:>7}")

    elif sys.argv[1] == "register":
        if len(sys.argv) < 3:
            print("Usage: python -m alpha.registry register <name> [--type TYPE] [--desc DESC]")
            return
        name = sys.argv[2]
        type_ = "unknown"
        desc = ""
        for i, arg in enumerate(sys.argv):
            if arg == "--type" and i + 1 < len(sys.argv):
                type_ = sys.argv[i + 1]
            if arg == "--desc" and i + 1 < len(sys.argv):
                desc = sys.argv[i + 1]
        reg.register(name, type=type_, description=desc)

    else:
        print(f"Usage: python -m alpha.registry list|register <name>")


if __name__ == "__main__":
    main()
