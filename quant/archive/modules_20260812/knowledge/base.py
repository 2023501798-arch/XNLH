"""
Alpha Knowledge Base
====================
每个Alpha的完整档案：假设、机制、验证、表现、衰减。

存储: SQLite (结构化) + Markdown (人类可读)

用法:
    python knowledge/base.py --list                    # 列出所有Alpha
    python knowledge/base.py --show ret_6h             # 查看详情
    python knowledge/base.py --add ret_6h              # 交互式添加
    python knowledge/base.py --update ret_6h --status candidate
    python knowledge/base.py --report                  # 生成报告
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, json
from datetime import datetime
from pathlib import Path

DB_PATH = 'D:/XNLH/data/knowledge.db'
REPORT_PATH = Path('D:/XNLH/quant/knowledge/ALPHA_KNOWLEDGE_BASE.md')

SCHEMA = """
CREATE TABLE IF NOT EXISTS alphas (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    hypothesis TEXT,
    mechanism TEXT,
    category TEXT,
    data_source TEXT,
    features TEXT,
    direction TEXT,
    timeframe TEXT,
    universe TEXT,
    status TEXT DEFAULT 'research',
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS validations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alpha_id TEXT NOT NULL,
    protocol_version TEXT,
    date TEXT,
    trades INTEGER,
    profit_factor REAL,
    win_rate REAL,
    sharpe REAL,
    max_drawdown REAL,
    total_return REAL,
    avg_return REAL,
    ic_mean REAL,
    ic_std REAL,
    p_value REAL,
    notes TEXT,
    FOREIGN KEY (alpha_id) REFERENCES alphas(id)
);

CREATE TABLE IF NOT EXISTS lifecycle (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alpha_id TEXT NOT NULL,
    event TEXT NOT NULL,
    date TEXT,
    details TEXT,
    FOREIGN KEY (alpha_id) REFERENCES alphas(id)
);

CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alpha_id TEXT NOT NULL,
    lesson TEXT NOT NULL,
    category TEXT,
    date TEXT,
    FOREIGN KEY (alpha_id) REFERENCES alphas(id)
);

CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alpha_id TEXT NOT NULL,
    title TEXT,
    url TEXT,
    relevance TEXT,
    FOREIGN KEY (alpha_id) REFERENCES alphas(id)
);
"""


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_alpha(alpha_id, name, hypothesis='', mechanism='', category='',
              data_source='', features='', direction='long', timeframe='4H',
              universe='BTC'):
    init_db()
    conn = get_conn()
    now = datetime.now().isoformat()
    conn.execute("""
        INSERT OR REPLACE INTO alphas
        (id, name, hypothesis, mechanism, category, data_source, features,
         direction, timeframe, universe, status, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,?)
    """, (alpha_id, name, hypothesis, mechanism, category, data_source,
          features, direction, timeframe, universe, 'research', now, now))
    conn.execute("""
        INSERT INTO lifecycle (alpha_id, event, date, details)
        VALUES (?, 'created', ?, ?)
    """, (alpha_id, now, f'Alpha "{name}" added to knowledge base'))
    conn.commit()
    conn.close()
    print(f'Added: {alpha_id}')


def add_validation(alpha_id, trades=0, pf=0, wr=0, sharpe=0, mdd=0,
                   total_ret=0, avg_ret=0, ic_mean=0, ic_std=0, p_val=0,
                   notes='', protocol='v1.1'):
    conn = get_conn()
    now = datetime.now().isoformat()
    conn.execute("""
        INSERT INTO validations
        (alpha_id, protocol_version, date, trades, profit_factor, win_rate,
         sharpe, max_drawdown, total_return, avg_return, ic_mean, ic_std, p_value, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (alpha_id, protocol, now, trades, pf, wr, sharpe, mdd,
          total_ret, avg_ret, ic_mean, ic_std, p_val, notes))
    conn.commit()
    conn.close()
    print(f'Validation added for {alpha_id}')


def update_status(alpha_id, status):
    conn = get_conn()
    now = datetime.now().isoformat()
    conn.execute("UPDATE alphas SET status=?, updated_at=? WHERE id=?",
                 (status, now, alpha_id))
    conn.execute("""
        INSERT INTO lifecycle (alpha_id, event, date, details)
        VALUES (?, ?, ?, ?)
    """, (alpha_id, f'status:{status}', now, f'Status changed to {status}'))
    conn.commit()
    conn.close()
    print(f'{alpha_id} -> {status}')


def add_lesson(alpha_id, lesson, category='general'):
    conn = get_conn()
    now = datetime.now().isoformat()
    conn.execute("""
        INSERT INTO lessons (alpha_id, lesson, category, date)
        VALUES (?,?,?,?)
    """, (alpha_id, lesson, category, now))
    conn.commit()
    conn.close()


def add_lifecycle(alpha_id, event, details=''):
    conn = get_conn()
    now = datetime.now().isoformat()
    conn.execute("""
        INSERT INTO lifecycle (alpha_id, event, date, details)
        VALUES (?,?,?,?)
    """, (alpha_id, event, now, details))
    conn.commit()
    conn.close()


def get_alpha(alpha_id):
    conn = get_conn()
    alpha = conn.execute("SELECT * FROM alphas WHERE id=?", (alpha_id,)).fetchone()
    if not alpha:
        print(f'Not found: {alpha_id}')
        return None
    validations = conn.execute(
        "SELECT * FROM validations WHERE alpha_id=? ORDER BY date DESC", (alpha_id,)
    ).fetchall()
    lifecycle = conn.execute(
        "SELECT * FROM lifecycle WHERE alpha_id=? ORDER BY date DESC", (alpha_id,)
    ).fetchall()
    lessons = conn.execute(
        "SELECT * FROM lessons WHERE alpha_id=?", (alpha_id,)
    ).fetchall()
    conn.close()
    return dict(alpha), [dict(v) for v in validations], [dict(l) for l in lifecycle], [dict(l) for l in lessons]


def list_alphas(status=None):
    conn = get_conn()
    if status:
        rows = conn.execute("SELECT * FROM alphas WHERE status=? ORDER BY category, id", (status,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM alphas ORDER BY category, id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def generate_report():
    conn = get_conn()
    alphas = conn.execute("SELECT * FROM alphas ORDER BY category, id").fetchall()

    lines = [
        '# Alpha Knowledge Base',
        '',
        f'*Updated: {datetime.now().strftime("%Y-%m-%d %H:%M")}*',
        '',
        '## Summary',
        '',
    ]

    # Status counts
    statuses = {}
    for a in alphas:
        s = a['status']
        statuses[s] = statuses.get(s, 0) + 1
    for s, cnt in sorted(statuses.items()):
        lines.append(f'- **{s}**: {cnt}')
    lines.append(f'- **Total**: {len(alphas)}')
    lines.append('')

    # By category
    categories = {}
    for a in alphas:
        cat = a['category'] or 'uncategorized'
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(a)

    for cat, cat_alphas in sorted(categories.items()):
        lines.append(f'## {cat.upper()}')
        lines.append('')
        for a in cat_alphas:
            vals = conn.execute(
                "SELECT * FROM validations WHERE alpha_id=? ORDER BY date DESC LIMIT 1",
                (a['id'],)
            ).fetchone()

            lines.append(f'### {a["id"]} — {a["name"]}')
            lines.append(f'- **Status**: {a["status"]}')
            lines.append(f'- **Hypothesis**: {a["hypothesis"]}')
            lines.append(f'- **Mechanism**: {a["mechanism"]}')
            lines.append(f'- **Direction**: {a["direction"]} | **Timeframe**: {a["timeframe"]} | **Universe**: {a["universe"]}')
            lines.append(f'- **Data**: {a["data_source"]} | **Features**: {a["features"]}')

            if vals:
                lines.append(f'- **Latest Validation** ({vals["date"][:10]}):')
                lines.append(f'  - Trades: {vals["trades"]} | PF: {vals["profit_factor"]:.2f} | WR: {vals["win_rate"]:.0f}%')
                lines.append(f'  - Sharpe: {vals["sharpe"]:.3f} | MDD: {vals["max_drawdown"]:.1f}% | Return: {vals["total_return"]:.1f}%')

            lessons = conn.execute("SELECT * FROM lessons WHERE alpha_id=?", (a['id'],)).fetchall()
            if lessons:
                lines.append(f'- **Lessons**:')
                for l in lessons:
                    lines.append(f'  - [{l["category"]}] {l["lesson"]}')

            lines.append('')

    conn.close()

    report = '\n'.join(lines)
    REPORT_PATH.write_text(report, encoding='utf-8')
    print(f'Report: {REPORT_PATH}')
    return report


def show_alpha(alpha_id):
    result = get_alpha(alpha_id)
    if not result:
        return
    alpha, validations, lifecycle, lessons = result

    print(f'\n{"="*60}')
    print(f'  {alpha["id"]} — {alpha["name"]}')
    print(f'{"="*60}')
    print(f'  Status: {alpha["status"]}')
    print(f'  Category: {alpha["category"]}')
    print(f'  Hypothesis: {alpha["hypothesis"]}')
    print(f'  Mechanism: {alpha["mechanism"]}')
    print(f'  Direction: {alpha["direction"]} | Timeframe: {alpha["timeframe"]} | Universe: {alpha["universe"]}')
    print(f'  Data: {alpha["data_source"]} | Features: {alpha["features"]}')

    if validations:
        print(f'\n  Validations:')
        for v in validations:
            print(f'    {v["date"][:10]} | PF={v["profit_factor"]:.2f} WR={v["win_rate"]:.0f}% '
                  f'N={v["trades"]} Sharpe={v["sharpe"]:.3f} MDD={v["max_drawdown"]:.1f}% '
                  f'Ret={v["total_return"]:.1f}%')

    if lifecycle:
        print(f'\n  Lifecycle:')
        for l in lifecycle:
            print(f'    {l["date"][:10]} | {l["event"]} | {l["details"]}')

    if lessons:
        print(f'\n  Lessons:')
        for l in lessons:
            print(f'    [{l["category"]}] {l["lesson"]}')

    print()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--show', metavar='ID')
    parser.add_argument('--report', action='store_true')
    parser.add_argument('--status', metavar='STATUS')
    args = parser.parse_args()

    init_db()

    if args.list:
        alphas = list_alphas(args.status)
        print(f'\n  {"ID":<25} {"Name":<25} {"Status":<12} {"Category":<12}')
        print(f'  {"-"*75}')
        for a in alphas:
            print(f'  {a["id"]:<25} {a["name"]:<25} {a["status"]:<12} {a["category"]:<12}')
        print(f'\n  Total: {len(alphas)}')
    elif args.show:
        show_alpha(args.show)
    elif args.report:
        generate_report()
    else:
        parser.print_help()
