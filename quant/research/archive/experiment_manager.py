"""
Experiment Manager
==================
记录所有实验，不重复测试。

每个实验记录:
- 特征组合
- 参数
- 结果 (IC, PF, WR, Sharpe, MDD)
- 结论 (pass/reject/marginal)
- 原因

用法:
    python research/experiment_manager.py --list         # 列出所有实验
    python research/experiment_manager.py --show 314     # 查看详情
    python research/experiment_manager.py --report       # 生成报告
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, json
from datetime import datetime
from pathlib import Path

DB_PATH = 'D:/XNLH/data/experiments.db'
REPORT_PATH = Path('D:/XNLH/quant/research/EXPERIMENT_LOG.md')

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    hypothesis TEXT,
    features TEXT,
    params TEXT,
    universe TEXT,
    timeframe TEXT,
    direction TEXT,
    -- Results
    trades INTEGER,
    profit_factor REAL,
    win_rate REAL,
    sharpe REAL,
    max_drawdown REAL,
    total_return REAL,
    avg_return REAL,
    ic_mean REAL,
    p_value REAL,
    -- Conclusion
    conclusion TEXT,
    reason TEXT,
    -- Metadata
    date TEXT,
    duration_seconds REAL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS experiment_features (
    experiment_id INTEGER,
    feature_name TEXT,
    feature_value TEXT,
    FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);
"""


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


def log_experiment(name, hypothesis='', features=None, params=None,
                   universe='BTC', timeframe='4H', direction='long',
                   trades=0, pf=0, wr=0, sharpe=0, mdd=0, total_ret=0,
                   avg_ret=0, ic_mean=0, p_val=0, conclusion='pending',
                   reason='', notes='', duration=0):
    """Log a new experiment."""
    conn = sqlite3.connect(DB_PATH)
    now = datetime.now().isoformat()
    features_str = json.dumps(features) if features else ''
    params_str = json.dumps(params) if params else ''

    conn.execute("""
        INSERT INTO experiments
        (name, hypothesis, features, params, universe, timeframe, direction,
         trades, profit_factor, win_rate, sharpe, max_drawdown, total_return,
         avg_return, ic_mean, p_value, conclusion, reason, date,
         duration_seconds, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (name, hypothesis, features_str, params_str, universe, timeframe,
          direction, trades, pf, wr, sharpe, mdd, total_ret, avg_ret,
          ic_mean, p_val, conclusion, reason, now, duration, notes))

    exp_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    if features:
        for f in features:
            conn.execute(
                "INSERT INTO experiment_features VALUES (?,?,?)",
                (exp_id, f, '')
            )

    conn.commit()
    conn.close()
    return exp_id


def check_duplicate(features, params=None, universe='BTC'):
    """Check if this experiment was already run."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    features_str = json.dumps(sorted(features)) if features else ''
    params_str = json.dumps(params, sort_keys=True) if params else ''

    rows = conn.execute("""
        SELECT * FROM experiments
        WHERE features=? AND params=? AND universe=?
        ORDER BY date DESC LIMIT 5
    """, (features_str, params_str, universe)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_experiment(exp_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (exp_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_experiments(conclusion=None, limit=50):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if conclusion:
        rows = conn.execute(
            "SELECT * FROM experiments WHERE conclusion=? ORDER BY date DESC LIMIT ?",
            (conclusion, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM experiments ORDER BY date DESC LIMIT ?",
            (limit,)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats():
    conn = sqlite3.connect(DB_PATH)
    stats = {}
    for conclusion in ['pass', 'reject', 'marginal', 'pending']:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM experiments WHERE conclusion=?", (conclusion,)
        ).fetchone()[0]
        stats[conclusion] = cnt
    stats['total'] = conn.execute("SELECT COUNT(*) FROM experiments").fetchone()[0]
    conn.close()
    return stats


def generate_report():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    stats = get_stats()
    lines = [
        '# Experiment Log',
        '',
        f'*Updated: {datetime.now().strftime("%Y-%m-%d %H:%M")}*',
        '',
        '## Summary',
        f'- Total: {stats["total"]}',
        f'- Pass: {stats["pass"]}',
        f'- Reject: {stats["reject"]}',
        f'- Marginal: {stats["marginal"]}',
        f'- Pending: {stats["pending"]}',
        '',
    ]

    # Recent experiments
    recent = conn.execute(
        "SELECT * FROM experiments ORDER BY date DESC LIMIT 20"
    ).fetchall()

    if recent:
        lines.append('## Recent Experiments')
        lines.append('')
        lines.append('| ID | Name | Features | PF | WR | Sharpe | Conclusion | Date |')
        lines.append('|-----|------|----------|-----|-----|--------|------------|------|')
        for r in recent:
            lines.append(
                f'| {r["id"]} | {r["name"]} | {r["features"][:30]} | '
                f'{r["profit_factor"]:.2f} | {r["win_rate"]:.0f}% | '
                f'{r["sharpe"]:.3f} | {r["conclusion"]} | {r["date"][:10]} |'
            )

    # Top experiments
    top = conn.execute("""
        SELECT * FROM experiments
        WHERE conclusion='pass'
        ORDER BY sharpe DESC LIMIT 10
    """).fetchall()

    if top:
        lines.extend(['', '## Top Experiments (by Sharpe)', ''])
        for r in top:
            lines.append(f'### #{r["id"]} — {r["name"]}')
            lines.append(f'- Hypothesis: {r["hypothesis"]}')
            lines.append(f'- Features: {r["features"]}')
            lines.append(f'- Result: PF={r["profit_factor"]:.2f}, WR={r["win_rate"]:.0f}%, '
                        f'Sharpe={r["sharpe"]:.3f}, MDD={r["max_drawdown"]:.1f}%')
            lines.append(f'- Conclusion: {r["conclusion"]} — {r["reason"]}')
            lines.append('')

    # Failed experiments (lessons)
    failed = conn.execute("""
        SELECT * FROM experiments
        WHERE conclusion='reject'
        ORDER BY date DESC LIMIT 10
    """).fetchall()

    if failed:
        lines.extend(['', '## Failed Experiments (Lessons)', ''])
        for r in failed:
            lines.append(f'- **{r["name"]}**: {r["reason"]} '
                        f'(PF={r["profit_factor"]:.2f}, {r["features"][:30]})')

    conn.close()

    report = '\n'.join(lines)
    REPORT_PATH.write_text(report, encoding='utf-8')
    print(f'Report: {REPORT_PATH}')


def show_experiment(exp_id):
    exp = get_experiment(exp_id)
    if not exp:
        print(f'Not found: #{exp_id}')
        return
    print(f'\n{"="*60}')
    print(f'  Experiment #{exp["id"]}: {exp["name"]}')
    print(f'{"="*60}')
    print(f'  Date: {exp["date"]}')
    print(f'  Hypothesis: {exp["hypothesis"]}')
    print(f'  Features: {exp["features"]}')
    print(f'  Params: {exp["params"]}')
    print(f'  Universe: {exp["universe"]} | Timeframe: {exp["timeframe"]} | Direction: {exp["direction"]}')
    print(f'  ---')
    print(f'  Trades: {exp["trades"]} | PF: {exp["profit_factor"]:.2f} | WR: {exp["win_rate"]:.0f}%')
    print(f'  Sharpe: {exp["sharpe"]:.3f} | MDD: {exp["max_drawdown"]:.1f}% | Return: {exp["total_return"]:.1f}%')
    print(f'  IC: {exp["ic_mean"]:.4f} | p-value: {exp["p_value"]:.4f}')
    print(f'  ---')
    print(f'  Conclusion: {exp["conclusion"]}')
    print(f'  Reason: {exp["reason"]}')
    if exp['notes']:
        print(f'  Notes: {exp["notes"]}')
    print()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--show', type=int, metavar='ID')
    parser.add_argument('--report', action='store_true')
    parser.add_argument('--stats', action='store_true')
    args = parser.parse_args()

    init_db()

    if args.list:
        exps = list_experiments()
        print(f'\n  {"ID":>5} {"Name":<25} {"PF":>6} {"WR":>5} {"Sharpe":>7} {"Conclusion":<10} {"Date":<12}')
        print(f'  {"-"*75}')
        for e in exps:
            print(f'  {e["id"]:>5} {e["name"]:<25} {e["profit_factor"]:>5.2f} {e["win_rate"]:>4.0f}% '
                  f'{e["sharpe"]:>6.3f} {e["conclusion"]:<10} {e["date"][:10]}')
        print(f'\n  Total: {len(exps)}')
    elif args.show:
        show_experiment(args.show)
    elif args.report:
        generate_report()
    elif args.stats:
        stats = get_stats()
        print(f'\n  Experiments: {stats["total"]}')
        print(f'  Pass: {stats["pass"]} | Reject: {stats["reject"]} | '
              f'Marginal: {stats["marginal"]} | Pending: {stats["pending"]}')
    else:
        parser.print_help()
