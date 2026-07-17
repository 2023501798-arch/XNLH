"""
Backtest Engine Registry — 回测引擎版本管理
============================================
每个引擎版本不可变。修改引擎时创建新版本，不覆盖旧版本。
回测时记录使用了哪个引擎版本，确保可复现。

用法:
    from backtest.engine_registry import EngineRegistry

    reg = EngineRegistry()
    engine = reg.get("ob_backtest_v1")  # 获取引擎
    reg.list()  # 列出所有版本
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import hashlib
import sqlite3
import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Optional, List


DB_PATH = Path("D:/XNLH/data/engine_registry.db")
ENGINE_DIR = Path("D:/XNLH/quant/backtest/engines")


class EngineVersion:
    """引擎版本信息。"""
    def __init__(self, id, name, version, path, created_at, hash, description, status):
        self.id = id
        self.name = name
        self.version = version
        self.path = path
        self.created_at = created_at
        self.hash = hash
        self.description = description
        self.status = status  # active / frozen / deprecated


class EngineRegistry:
    """引擎版本注册表。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS engines (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                version TEXT NOT NULL,
                path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                hash TEXT NOT NULL,
                description TEXT,
                status TEXT DEFAULT 'active'
            )
        """)
        conn.commit()
        conn.close()

    def register(
        self,
        engine_path: str,
        name: str,
        description: str = "",
        version: str = "",
    ) -> EngineVersion:
        """注册一个引擎版本。"""
        path = Path(engine_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Engine not found: {path}")

        file_hash = self._hash_file(str(path))

        # 检查是否已存在相同 hash
        existing = self._find_by_hash(file_hash)
        if existing:
            print(f"Engine already registered: {existing.id}")
            return existing

        # 生成版本号
        if not version:
            version = self._next_version(name)

        now = datetime.now()
        engine_id = f"{name}_{version}"

        ev = EngineVersion(
            id=engine_id,
            name=name,
            version=version,
            path=str(path),
            created_at=now.isoformat(),
            hash=file_hash,
            description=description,
            status="active",
        )

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """INSERT INTO engines
            (id, name, version, path, created_at, hash, description, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (ev.id, ev.name, ev.version, ev.path, ev.created_at,
             ev.hash, ev.description, ev.status),
        )
        conn.commit()
        conn.close()

        print(f"Registered: {ev.id}")
        return ev

    def get(self, engine_id: str) -> Optional[EngineVersion]:
        """获取引擎版本。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM engines WHERE id = ?", (engine_id,)
        ).fetchone()
        conn.close()
        if row:
            return EngineVersion(**dict(row))
        return None

    def get_latest(self, name: str) -> Optional[EngineVersion]:
        """获取最新版本。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM engines WHERE name = ? AND status = 'active' ORDER BY created_at DESC LIMIT 1",
            (name,),
        ).fetchone()
        conn.close()
        if row:
            return EngineVersion(**dict(row))
        return None

    def list_all(self) -> List[EngineVersion]:
        """列出所有引擎版本。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM engines ORDER BY name, created_at DESC"
        ).fetchall()
        conn.close()
        return [EngineVersion(**dict(r)) for r in rows]

    def freeze(self, engine_id: str):
        """冻结引擎版本（不可修改）。"""
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE engines SET status = 'frozen' WHERE id = ?",
            (engine_id,),
        )
        conn.commit()
        conn.close()
        print(f"Frozen: {engine_id}")

    def deprecate(self, engine_id: str):
        """废弃引擎版本。"""
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE engines SET status = 'deprecated' WHERE id = ?",
            (engine_id,),
        )
        conn.commit()
        conn.close()
        print(f"Deprecated: {engine_id}")

    def load_engine(self, engine_id: str):
        """加载引擎模块。"""
        ev = self.get(engine_id)
        if not ev:
            raise ValueError(f"Engine not found: {engine_id}")

        spec = importlib.util.spec_from_file_location(engine_id, ev.path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _find_by_hash(self, file_hash: str) -> Optional[EngineVersion]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM engines WHERE hash = ?", (file_hash,)
        ).fetchone()
        conn.close()
        if row:
            return EngineVersion(**dict(row))
        return None

    def _hash_file(self, file_path: str) -> str:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(8192):
                h.update(chunk)
        return h.hexdigest()[:16]

    def _next_version(self, name: str) -> str:
        conn = sqlite3.connect(self.db_path)
        count = conn.execute(
            "SELECT COUNT(*) FROM engines WHERE name = ?", (name,)
        ).fetchone()[0]
        conn.close()
        return f"v{count + 1}.0"


def main():
    """CLI: python -m backtest.engine_registry list|register <path>"""
    import sys

    reg = EngineRegistry()

    if len(sys.argv) < 2 or sys.argv[1] == "list":
        engines = reg.list_all()
        if not engines:
            print("No engines registered.")
            return
        print(f"{'ID':<30} {'Version':<10} {'Status':<10} {'Hash':<18} {'Description'}")
        print("-" * 90)
        for e in engines:
            print(f"{e.id:<30} {e.version:<10} {e.status:<10} {e.hash:<18} {e.description}")

    elif sys.argv[1] == "register":
        if len(sys.argv) < 3:
            print("Usage: python -m backtest.engine_registry register <path> [--name NAME] [--desc DESC]")
            return
        path = sys.argv[2]
        name = ""
        desc = ""
        for i, arg in enumerate(sys.argv):
            if arg == "--name" and i + 1 < len(sys.argv):
                name = sys.argv[i + 1]
            if arg == "--desc" and i + 1 < len(sys.argv):
                desc = sys.argv[i + 1]
        if not name:
            name = Path(path).stem
        reg.register(path, name=name, description=desc)

    elif sys.argv[1] == "freeze":
        if len(sys.argv) < 3:
            print("Usage: python -m backtest.engine_registry freeze <engine_id>")
            return
        reg.freeze(sys.argv[2])

    else:
        print(f"Unknown command: {sys.argv[1]}")


if __name__ == "__main__":
    main()
