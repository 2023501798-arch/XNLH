"""
Dataset Registry — 数据版本管理
================================
每个数据集有唯一 ID、hash、元信息。
回测时用 dataset ID 而不是文件路径，确保可复现。

用法:
    from data.fetchers.registry import DatasetRegistry

    reg = DatasetRegistry()
    ds = reg.register("D:/XNLH/data/orderbook.db", name="OKX orderbook snapshots")
    print(ds.id, ds.hash, ds.rows)

    # 查找
    ds = reg.get("OB_20260710_V1")
    print(ds.path)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import hashlib
import sqlite3
import os
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List


DB_PATH = Path("D:/XNLH/data/datasets.db")


@dataclass
class Dataset:
    id: str
    name: str
    source: str
    path: str
    created_at: str
    start_time: Optional[str]
    end_time: Optional[str]
    frequency: Optional[str]
    rows: int
    file_hash: str
    file_size: int
    description: str


class DatasetRegistry:
    """数据集注册表。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS datasets (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                source TEXT,
                path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                start_time TEXT,
                end_time TEXT,
                frequency TEXT,
                rows INTEGER DEFAULT 0,
                file_hash TEXT NOT NULL,
                file_size INTEGER DEFAULT 0,
                description TEXT
            )
        """)
        conn.commit()
        conn.close()

    def register(
        self,
        file_path: str,
        name: str = "",
        source: str = "",
        frequency: str = "",
        description: str = "",
        start_time: str = "",
        end_time: str = "",
        rows: int = 0,
    ) -> Dataset:
        """注册一个数据集。如果 hash 相同则跳过。"""
        path = Path(file_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        file_hash = self._hash_file(str(path))
        file_size = path.stat().st_size

        # 检查是否已存在相同 hash
        existing = self._find_by_hash(file_hash)
        if existing:
            return existing

        # 生成 ID
        now = datetime.now()
        ds_id = self._generate_id(name, now)

        ds = Dataset(
            id=ds_id,
            name=name or path.stem,
            source=source,
            path=str(path),
            created_at=now.isoformat(),
            start_time=start_time,
            end_time=end_time,
            frequency=frequency,
            rows=rows,
            file_hash=file_hash,
            file_size=file_size,
            description=description,
        )

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """INSERT INTO datasets
            (id, name, source, path, created_at, start_time, end_time,
             frequency, rows, file_hash, file_size, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ds.id, ds.name, ds.source, ds.path, ds.created_at,
             ds.start_time, ds.end_time, ds.frequency, ds.rows,
             ds.file_hash, ds.file_size, ds.description),
        )
        conn.commit()
        conn.close()

        print(f"Registered: {ds.id} ({ds.name}, {self._format_size(ds.file_size)})")
        return ds

    def get(self, dataset_id: str) -> Optional[Dataset]:
        """通过 ID 获取数据集。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM datasets WHERE id = ?", (dataset_id,)
        ).fetchone()
        conn.close()
        if row:
            return Dataset(**dict(row))
        return None

    def list_all(self) -> List[Dataset]:
        """列出所有数据集。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM datasets ORDER BY created_at DESC"
        ).fetchall()
        conn.close()
        return [Dataset(**dict(r)) for r in rows]

    def find_by_name(self, name: str) -> Optional[Dataset]:
        """通过名称查找最新版本。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM datasets WHERE name = ? ORDER BY created_at DESC LIMIT 1",
            (name,),
        ).fetchone()
        conn.close()
        if row:
            return Dataset(**dict(row))
        return None

    def _find_by_hash(self, file_hash: str) -> Optional[Dataset]:
        """通过 hash 查找。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM datasets WHERE file_hash = ?", (file_hash,)
        ).fetchone()
        conn.close()
        if row:
            return Dataset(**dict(row))
        return None

    def _hash_file(self, file_path: str, chunk_size: int = 8192) -> str:
        """计算文件 SHA256 hash。"""
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(chunk_size):
                h.update(chunk)
        return h.hexdigest()[:16]

    def _generate_id(self, name: str, dt: datetime) -> str:
        """生成数据集 ID: NAME_YYYYMMDD_VN"""
        base = name.upper().replace(" ", "_").replace("-", "_")[:20]
        date_str = dt.strftime("%Y%m%d")
        # 查找同名数量
        conn = sqlite3.connect(self.db_path)
        count = conn.execute(
            "SELECT COUNT(*) FROM datasets WHERE name = ?", (name,)
        ).fetchone()[0]
        conn.close()
        version = count + 1
        return f"{base}_{date_str}_V{version}"

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        if size_bytes < 1024:
            return f"{size_bytes}B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f}KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f}MB"
        else:
            return f"{size_bytes / (1024 * 1024 * 1024):.1f}GB"


def main():
    """CLI: python -m data.fetchers.registry list|register <path>"""
    import sys

    reg = DatasetRegistry()

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m data.fetchers.registry list")
        print("  python -m data.fetchers.registry register <path> [--name NAME] [--freq FREQ]")
        return

    cmd = sys.argv[1]

    if cmd == "list":
        datasets = reg.list_all()
        if not datasets:
            print("No datasets registered.")
            return
        print(f"{'ID':<30} {'Name':<25} {'Size':>8} {'Rows':>10} {'Hash':<18}")
        print("-" * 95)
        for ds in datasets:
            size = DatasetRegistry._format_size(ds.file_size)
            print(f"{ds.id:<30} {ds.name:<25} {size:>8} {ds.rows:>10} {ds.file_hash:<18}")

    elif cmd == "register":
        if len(sys.argv) < 3:
            print("Usage: python -m data.fetchers.registry register <path> [--name NAME]")
            return
        path = sys.argv[2]
        name = ""
        freq = ""
        for i, arg in enumerate(sys.argv):
            if arg == "--name" and i + 1 < len(sys.argv):
                name = sys.argv[i + 1]
            if arg == "--freq" and i + 1 < len(sys.argv):
                freq = sys.argv[i + 1]
        reg.register(path, name=name, frequency=freq)

    else:
        print(f"Unknown command: {cmd}")


if __name__ == "__main__":
    main()
