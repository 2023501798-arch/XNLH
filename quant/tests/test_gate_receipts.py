"""Gate receipts capture real subprocess status, not PASS-looking terminal strings."""
import contextlib
import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from quant.scripts import code_check as gate
from quant.scripts import gate_receipt as receipts


def fixture_gate(tmp_path, body):
    root = tmp_path / "repo"
    root.mkdir()
    script = root / "fake_gate.py"
    script.write_text("from pathlib import Path\nimport json,sys,os,signal,time\nevents=Path(sys.argv[sys.argv.index('--_gate-events')+1])\n" + body)
    return root, script


def capture(root, script, args=()):
    out, err = io.StringIO(), io.StringIO()
    previous = set((root / "scratch/code-check").glob("*/receipt.json"))
    code = receipts.capture_gate(script, list(args), root, stdout=out, stderr=err)
    created = set((root / "scratch/code-check").glob("*/receipt.json")) - previous
    assert len(created) == 1
    path = created.pop()
    return code, json.loads(path.read_text()), path.parent, out, err


def test_receipt_never_infers_success_from_terminal(tmp_path):
    root, script = fixture_gate(tmp_path, "print('13/13 PASS',flush=True)\nprint('stderr retained',file=sys.stderr,flush=True)\nraise SystemExit(7)\n")
    code, result, directory, out, _ = capture(root, script, ["--full"])
    assert code == result["proc_returncode"] == result["parent_returncode"] == 7
    assert result["status"] == "failed" and result["full_gate_passed"] is False
    assert result["elapsed_s"] >= result["child_elapsed_s"] >= 0
    raw = (directory / "output.log").read_bytes()
    assert b"13/13 PASS" in raw and b"stderr retained" in raw
    assert hashlib.sha256(raw).hexdigest() == result["log_sha256"]
    assert "13/13 PASS" in out.getvalue()
    assert (directory / "started.json").exists()


def test_receipt_unique_runs_and_no_automatic_import_writes(tmp_path):
    root, script = fixture_gate(tmp_path, "print('once')\n")
    first = capture(root, script)[2]
    original = (first / "output.log").read_bytes()
    second = capture(root, script)[2]
    assert first != second
    assert (first / "output.log").read_bytes() == original
    assert gate._RECEIPT_EVENTS is None


def test_receipt_events_preserve_skip_and_incomplete_results(tmp_path):
    event = dict(seq=1, name="BLIND", status="SKIP", detail="fixture", elapsed_s=.1)
    body = "events.write_text(" + repr(json.dumps(event)+"\n") + ")\n"
    root, script = fixture_gate(tmp_path, body)
    code, result, _, _, _ = capture(root, script, ["--full", "--skip-blind"])
    assert code == 2 and result["proc_returncode"] == 0
    assert result["checks"][0]["status"] == "SKIP"
    assert result["full_gate_passed"] is False
    assert len(result["missing_checks"]) == len(receipts.EXPECTED_CHECKS) - 1


def test_receipt_rejects_malformed_event_stream_without_green(tmp_path):
    root, script = fixture_gate(tmp_path, "events.write_text('{broken')\n")
    code, result, _, _, _ = capture(root, script)
    assert code != 0 and result["proc_returncode"] == 0
    assert result["status"] == "recording_failed"
    assert result["event_errors"] and not result["full_gate_passed"]


def test_receipt_signal_return_code_is_not_rewritten(tmp_path):
    root, script = fixture_gate(tmp_path, "os.kill(os.getpid(),signal.SIGTERM)\n")
    code, result, _, _, _ = capture(root, script)
    assert result["proc_returncode"] == -signal.SIGTERM
    assert code == 128 + signal.SIGTERM
    assert not result["full_gate_passed"]


def test_receipt_report_directory_cannot_escape_scratch(tmp_path):
    root, script = fixture_gate(tmp_path, "raise AssertionError('must not launch')\n")
    outside = tmp_path / "outside"
    code = receipts.capture_gate(script, [], root, report_base=outside, stdout=io.StringIO(), stderr=io.StringIO())
    assert code == 2 and not outside.exists()
    (root / "scratch").mkdir()
    (root / "scratch/alias").symlink_to(tmp_path, target_is_directory=True)
    code = receipts.capture_gate(script, [], root, report_base=root/"scratch/alias/out", stdout=io.StringIO(), stderr=io.StringIO())
    assert code == 2 and not (tmp_path/"out").exists()


def patch_checks(monkeypatch, fail=None, crash=None):
    names = {"check_syntax":"SYNTAX","check_f821":"F821","check_docs_audit":"DOCS_AUDIT","check_param_audit":"PARAM_AUDIT","check_rust_contract":"RUST_CONTRACT","check_data":"DATA","check_parity_contract":"PARITY_CONTRACT","check_blind":"BLIND","check_tests":"TESTS","check_integration":"INTEGRATION","check_rust_parity":"RUST_PARITY","check_ops_parity":"OPS_PARITY","check_rust_tests":"RUST_TESTS"}
    for function, name in names.items():
        def check(*args, _name=name, **kwargs):
            if crash == _name:
                raise RuntimeError("fixture crash")
            gate.record(_name, _name != fail, "fixture", elapsed=.01)
        monkeypatch.setattr(gate, function, check)
    monkeypatch.setattr(gate, "ShmGateCache", lambda **kw: contextlib.nullcontext())


def test_real_orchestrator_retains_every_check(monkeypatch):
    patch_checks(monkeypatch)
    assert gate.run_checks(["--full"]) == 0
    assert {row[0] for row in gate.RESULTS} == set(receipts.EXPECTED_CHECKS)
    assert len(gate.RESULTS) == len(receipts.EXPECTED_CHECKS)


def test_real_orchestrator_phase_one_failure_still_stops_heavy_checks(monkeypatch):
    patch_checks(monkeypatch, fail="DATA")
    assert gate.run_checks(["--full"]) == 1
    assert len(gate.RESULTS) == 7 and "BLIND" not in {row[0] for row in gate.RESULTS}


def test_real_orchestrator_exception_is_not_swallowed(monkeypatch):
    patch_checks(monkeypatch, crash="OPS_PARITY")
    with pytest.raises(RuntimeError, match="fixture crash"):
        gate.run_checks(["--full"])


def test_cli_delegates_to_parent_capture_and_keeps_gate_flags(monkeypatch, tmp_path):
    called = {}
    def wrapper(script, args, root, **kw):
        called.update(script=script, args=args, root=root, **kw)
        return 7
    monkeypatch.setattr(gate, "capture_gate", wrapper)
    assert gate.main(["--full", "--skip-blind", "--report-dir", str(tmp_path)]) == 7
    assert called["args"] == ["--full", "--skip-blind"]
    assert Path(called["report_base"]) == tmp_path


def test_parallel_record_events_are_complete(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    path=tmp_path/"events.jsonl"
    monkeypatch.setattr(gate,"_RECEIPT_EVENTS",path)
    gate.RESULTS.clear()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda name:gate.record(name,True,"fixture",elapsed=.01),receipts.EXPECTED_CHECKS))
    checks, errors = receipts.read_events(path)
    assert not errors and len(checks) == len(receipts.EXPECTED_CHECKS)
    assert {row["name"] for row in checks} == set(receipts.EXPECTED_CHECKS)


@pytest.mark.parametrize("graceful", [False, True])
def test_parent_sigterm_keeps_interrupted_receipt(tmp_path, graceful):
    handler = "signal.signal(signal.SIGTERM,lambda *args:sys.exit(0))\n" if graceful else ""
    root, script=fixture_gate(tmp_path,handler+"print('READY',flush=True)\ntime.sleep(30)\n")
    runner = root/"capture.py"
    runner.write_text("import sys\nsys.path.insert(0,"+repr(str(Path(gate.__file__).parent))+ ")\nfrom gate_receipt import capture_gate\nfrom pathlib import Path\nraise SystemExit(capture_gate(Path("+repr(str(script))+"),[],Path("+repr(str(root))+")))\n")
    process=subprocess.Popen([sys.executable,"-B",str(runner)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            logs=list((root/"scratch/code-check").glob("*/output.log"))
            if logs and b"READY" in logs[0].read_bytes():break
            time.sleep(.02)
        else:pytest.fail("child did not start")
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=8)==143
        receipt=json.loads(next((root/"scratch/code-check").glob("*/receipt.json")).read_text())
        assert receipt["status"]=="interrupted"
        assert receipt["proc_returncode"] == (0 if graceful else -signal.SIGTERM)
        assert receipt["full_gate_passed"] is False
    finally:
        if process.poll() is None:
            process.kill();process.wait()


def test_missing_event_file_is_a_recording_failure(tmp_path):
    root, script = fixture_gate(tmp_path, "events.unlink()\n")
    code, result, _, _, _ = capture(root, script)
    assert code == 2 and result["proc_returncode"] == 0
    assert result["status"] == "recording_failed"
    assert result["events_sha256"] is None


def test_duplicate_event_fields_and_nonfinite_timing_are_rejected(tmp_path):
    path=tmp_path/"events.jsonl"
    for raw in ['{"seq":1,"seq":2,"name":"DATA","status":"PASS","detail":"x","elapsed_s":0}', '{"seq":1,"name":"DATA","status":"PASS","detail":"x","elapsed_s":NaN}']:
        path.write_text(raw+"\n")
        checks, errors = receipts.read_events(path)
        assert errors and not checks


def test_complete_passes_and_fast_skips_are_distinct(tmp_path):
    rows=[dict(seq=i+1,name=name,status="PASS",detail="synthetic fixture",elapsed_s=.01) for i,name in enumerate(receipts.EXPECTED_CHECKS)]
    body="events.write_text("+repr("".join(json.dumps(row)+"\n" for row in rows))+")\n"
    root,script=fixture_gate(tmp_path,body)
    code,result,_,_,_=capture(root,script,["--full"])
    assert code==0 and result["proc_returncode"]==0 and result["full_gate_passed"]
    for row in rows:
        if row["name"] in ("BLIND","INTEGRATION","RUST_PARITY","OPS_PARITY"):
            row["status"]="SKIP"
    script.write_text("from pathlib import Path\nimport sys\nevents=Path(sys.argv[sys.argv.index('--_gate-events')+1])\nevents.write_text("+repr("".join(json.dumps(row)+"\n" for row in rows))+")\n")
    code,result,_,_,_=capture(root,script)
    assert code==0 and not result["full_gate_passed"]
    assert len(result["skipped_checks"])==4


def test_receipt_save_failure_returns_nonzero_and_keeps_raw_log(monkeypatch,tmp_path):
    root,script=fixture_gate(tmp_path,"print('preserve me',flush=True)\n")
    original=receipts.write_json
    def write(path,data):
        if path.name=="receipt.json":
            raise OSError("fixture disk error")
        return original(path,data)
    monkeypatch.setattr(receipts,"write_json",write)
    out,err=io.StringIO(),io.StringIO()
    assert receipts.capture_gate(script,[],root,stdout=out,stderr=err)==2
    directory=next((root/"scratch/code-check").iterdir())
    assert b"preserve me" in (directory/"output.log").read_bytes()
    assert (directory/"started.json").exists() and not (directory/"receipt.json").exists()
    assert "保存失败" in err.getvalue()


def test_partial_raw_log_write_cannot_report_success(monkeypatch,tmp_path):
    root,script=fixture_gate(tmp_path,"print('would be truncated',flush=True)\n")
    original=Path.open
    class ShortWriter:
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def write(self,data):return 0
    def opening(path,*args,**kwargs):
        if path.name=="output.log" and args and args[0]=="ab":return ShortWriter()
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"open",opening)
    code,result,_,_,_=capture(root,script)
    assert code==2 and result["status"]=="recording_failed"
    assert "incomplete gate log write" in result["capture_error"]
