"""Reproducible local Q1 receipts. No production/network operation is built in.

Run only against an isolated checkout and private XNLH_DATA_DIR. Raw process
return codes and every round are retained; slower/failed rounds are never dropped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import signal
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        result = hashlib.file_digest(stream, "sha256")
    return result.hexdigest()


def save(path: Path, data: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def command(
    argv: list[str], cwd: Path, env: dict[str, str], output: Path, timeout: int
) -> dict:
    """Capture the process status directly; timeout kills the whole local process group."""
    if output.exists():
        raise FileExistsError(output)
    started = datetime.now(timezone.utc).isoformat()
    start = time.monotonic()
    timed_out = False
    with output.open("wb") as stream:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            code = 124
    return {
        "argv": argv,
        "cwd": str(cwd),
        "started_utc": started,
        "elapsed_s": time.monotonic() - start,
        "proc_returncode": code,
        "timed_out": timed_out,
        "log": str(output),
        "log_sha256": digest(output),
    }


def statistics_for(values: list[float]) -> dict:
    if not values:
        return {"samples": 0}
    ordered = sorted(values)
    return {
        "samples": len(values),
        "min_s": ordered[0],
        "median_s": statistics.median(values),
        "p95_nearest_rank_s": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "max_s": ordered[-1],
    }


def gates(args: argparse.Namespace) -> int:
    work = args.worktree.resolve()
    data = args.data.resolve()
    output = args.output.resolve()
    if args.rounds != 20:
        raise ValueError("Q1 acceptance requires exactly 20 consecutive rounds")
    if output.exists():
        raise FileExistsError(
            "Use a new output directory; prior receipts must not be overwritten"
        )
    output.mkdir(parents=True)
    source = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=work, text=True
    ).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=work, text=True):
        raise ValueError("The measured checkout must be clean")
    inputs = {
        name: digest(data / name)
        for name in (
            "alpha_os.db",
            "hyperliquid_1h.db",
            "universe.db",
            "trading_log.db",
        )
    }
    env = dict(os.environ)
    env.update(
        XNLH_DATA_DIR=str(data), PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1"
    )
    env["PATH"] = (
        str(Path(args.python).parent)
        + ":/home/man_shan_ji/.cargo/bin:"
        + env.get("PATH", "")
    )
    argv = [args.python, "quant/scripts/code_check.py"] + (
        ["--full"] if args.full else []
    )
    metadata = {
        "source": source,
        "mode": "full" if args.full else "fast",
        "requested_rounds": 20,
        "inputs_before": inputs,
        "data": str(data),
        "rounds": [],
        "status": "running",
        "cache_note": "Existing default Go/compiler caches; no warmup or cache purge inside measured series. Not a claim of fully cold toolchain.",
        "go_env": subprocess.check_output(
            ["go", "env", "GOCACHE", "GOMODCACHE", "GOVERSION"], env=env, text=True
        ).splitlines(),
    }
    save(output / "series.json", metadata)
    for index in range(1, 21):
        receipt = command(argv, work, env, output / f"round-{index:02d}.log", 900)
        text = Path(receipt["log"]).read_text(encoding="utf-8", errors="replace")
        receipt.update(
            round=index,
            passed_items=re.findall(r"^  \[PASS\] (\S+)", text, re.MULTILINE),
            skipped_items=re.findall(r"^  \[SKIP\] (\S+)", text, re.MULTILINE),
            failed_items=re.findall(r"^  \[FAIL\] (\S+)", text, re.MULTILINE),
        )
        receipt["source_clean_after"] = not subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=work, text=True
        )
        receipt["source_unchanged"] = (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=work, text=True
            ).strip()
            == source
        )
        receipt["expected_checks"] = (
            len(receipt["passed_items"]) == (13 if args.full else 8)
            and len(receipt["skipped_items"]) == (0 if args.full else 5)
            and not receipt["failed_items"]
        )
        receipt["under_25s"] = receipt["elapsed_s"] <= 25
        metadata["rounds"].append(receipt)
        save(output / f"round-{index:02d}.json", receipt)
        save(output / "series.json", metadata)
        print(
            f"{metadata['mode']} {index:02d}/20 rc={receipt['proc_returncode']} {receipt['elapsed_s']:.3f}s checks={receipt['expected_checks']}",
            flush=True,
        )
        if (
            receipt["proc_returncode"]
            or not receipt["expected_checks"]
            or not receipt["source_clean_after"]
            or not receipt["source_unchanged"]
        ):
            metadata["status"] = "failed"
            break
    metadata["inputs_after"] = {name: digest(data / name) for name in inputs}
    metadata["database_files_unchanged"] = inputs == metadata["inputs_after"]
    receipts = metadata["rounds"]
    metadata["timing"] = statistics_for([r["elapsed_s"] for r in receipts])
    complete = len(receipts) == 20 and all(
        r["proc_returncode"] == 0
        and r["expected_checks"]
        and r["source_clean_after"]
        and r["source_unchanged"]
        for r in receipts
    )
    metadata["all_fast_rounds_under_25s"] = (
        all(r["under_25s"] for r in receipts) if not args.full else None
    )
    accepted = (
        complete
        and metadata["database_files_unchanged"]
        and (args.full or metadata["all_fast_rounds_under_25s"])
    )
    metadata["status"] = "verified" if accepted else "unmet"
    save(output / "series.json", metadata)
    return 0 if accepted else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--python", default="/home/man_shan_ji/xnlh-venv/bin/python")
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--full", action="store_true")
    return gates(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
