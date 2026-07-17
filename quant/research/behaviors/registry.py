"""
Event Registry — 市场行为注册表
================================
记录每个市场行为的研究结论。

用法:
    from research.behaviors.registry import EventRegistry

    reg = EventRegistry()

    # 注册新事件
    event = reg.register(
        name="crash_bounce_6h",
        category="crash",
        description="6h跌>8%后24h反弹",
        question="暴跌以后会不会反弹？",
    )

    # 记录结论
    reg.record_result(event.id, {
        'mean_return': 0.0209,
        'win_rate': 0.603,
        't_stat': 7.29,
        'p_value': 0.0000,
        'n_events': 1317,
        'yearly_stability': '5/7 years significant',
        'cost_survival': '20bps still significant',
        'best_conditions': 'RSI<30, High Vol',
        'best_assets': 'BTC, ETH, AAVE',
        'conclusion': 'REAL - conditional market behavior',
    })

    # 列出
    reg.list()
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any


DB_PATH = Path("D:/XNLH/data/event_registry.db")


class EventRegistry:
    """市场行为注册表。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT,
                description TEXT,
                question TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                status TEXT DEFAULT 'researching',
                conclusion TEXT,
                mean_return REAL,
                win_rate REAL,
                t_stat REAL,
                p_value REAL,
                n_events INTEGER,
                yearly_stability TEXT,
                cost_survival TEXT,
                best_conditions TEXT,
                best_assets TEXT,
                notes TEXT
            )
        """)
        conn.commit()
        conn.close()

    def register(self, name: str, category: str, description: str, question: str) -> Dict:
        """注册新事件。"""
        now = datetime.now().isoformat()
        event_id = f"{category}_{name}_{datetime.now().strftime('%Y%m%d')}"

        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR REPLACE INTO events (id, name, category, description, question, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (event_id, name, category, description, question, now, now))
        conn.commit()
        conn.close()

        return {'id': event_id, 'name': name, 'category': category}

    def record_result(self, event_id: str, results: Dict):
        """记录研究结果。"""
        now = datetime.now().isoformat()
        conn = sqlite3.connect(self.db_path)

        # Determine conclusion
        t_stat = results.get('t_stat', 0)
        p_value = results.get('p_value', 1)
        yearly = results.get('yearly_stability', '')
        cost = results.get('cost_survival', '')

        if p_value < 0.001 and '5/7' in yearly and '20bps' in cost:
            conclusion = 'REAL - strong market behavior'
        elif p_value < 0.01 and '4/7' in yearly:
            conclusion = 'LIKELY - needs more data'
        elif p_value < 0.05:
            conclusion = 'WEAK - conditional only'
        else:
            conclusion = 'NOT SIGNIFICANT'

        conn.execute("""
            UPDATE events SET
                updated_at = ?,
                status = 'completed',
                conclusion = ?,
                mean_return = ?,
                win_rate = ?,
                t_stat = ?,
                p_value = ?,
                n_events = ?,
                yearly_stability = ?,
                cost_survival = ?,
                best_conditions = ?,
                best_assets = ?,
                notes = ?
            WHERE id = ?
        """, (
            now, conclusion,
            results.get('mean_return'),
            results.get('win_rate'),
            results.get('t_stat'),
            results.get('p_value'),
            results.get('n_events'),
            results.get('yearly_stability'),
            results.get('cost_survival'),
            results.get('best_conditions'),
            results.get('best_assets'),
            results.get('notes'),
            event_id,
        ))
        conn.commit()
        conn.close()

    def get(self, event_id: str) -> Optional[Dict]:
        """获取事件详情。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        conn.close()
        return dict(row) if row else None

    def list(self, category: str = None) -> List[Dict]:
        """列出所有事件。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        if category:
            rows = conn.execute("SELECT * FROM events WHERE category = ? ORDER BY updated_at DESC", (category,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM events ORDER BY updated_at DESC").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def summary(self) -> str:
        """生成摘要报告。"""
        events = self.list()
        if not events:
            return "No events registered yet."

        lines = ["# Event Registry Summary\n"]
        lines.append(f"Total events: {len(events)}\n")

        by_status = {}
        for e in events:
            s = e.get('status', 'unknown')
            by_status[s] = by_status.get(s, 0) + 1
        for s, c in sorted(by_status.items()):
            lines.append(f"- {s}: {c}")

        lines.append("\n## Completed Events\n")
        for e in events:
            if e.get('status') == 'completed':
                lines.append(f"### {e['name']}")
                lines.append(f"- Category: {e['category']}")
                lines.append(f"- Question: {e['question']}")
                lines.append(f"- Conclusion: {e.get('conclusion', 'N/A')}")
                lines.append(f"- Mean Return: {e.get('mean_return', 0):.2%}")
                lines.append(f"- Win Rate: {e.get('win_rate', 0):.1%}")
                lines.append(f"- t-stat: {e.get('t_stat', 0):.2f}")
                lines.append(f"- p-value: {e.get('p_value', 0):.4f}")
                lines.append(f"- N Events: {e.get('n_events', 0)}")
                lines.append(f"- Yearly Stability: {e.get('yearly_stability', 'N/A')}")
                lines.append(f"- Best Conditions: {e.get('best_conditions', 'N/A')}")
                lines.append(f"- Best Assets: {e.get('best_assets', 'N/A')}")
                lines.append("")

        return "\n".join(lines)


if __name__ == '__main__':
    reg = EventRegistry()
    print(reg.summary())
