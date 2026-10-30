"""Read-only description of a fixed pre-blind backtest ledger; never tunes/replays a strategy."""
import argparse
import hashlib
import itertools
import json
import math
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

# Works both from quant/research and the archived study directory.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").exists())
sys.path[:0] = [str(ROOT), str(ROOT / "quant")]
EXPERIMENT = "EXP-20261012-060122-0843b791b3bc473aa8f015e1953e7954"
CUTOFF = "2026-09-29 00:00:00"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def time_of(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def streak_bounds(rows):
    """Enumerate possible signs within equal exit timestamps; do not invent a tie order."""
    states = {(0, 0)}
    for _, group in itertools.groupby(rows, key=lambda row: row["exit_time"]):
        signs = [row["capital_return"] < 0 for row in group]
        sequences = (
            tuple(index in positions for index in range(len(signs)))
            for positions in itertools.combinations(range(len(signs)), sum(signs))
        )
        sequences = tuple(sequences)
        updated = set()
        for current, longest in states:
            for sequence in sequences:
                streak, maximum = current, longest
                for loss in sequence:
                    streak = streak + 1 if loss else 0
                    maximum = max(maximum, streak)
                updated.add((streak, maximum))
        states = updated
    return [min(s[1] for s in states), max(s[1] for s in states)] if states else [0, 0]


def analyze(ledger):
    # Only existing stored experiments; no constructor that creates tables.
    before = digest(ledger)
    wal = Path(str(ledger) + "-wal")
    wal_before = digest(wal) if wal.exists() else None
    conn = sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    metadata = dict(conn.execute(
        "SELECT id,name,created_at,initial_capital,"
        "json_extract(config_json,'$.run_config') AS config "
        "FROM experiments WHERE id=?", (EXPERIMENT,)
    ).fetchone())
    config = json.loads(metadata.pop("config"))
    rows = [dict(row) for row in conn.execute(
        "SELECT trade_idx,symbol,entry_time,exit_time,pos,entry_price,exit_price,"
        "exit_type,bars_held,pnl_pct,capital_return,mae,mfe,initial_stop,funding_paid "
        "FROM experiment_trades WHERE experiment_id=? "
        "AND entry_time<? AND exit_time<? "
        "ORDER BY exit_time,entry_time,symbol,trade_idx",
        (EXPERIMENT, CUTOFF, CUTOFF),
    )]
    period_rows = [dict(row) for row in conn.execute(
        "SELECT json_extract(j.value,'$.eval_date') AS eval_date,"
        "json_extract(j.value,'$.gate') AS gate,"
        "json_extract(j.value,'$.passed') AS passed,"
        "json_extract(j.value,'$.total_trades') AS total_trades,"
        "json_extract(j.value,'$.assets') AS assets "
        "FROM experiments e,json_each(e.config_json,'$.periods') j "
        "WHERE e.id=? AND datetime(json_extract(j.value,'$.eval_date'),?)<=? "
        "ORDER BY eval_date",
        (EXPERIMENT, "+"+str(config["schedule"]["forward_days"])+" days", CUTOFF),
    )]
    sql_counts = tuple(conn.execute(
        "SELECT COUNT(*),SUM(capital_return>0),SUM(capital_return<0),"
        "SUM(capital_return<0 AND exit_type LIKE 'fixed_sl%'),"
        "SUM(capital_return<0 AND bars_held=0 AND exit_type LIKE 'fixed_sl%') "
        "FROM experiment_trades WHERE experiment_id=? AND entry_time<? AND exit_time<?",
        (EXPERIMENT, CUTOFF, CUTOFF),
    ).fetchone())
    conn.close()
    assert rows, "No eligible historical trades"
    for row in rows:
        assert time_of(row["entry_time"]) <= time_of(row["exit_time"]) < time_of(CUTOFF)
        assert all(math.isfinite(row[k]) for k in ["pnl_pct", "capital_return", "entry_price", "exit_price"])
    from quant.backtest.pipeline.operators import BreakoutSignalOperator, PlanCExitOperator
    current_signal = BreakoutSignalOperator().params
    current_exit = PlanCExitOperator().params
    stored_signal = config["operators"]["signal"]["parameters"]["params"]
    stored_exit = config["operators"]["exit"]["parameters"]["params"]
    differences = {}
    for section, saved, current in [("signal", stored_signal, current_signal), ("exit", stored_exit, current_exit)]:
        for key in sorted(set(saved) | set(current)):
            if saved.get(key) != current.get(key):
                differences[section + "." + key] = {"stored": saved.get(key), "current": current.get(key)}
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["entry_time"], row["pos"])].append(row)
    groups = []
    for (entry, direction), members in sorted(grouped.items()):
        groups.append({
            "entry_time": entry, "direction": direction, "count": len(members),
            "losses": sum(x["capital_return"] < 0 for x in members),
            "all_loss": all(x["capital_return"] < 0 for x in members),
            "all_fixed_stop": all(x["exit_type"].startswith("fixed_sl") for x in members),
            "members": members,
        })
    daily = defaultdict(list)
    for row in rows:
        daily[(row["entry_time"][:10], row["pos"])].append(row)
    daily_losses = [
        {"entry_date": day, "direction": direction, "count": len(members), "members": members}
        for (day, direction), members in sorted(daily.items())
        if len(members) >= 3 and all(x["capital_return"] < 0 for x in members)
    ]
    certain_runs, current_run = [], []
    for _, group in itertools.groupby(rows, key=lambda row: row["exit_time"]):
        group = list(group)
        if all(row["capital_return"] < 0 for row in group):
            current_run.extend(group)
        else:
            if current_run:
                certain_runs.append(current_run)
            current_run = []
    if current_run:
        certain_runs.append(current_run)
    entries = sorted({x["entry_time"] for x in rows})
    gaps = [{"from": a, "to": b, "days": (time_of(b) - time_of(a)).total_seconds() / 86400}
            for a, b in zip(entries, entries[1:])]
    result = {
        "metadata": metadata, "ledger_sha256": before, "exclusive_cutoff_utc": CUTOFF,
        "observed_range": {"first_entry": min(x["entry_time"] for x in rows),
                           "last_exit": max(x["exit_time"] for x in rows)},
        "stored_run_config": config, "current_default_parameter_differences": differences,
        "trade_count": len(rows), "wins": sum(x["capital_return"] > 0 for x in rows),
        "losses": sum(x["capital_return"] < 0 for x in rows),
        "flat": sum(x["capital_return"] == 0 for x in rows),
        "exit_types": dict(Counter(x["exit_type"] for x in rows)),
        "losing_fixed_stops": sum(x["capital_return"] < 0 and x["exit_type"].startswith("fixed_sl") for x in rows),
        "zero_bar_fixed_stops": sum(x["capital_return"] < 0 and x["bars_held"] == 0 and x["exit_type"].startswith("fixed_sl") for x in rows),
        "maximum_consecutive_loss_trade_bounds": streak_bounds(rows),
        "same_entry_direction_groups": groups,
        "three_plus_all_loss_groups": [g for g in groups if g["count"] >= 3 and g["all_loss"]],
        "three_plus_all_fixed_stop_loss_groups": [g for g in groups if g["count"] >= 3 and g["all_loss"] and g["all_fixed_stop"]],
        "longest_between_entry_gap": max(gaps, key=lambda x: x["days"]) if gaps else None,
        "certain_loss_runs": certain_runs,
        "three_plus_same_day_direction_all_loss_groups": daily_losses,
        "fully_pre_cutoff_periods": period_rows,
        "trades": rows,
        "limits": [
            "Historical stored ledger, not an October-29 replay or a fresh current-code backtest.",
            "Only pre-cutoff trade rows consumed; no later trade outcomes or OHLCV loaded.",
            "Exit timestamps can tie; consecutive-loss count is reported as bounds.",
            "Gate refresh was rotation-start, not the live daily schedule; gaps cannot all be assigned to the gate.",
            "Stored per-leg PnL/returns are not portfolio drawdown or dollar risk; no loss percentages summed as account PnL.",
            "Historical fees/slippage/funding are assumptions, not actual exchange fill costs.",
            "A fixed stop proves a failed trade, not an intrabar total-reversal path.",
        ],
    }
    assert sql_counts == (
        result["trade_count"], result["wins"], result["losses"],
        result["losing_fixed_stops"], result["zero_bar_fixed_stops"]
    ), "Independent SQL/Python summaries disagree"
    result["independent_sql_counts_match"] = True
    assert digest(ledger) == before, "Ledger changed during analysis"
    assert (digest(wal) if wal.exists() else None) == wal_before, "WAL changed during analysis"
    result["ledger_unchanged"] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=ROOT / "data/experiments.db")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.ledger.resolve(strict=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    compact = {k: v for k, v in result.items() if k not in ["stored_run_config", "trades", "same_entry_direction_groups", "certain_loss_runs", "three_plus_same_day_direction_all_loss_groups"]}
    print(json.dumps(compact, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
