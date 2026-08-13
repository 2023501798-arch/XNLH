"""
Knowledge-Registry Adapter
============================
连接旧 knowledge/base.py 和新 alpha/registry.py。

旧代码负责存储（知识库）。
新代码负责管理（生命周期）。

用法:
    from knowledge.registry_adapter import KnowledgeAdapter

    adapter = KnowledgeAdapter()

    # Alpha Registry 更新时，自动同步到 Knowledge Base
    adapter.sync_alpha('ask_pressure_v1')

    # Pipeline 结果写入 Knowledge Base
    adapter.record_validation('ask_pressure_v1', result)

    # 生成报告
    adapter.generate_report()
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List


class KnowledgeAdapter:
    """连接 Alpha Registry 和 Knowledge Base。"""

    def __init__(self):
        self.registry_db = 'D:/XNLH/data/alpha_registry.db'
        self.knowledge_db = 'D:/XNLH/data/knowledge.db'

    def sync_alpha(self, alpha_id: str):
        """将 Alpha Registry 的数据同步到 Knowledge Base。"""
        # 从 Registry 读取
        conn = sqlite3.connect(self.registry_db)
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM alphas WHERE id = ?", (alpha_id,)).fetchone()
        conn.close()

        if not row:
            print(f"Alpha not found in registry: {alpha_id}")
            return

        alpha = dict(row)

        # 写入 Knowledge Base
        conn = sqlite3.connect(self.knowledge_db)
        existing = conn.execute("SELECT id FROM alphas WHERE id = ?", (alpha_id,)).fetchone()

        if existing:
            conn.execute("""
                UPDATE alphas SET
                name=?, category=?, status=?, updated_at=?
                WHERE id=?
            """, (alpha['name'], alpha.get('type', ''), alpha['status'],
                  datetime.now().isoformat(), alpha_id))
        else:
            conn.execute("""
                INSERT INTO alphas (id, name, category, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (alpha_id, alpha['name'], alpha.get('type', ''),
                  alpha['status'], alpha['created_at'], datetime.now().isoformat()))

        conn.commit()
        conn.close()
        print(f"Synced: {alpha_id}")

    def sync_all(self):
        """同步所有 Alpha 到 Knowledge Base。"""
        conn = sqlite3.connect(self.registry_db)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT id FROM alphas").fetchall()
        conn.close()

        for row in rows:
            self.sync_alpha(row['id'])
        print(f"Synced {len(rows)} alphas")

    def record_validation(self, alpha_id: str, result: Dict):
        """将 Pipeline 结果记录到 Knowledge Base。"""
        conn = sqlite3.connect(self.knowledge_db)

        # 确保 alpha 存在
        existing = conn.execute("SELECT id FROM alphas WHERE id = ?", (alpha_id,)).fetchone()
        if not existing:
            conn.execute("""
                INSERT INTO alphas (id, name, status, created_at, updated_at)
                VALUES (?, ?, 'research', ?, ?)
            """, (alpha_id, alpha_id, datetime.now().isoformat(), datetime.now().isoformat()))

        # 记录验证结果
        tests = result.get('tests', {})
        ic_result = tests.get('ic', {})

        conn.execute("""
            INSERT INTO validations
            (alpha_id, protocol_version, date, ic_mean, p_value, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            alpha_id,
            'pipeline_v1',
            datetime.now().isoformat(),
            ic_result.get('ic', 0),
            ic_result.get('p_value', 0),
            f"Decision: {result.get('decision', 'unknown')}",
        ))

        conn.commit()
        conn.close()
        print(f"Recorded validation: {alpha_id}")

    def record_lifecycle(self, alpha_id: str, event: str, reason: str = ""):
        """记录生命周期事件。"""
        conn = sqlite3.connect(self.knowledge_db)

        conn.execute("""
            INSERT INTO lifecycle (alpha_id, event, date, notes)
            VALUES (?, ?, ?, ?)
        """, (alpha_id, event, datetime.now().isoformat(), reason))

        conn.commit()
        conn.close()

    def get_alpha(self, alpha_id: str) -> Optional[Dict]:
        """获取 Alpha 档案。"""
        conn = sqlite3.connect(self.knowledge_db)
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM alphas WHERE id = ?", (alpha_id,)).fetchone()
        conn.close()
        return dict(row) if row else None

    def list_alphas(self) -> List[Dict]:
        """列出所有 Alpha。"""
        conn = sqlite3.connect(self.knowledge_db)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM alphas ORDER BY updated_at DESC").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_validations(self, alpha_id: str) -> List[Dict]:
        """获取 Alpha 的验证历史。"""
        conn = sqlite3.connect(self.knowledge_db)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM validations WHERE alpha_id = ? ORDER BY date DESC",
            (alpha_id,)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def generate_report(self) -> str:
        """生成 Knowledge Base 报告。"""
        alphas = self.list_alphas()
        lines = [
            "# Alpha Knowledge Base",
            "",
            f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"**Total Alphas:** {len(alphas)}",
            "",
            "| ID | Name | Status | Category |",
            "|-----|------|--------|----------|",
        ]

        for a in alphas:
            lines.append(f"| {a['id']} | {a['name']} | {a['status']} | {a.get('category', '-')} |")

        report = "\n".join(lines)

        # 保存到文件
        report_path = Path('D:/XNLH/quant/knowledge/ALPHA_KNOWLEDGE_BASE.md')
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(report)

        return report


def main():
    """CLI: python -m knowledge.registry_adapter sync|list|report"""
    import sys

    adapter = KnowledgeAdapter()

    if len(sys.argv) < 2 or sys.argv[1] == "sync":
        adapter.sync_all()

    elif sys.argv[1] == "list":
        alphas = adapter.list_alphas()
        if not alphas:
            print("No alphas in knowledge base.")
            return
        print(f"{'ID':<30} {'Name':<25} {'Status':<12}")
        print("-" * 70)
        for a in alphas:
            print(f"{a['id']:<30} {a['name']:<25} {a['status']:<12}")

    elif sys.argv[1] == "report":
        report = adapter.generate_report()
        print(report)

    else:
        print("Usage: python -m knowledge.registry_adapter sync|list|report")


if __name__ == "__main__":
    main()
