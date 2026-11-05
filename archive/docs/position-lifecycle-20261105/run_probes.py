"""Reproduce offline lifecycle observations against the frozen candidate; no production access."""
from __future__ import annotations
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import time

SOURCE = "e6ab9a7"
REPO = Path(__file__).resolve().parents[3]
ARTIFACTS = Path(__file__).resolve().parent

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def main() -> int:
    base = REPO / "scratch/position-lifecycle-20261105"
    base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    snapshot = run / "snapshot"
    snapshot.mkdir()
    commit = subprocess.check_output(["git", "rev-parse", SOURCE], cwd=REPO, text=True).strip()
    command = ["git", "archive", commit, "quant-rs", "contracts", "archive/docs/manual-close-20261102"]
    archive = subprocess.Popen(command, cwd=REPO, stdout=subprocess.PIPE)
    assert archive.stdout is not None
    try:
        with tarfile.open(fileobj=archive.stdout, mode="r|") as stream:
            stream.extractall(snapshot, filter="data")
    finally:
        archive.stdout.close()
    if archive.wait() != 0:
        raise RuntimeError("source archive failed")
    engine = snapshot / "quant-rs/bins/xnlh-real/src/engine.rs"
    original = engine.read_bytes()
    text = original.decode()
    if text.count("mod tests {") != 1:
        raise RuntimeError("test injection point changed")
    engine.write_text(text.replace("mod tests {", 'mod tests {\n    include!("position_lifecycle_probe.rs");', 1))
    probes = (ARTIFACTS / "probes.rs").read_bytes()
    (engine.parent / "position_lifecycle_probe.rs").write_bytes(probes)
    args = ["/home/man_shan_ji/.cargo/bin/cargo", "test", "--locked", "--offline", "-p", "xnlh-real", "lifecycle_audit_", "--", "--nocapture", "--test-threads=1"]
    env = dict(os.environ, CARGO_TARGET_DIR="/home/man_shan_ji/.cargo_target_cache/xnlh", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="")
    started = time.monotonic()
    log = run / "output.log"
    with log.open("wb") as output:
        proc = subprocess.run(args, cwd=snapshot / "quant-rs", env=env, stdout=output, stderr=subprocess.STDOUT)
    raw = log.read_bytes()
    observations = []
    for line in raw.decode(errors="replace").splitlines():
        if line.startswith("OBS "):
            name, payload = line[4:].split(" ", 1)
            observations.append({"name": name, "value": json.loads(payload)})
    receipt = {
        "schema": 1, "source_commit": commit,
        "original_engine_sha256": sha(original),
        "probe_sha256": sha(probes), "runner_sha256": sha(Path(__file__).read_bytes()),
        "argv": args, "proc_returncode": proc.returncode,
        "elapsed_s": time.monotonic() - started, "log_sha256": sha(raw),
        "meaning": "Assertions reproduce current behavior; probe success is not system safety acceptance",
        "production_access": False, "observations": observations,
    }
    (run / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    resolved = snapshot.resolve()
    if not resolved.is_relative_to(base.resolve()) or resolved.name != "snapshot":
        raise RuntimeError("unexpected cleanup path")
    shutil.rmtree(resolved)
    print(json.dumps({"run": str(run), "proc_returncode": proc.returncode, "observations": len(observations)}, indent=2))
    return proc.returncode

if __name__ == "__main__":
    raise SystemExit(main())
