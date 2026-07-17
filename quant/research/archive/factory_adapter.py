"""
Alpha Factory Adapter
=====================
连接旧 research/alpha_factory_v4.py 和新 alpha/registry.py。

旧代码负责发现（自动扫描）。
新代码负责管理（生命周期）。

用法:
    from research.factory_adapter import FactoryAdapter

    adapter = FactoryAdapter()

    # 从 Alpha Factory 报告导入发现
    adapter.import_from_report('D:/XNLH/quant/reports/alpha_factory_2026-07-03.md')

    # 列出所有发现
    adapter.list_discoveries()
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import re
from datetime import datetime
from pathlib import Path
from typing import List, Dict


class FactoryAdapter:
    """连接 Alpha Factory 和 Alpha Registry。"""

    def __init__(self):
        self.alpha_registry_db = 'D:/XNLH/data/alpha_registry.db'
        self.knowledge_db = 'D:/XNLH/data/knowledge.db'

    def import_from_report(self, report_path: str) -> List[Dict]:
        """从 Alpha Factory 报告导入发现。"""
        path = Path(report_path)
        if not path.exists():
            print(f"Report not found: {report_path}")
            return []

        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()

        discoveries = self._parse_report(content)
        print(f"Parsed {len(discoveries)} discoveries from {path.name}")

        # 注册到 Alpha Registry
        registered = 0
        for d in discoveries:
            if self._register_discovery(d):
                registered += 1

        print(f"Registered {registered} new alphas")
        return discoveries

    def _parse_report(self, content: str) -> List[Dict]:
        """解析 Alpha Factory 报告。"""
        discoveries = []
        current_category = ""

        for line in content.split('\n'):
            # 检测类别
            if line.startswith('### '):
                current_category = line.replace('### ', '').strip()

            # 检测发现
            match = re.match(r'- (\w+) \((\w+), fwd=(\d+)\): IC=([+-]?\d+\.\d+), p=(\d+\.\d+)', line)
            if match:
                feature = match.group(1)
                symbol = match.group(2)
                fwd = int(match.group(3))
                ic = float(match.group(4))
                p_value = float(match.group(5))

                discoveries.append({
                    'feature': feature,
                    'symbol': symbol,
                    'fwd_bars': fwd,
                    'ic': ic,
                    'p_value': p_value,
                    'category': current_category,
                    'significant': p_value < 0.01,
                })

        return discoveries

    def _register_discovery(self, discovery: Dict) -> bool:
        """将发现注册到 Alpha Registry。"""
        import sqlite3

        alpha_id = f"factory_{discovery['feature']}_{discovery['symbol']}"

        conn = sqlite3.connect(self.alpha_registry_db)
        existing = conn.execute("SELECT id FROM alphas WHERE id = ?", (alpha_id,)).fetchone()

        if existing:
            conn.close()
            return False

        now = datetime.now().isoformat()
        conn.execute("""
            INSERT INTO alphas (id, name, type, description, created_at, updated_at, status, ic)
            VALUES (?, ?, ?, ?, ?, ?, 'candidate', ?)
        """, (
            alpha_id,
            f"{discovery['feature']} ({discovery['symbol']})",
            discovery['category'],
            f"IC={discovery['ic']:.4f}, fwd={discovery['fwd_bars']}bars, p={discovery['p_value']:.6f}",
            now, now, discovery['ic'],
        ))

        conn.commit()
        conn.close()
        return True

    def list_discoveries(self) -> List[Dict]:
        """列出所有从 Alpha Factory 导入的发现。"""
        import sqlite3
        conn = sqlite3.connect(self.alpha_registry_db)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM alphas WHERE id LIKE 'factory_%' ORDER BY ic DESC"
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def generate_report(self) -> str:
        """生成发现报告。"""
        discoveries = self.list_discoveries()
        lines = [
            "# Alpha Factory Discoveries",
            "",
            f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"**Total:** {len(discoveries)}",
            "",
            "| ID | Feature | IC | Status |",
            "|-----|---------|-----|--------|",
        ]

        for d in discoveries:
            ic = f"{d['ic']:.4f}" if d['ic'] else "-"
            lines.append(f"| {d['id']} | {d['name']} | {ic} | {d['status']} |")

        return "\n".join(lines)


def main():
    """CLI: python -m research.factory_adapter import|list"""
    import sys

    adapter = FactoryAdapter()

    if len(sys.argv) < 2 or sys.argv[1] == "list":
        discoveries = adapter.list_discoveries()
        if not discoveries:
            print("No Alpha Factory discoveries registered.")
            return
        print(f"{'ID':<40} {'Name':<35} {'IC':>8} {'Status':<12}")
        print("-" * 100)
        for d in discoveries:
            ic = f"{d['ic']:.4f}" if d['ic'] else "-"
            print(f"{d['id']:<40} {d['name']:<35} {ic:>8} {d['status']:<12}")

    elif sys.argv[1] == "import":
        if len(sys.argv) < 3:
            print("Usage: python -m research.factory_adapter import <report.md>")
            return
        adapter.import_from_report(sys.argv[2])

    else:
        print("Usage: python -m research.factory_adapter import|list")


if __name__ == "__main__":
    main()
