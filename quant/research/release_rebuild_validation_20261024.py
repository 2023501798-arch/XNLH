"""L3 offline release rebuild from a committed snapshot; no production access.

The Ubuntu Base rootfs must already contain its package/toolchain prerequisites.
Build A uses the host userspace, B the clean rootfs; both use empty targets,
locked vendored crates, the same pinned compiler, and disabled networking.
Both binaries are replayed in that rootfs against the same synthetic fixture.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import tarfile
import time
from pathlib import Path


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(argv, output, *, cwd=None, env=None, stdin=None, timeout=3600):
    if output.exists():
        raise FileExistsError(output)
    started = time.monotonic()
    with output.open("wb") as log:
        result = subprocess.run(
            argv,
            input=stdin,
            cwd=cwd,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    receipt = {
        "argv": argv,
        "cwd": str(cwd),
        "elapsed_s": time.monotonic() - started,
        "proc_returncode": result.returncode,
        "log_sha256": sha(output),
    }
    output.with_suffix(".json").write_text(json.dumps(receipt, indent=2) + "\n")
    if result.returncode:
        raise RuntimeError(f"{output}: process exited {result.returncode}")
    return receipt


def fixture(path):
    # Fixed, synthetic UTC bars; no blind/production market data or parameter search.
    c = sqlite3.connect(path)
    c.execute(
        "CREATE TABLE ohlcv_1h(symbol TEXT,ts TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)"
    )
    start = datetime.datetime(2026, 9, 1, tzinfo=datetime.timezone.utc)
    for symbol, sign in (("UP", 1), ("DOWN", -1)):
        for i in range(240):
            hour = i % 24
            step = min(max(hour - 13, 0), 3)
            o = 100 + sign * (0 if step <= 1 else step + 1)
            close = 100 + sign * (0 if step == 0 else step + 2)
            c.execute(
                "INSERT INTO ohlcv_1h VALUES(?,?,?,?,?,?,?)",
                (
                    symbol,
                    (start + datetime.timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S"),
                    o,
                    max(o, close) + 0.1,
                    min(o, close) - 0.1,
                    close,
                    1000.0,
                ),
            )
    c.commit()
    c.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worktree", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--rootfs", type=Path, required=True)
    a = p.parse_args()
    w = a.worktree.resolve()
    out = a.output.resolve()
    root = a.rootfs.resolve()
    if out.exists():
        raise FileExistsError(out)
    out.mkdir(parents=True)
    source = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=w, text=True
    ).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=w):
        raise ValueError("dirty source")
    scratch = w / "scratch"
    host = scratch / "l3-host"
    vendor = scratch / "l3-vendor"
    if host.exists() or vendor.exists() or (root / "build").exists():
        raise FileExistsError("fresh build directories required")
    host.mkdir()
    (root / "build").mkdir()
    (root / "input").mkdir(exist_ok=True)
    archive = out / "source.tar"
    with archive.open("wb") as f:
        subprocess.run(["git", "archive", source], cwd=w, stdout=f, check=True)
    for dest in (host / "source", root / "input/source"):
        dest.mkdir()
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")
    files = {
        str(x.relative_to(host / "source")): sha(x)
        for x in (host / "source").rglob("*")
        if x.is_file()
    }
    other = {
        str(x.relative_to(root / "input/source")): sha(x)
        for x in (root / "input/source").rglob("*")
        if x.is_file()
    }
    assert files == other
    assert not list((host / "source").rglob(".env"))
    run(
        ["cargo", "vendor", "--locked", "--offline", str(vendor)],
        out / "vendor.log",
        cwd=host / "source/quant-rs",
    )
    shutil.copytree(vendor, root / "build/vendor")
    compiler = Path(
        "/home/man_shan_ji/.rustup/toolchains/stable-x86_64-unknown-linux-gnu"
    )
    shutil.copytree(compiler, root / "opt/rust", ignore=shutil.ignore_patterns("share"))
    for home, vpath in (
        (host / "cargo", str(vendor)),
        (root / "build/cargo", "/build/vendor"),
    ):
        home.mkdir()
        (home / "config.toml").write_text(
            '[source.crates-io]\nreplace-with="vendored-sources"\n[source.vendored-sources]\ndirectory='
            + json.dumps(vpath)
            + "\n"
        )
    manifest = {
        "source": source,
        "source_tar_sha256": sha(archive),
        "tracked_files": files,
        "compiler_rustc_sha256": sha(compiler / "bin/rustc"),
        "compiler_cargo_sha256": sha(compiler / "bin/cargo"),
        "sharing": "Same WSL kernel and pinned compiler; independent rootfs userspace and empty targets; no host build artifacts mounted.",
        "release_command": "cargo build --release --offline --locked --bin xnlh-real --bin xnlh-ops --bin backtest-cli",
        "numeric_comparison": "exact JSON value equality, no numeric tolerance or omitted trades/bars",
        "runtime": "Both rebuilt outputs replayed inside the clean rootfs with networking disabled; real uses NullBroker dry-run.",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    build = [
        "cargo",
        "build",
        "--release",
        "--offline",
        "--locked",
        "--bin",
        "xnlh-real",
        "--bin",
        "xnlh-ops",
        "--bin",
        "backtest-cli",
    ]
    env = {
        "HOME": str(host),
        "PATH": str(compiler / "bin") + ":/usr/bin:/bin",
        "CARGO_HOME": str(host / "cargo"),
        "CARGO_TARGET_DIR": str(host / "target"),
        "CARGO_BUILD_JOBS": "2",
        "CARGO_NET_OFFLINE": "true",
    }
    run(
        ["nice", "-n", "10", "unshare", "-Urn", "--", *build],
        out / "host-build.log",
        cwd=host / "source/quant-rs",
        env=env,
    )
    mount = r"""set -euo pipefail
root="$1"
mount --make-rprivate /
for n in null zero random urandom; do mount --bind "/dev/$n" "$root/dev/$n"; done
mount -t proc proc "$root/proc"
chroot "$root" /usr/bin/env -i HOME=/root PATH=/opt/rust/bin:/usr/bin:/bin CARGO_HOME=/build/cargo CARGO_TARGET_DIR=/build/target CARGO_BUILD_JOBS=2 CARGO_NET_OFFLINE=true /bin/bash -s
"""

    def inside(script, name):
        # bash -s consumes the outer mount script; chroot's stdin continues below.
        full = mount.replace(
            " /bin/bash -s\n",
            " /bin/bash -c " + "'" + script.replace("'", "'\\''") + "'\n",
        )
        return run(
            ["nice", "-n", "10", "unshare", "-Urmpfn", "bash", "-s", str(root)],
            out / name,
            stdin=full.encode(),
        )

    inside("cd /input/source/quant-rs && " + " ".join(build), "rootfs-build.log")
    fixture(root / "input/fixture.db")
    (root / "tmp").mkdir(exist_ok=True)
    artifacts = {}
    for side, target in (
        ("a", host / "target/release"),
        ("b", root / "build/target/release"),
    ):
        dest = root / "input" / side
        dest.mkdir()
        for binary in ("xnlh-real", "xnlh-ops", "backtest-cli"):
            shutil.copy2(target / binary, dest / binary)
            artifacts[side + "/" + binary] = {
                "sha256": sha(dest / binary),
                "size": (dest / binary).stat().st_size,
            }
        inside(
            f"mkdir -p /tmp/run-{side} && cd /tmp/run-{side} && /input/{side}/backtest-cli --db-path /input/fixture.db --symbols UP,DOWN --json --equity-out /input/{side}/equity.json > /input/{side}/trades.json",
            f"backtest-{side}.log",
        )
        inside(
            f"mkdir -p /tmp/dry-{side} && cd /tmp/dry-{side} && XNLH_DATA_DIR=/tmp/dry-{side}/data XNLH_ALPHA_DB=/tmp/dry-{side}/data/alpha_os.db /input/{side}/xnlh-real --dry-run --once",
            f"dry-{side}.log",
        )
        inside(f"/input/{side}/xnlh-ops --help", f"ops-help-{side}.log")
    comparisons = {}
    for name in ("trades.json", "equity.json"):
        x = json.loads((root / "input/a" / name).read_text())
        y = json.loads((root / "input/b" / name).read_text())
        comparisons[name] = x == y
        for side in ("a", "b"):
            shutil.copy2(root / "input" / side / name, out / (side + "-" + name))
    curve = json.loads((root / "input/a/equity.json").read_text())
    directions = {t["direction"] for c in curve.values() for t in c["trades"]}
    (out / "coverage.json").write_text(
        json.dumps(
            {
                "directions": sorted(directions),
                "artifacts": artifacts,
                "comparisons": comparisons,
            },
            indent=2,
        )
        + "\n"
    )
    assert directions == {1, -1}, directions

    def normalize(text):
        text = re.sub(r"\x1b\[[0-9;]*m", "", text)
        text = re.sub(r"\b\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\b", "[UTC]", text)
        text = re.sub(r"xnlh-dry-run-\d+-\d+", "[DRY_DIR]", text)
        text = re.sub(r"/tmp/dry-[ab]", "/tmp/dry-SIDE", text)
        # Only explicitly printed HashSet membership order is canonicalized.
        text = re.sub(
            r'\{(?:"[^"\n]+"(?:, )?)+\}',
            lambda m: "{" + ", ".join(sorted(re.findall(r'"[^"\n]+"', m[0]))) + "}",
            text,
        )
        return text

    da = normalize((out / "dry-a.log").read_text())
    db = normalize((out / "dry-b.log").read_text())
    (out / "dry-a.normalized").write_text(da)
    (out / "dry-b.normalized").write_text(db)
    comparisons["dry_run"] = da == db
    comparisons["ops_help"] = (out / "ops-help-a.log").read_bytes() == (
        out / "ops-help-b.log"
    ).read_bytes()
    manifest.update(
        artifacts=artifacts,
        fixture_sha256=sha(root / "input/fixture.db"),
        comparisons=comparisons,
        trade_count=sum(len(c["trades"]) for c in curve.values()),
        bar_count=sum(len(c["timestamps"]) for c in curve.values()),
        status="verified" if all(comparisons.values()) else "unmet",
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not all(comparisons.values()):
        raise AssertionError(comparisons)


if __name__ == "__main__":
    main()
