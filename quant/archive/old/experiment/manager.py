"""
Experiment Manager — 实验管理
==============================
统一实验入口，自动保存配置、结果、报告。

用法:
    from experiment.manager import ExperimentManager

    mgr = ExperimentManager()

    # 开始实验
    exp = mgr.start(
        name="ask_pressure_v1",
        dataset_id="OB_20260710_V1",
        config={"threshold": -0.3, "tp": 0.005, "sl": 0.01},
    )

    # 跑回测...
    result = {"trades": 324, "pf": 1.08, "mdd": -0.07, "wr": 0.707}

    # 保存结果
    mgr.finish(exp.id, result, conclusion="horizon mismatch")
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any


DB_PATH = Path("D:/XNLH/data/experiments.db")
REPORTS_DIR = Path("D:/XNLH/quant/reports/experiments")


@dataclass
class Experiment:
    id: str
    name: str
    dataset_id: str
    created_at: str
    status: str  # running / completed / failed
    config: str  # JSON
    conclusion: str
    trades: int
    pnl: float
    sharpe: float
    pf: float
    mdd: float
    win_rate: float
    report_path: str


class ExperimentManager:
    """实验管理器。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS experiments (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                dataset_id TEXT,
                created_at TEXT NOT NULL,
                status TEXT DEFAULT 'running',
                config TEXT,
                conclusion TEXT,
                trades INTEGER DEFAULT 0,
                pnl REAL DEFAULT 0,
                sharpe REAL DEFAULT 0,
                pf REAL DEFAULT 0,
                mdd REAL DEFAULT 0,
                win_rate REAL DEFAULT 0,
                report_path TEXT
            )
        """)
        conn.commit()
        conn.close()

    def start(
        self,
        name: str,
        dataset_id: str = "",
        config: Dict[str, Any] = None,
    ) -> Experiment:
        """开始一个新实验。"""
        now = datetime.now()
        exp_id = f"EXP_{now.strftime('%Y%m%d_%H%M%S')}"

        exp = Experiment(
            id=exp_id,
            name=name,
            dataset_id=dataset_id,
            created_at=now.isoformat(),
            status="running",
            config=json.dumps(config or {}, ensure_ascii=False),
            conclusion="",
            trades=0,
            pnl=0.0,
            sharpe=0.0,
            pf=0.0,
            mdd=0.0,
            win_rate=0.0,
            report_path="",
        )

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """INSERT INTO experiments
            (id, name, dataset_id, created_at, status, config,
             conclusion, trades, pnl, sharpe, pf, mdd, win_rate, report_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (exp.id, exp.name, exp.dataset_id, exp.created_at, exp.status,
             exp.config, exp.conclusion, exp.trades, exp.pnl, exp.sharpe,
             exp.pf, exp.mdd, exp.win_rate, exp.report_path),
        )
        conn.commit()
        conn.close()

        print(f"Experiment started: {exp.id} ({name})")
        return exp

    def finish(
        self,
        exp_id: str,
        result: Dict[str, Any],
        conclusion: str = "",
    ) -> Experiment:
        """完成实验，保存结果。"""
        # 生成报告目录
        report_dir = REPORTS_DIR / exp_id
        report_dir.mkdir(parents=True, exist_ok=True)

        # 保存 config
        exp = self.get(exp_id)
        if exp:
            config_path = report_dir / "config.json"
            with open(config_path, "w") as f:
                f.write(exp.config)

        # 保存 metrics
        metrics_path = report_dir / "metrics.json"
        with open(metrics_path, "w") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        # 保存 trades.csv
        trades = result.get("trades_list", [])
        if trades:
            trades_path = report_dir / "trades.csv"
            import csv
            with open(trades_path, "w", newline="") as f:
                if trades:
                    writer = csv.DictWriter(f, fieldnames=trades[0].keys())
                    writer.writeheader()
                    writer.writerows(trades)

        # 生成报告
        report_path = report_dir / "report.md"
        self._generate_report(exp_id, result, conclusion, report_path)

        # 更新数据库
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """UPDATE experiments SET
            status = 'completed', conclusion = ?,
            trades = ?, pnl = ?, sharpe = ?, pf = ?, mdd = ?, win_rate = ?,
            report_path = ?
            WHERE id = ?""",
            (
                conclusion,
                result.get("trades", 0),
                result.get("pnl", 0.0),
                result.get("sharpe", 0.0),
                result.get("pf", 0.0),
                result.get("mdd", 0.0),
                result.get("win_rate", 0.0),
                str(report_path),
                exp_id,
            ),
        )
        conn.commit()
        conn.close()

        exp = self.get(exp_id)
        print(f"Experiment finished: {exp_id}")
        print(f"  Trades: {result.get('trades', 0)} | PF: {result.get('pf', 0):.2f} | "
              f"WR: {result.get('win_rate', 0)*100:.1f}% | MDD: {result.get('mdd', 0)*100:.1f}%")
        return exp

    def fail(self, exp_id: str, reason: str):
        """标记实验失败。"""
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE experiments SET status = 'failed', conclusion = ? WHERE id = ?",
            (reason, exp_id),
        )
        conn.commit()
        conn.close()
        print(f"Experiment failed: {exp_id} — {reason}")

    def get(self, exp_id: str) -> Optional[Experiment]:
        """获取实验。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM experiments WHERE id = ?", (exp_id,)
        ).fetchone()
        conn.close()
        if row:
            return Experiment(**dict(row))
        return None

    def list_all(self, limit: int = 50) -> List[Experiment]:
        """列出最近实验。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM experiments ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        conn.close()
        return [Experiment(**dict(r)) for r in rows]

    def list_by_name(self, name: str) -> List[Experiment]:
        """列出同名实验历史。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM experiments WHERE name = ? ORDER BY created_at DESC",
            (name,),
        ).fetchall()
        conn.close()
        return [Experiment(**dict(r)) for r in rows]

    def _generate_report(self, exp_id: str, result: Dict, conclusion: str, path: Path):
        """生成 Markdown 报告。"""
        lines = [
            f"# Experiment Report: {exp_id}",
            "",
            f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## Results",
            "",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Trades | {result.get('trades', 0)} |",
            f"| Win Rate | {result.get('win_rate', 0)*100:.1f}% |",
            f"| Profit Factor | {result.get('pf', 0):.2f} |",
            f"| Sharpe | {result.get('sharpe', 0):.2f} |",
            f"| Max Drawdown | {result.get('mdd', 0)*100:.1f}% |",
            f"| Total PnL | {result.get('pnl', 0):+.2f}U |",
            "",
        ]

        if conclusion:
            lines.extend([
                "## Conclusion",
                "",
                conclusion,
                "",
            ])

        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


def main():
    """CLI: python -m experiment.manager list"""
    import sys

    mgr = ExperimentManager()

    if len(sys.argv) < 2 or sys.argv[1] == "list":
        exps = mgr.list_all()
        if not exps:
            print("No experiments recorded.")
            return
        print(f"{'ID':<25} {'Name':<25} {'Status':<10} {'PF':>6} {'WR':>6} {'MDD':>8} {'Trades':>7}")
        print("-" * 95)
        for e in exps:
            wr = f"{e.win_rate*100:.0f}%" if e.win_rate else "-"
            pf = f"{e.pf:.2f}" if e.pf else "-"
            mdd = f"{e.mdd*100:.1f}%" if e.mdd else "-"
            print(f"{e.id:<25} {e.name:<25} {e.status:<10} {pf:>6} {wr:>6} {mdd:>8} {e.trades:>7}")
    else:
        print(f"Usage: python -m experiment.manager list")


if __name__ == "__main__":
    main()
