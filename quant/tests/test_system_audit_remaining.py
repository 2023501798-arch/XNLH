"""Real audited functions with isolated DBs and IO substitutes; no production/network calls."""
import ast
import gzip
import hashlib
import importlib.util
import json
import os
import shlex
import sqlite3
import sys
import time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from flask import Flask, jsonify

ROOT = Path(__file__).resolve().parents[2]


def functions_from_source(relative, names, namespace):
    path = ROOT / relative
    tree = ast.parse(path.read_text())
    selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in selected} == set(names), "audited entry function disappeared"
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


@pytest.fixture
def dashboard(tmp_path):
    app = Flask("audit_risk")
    scope = {"Path": Path, "sqlite3": sqlite3, "datetime": datetime, "timezone": timezone,
             "np": np, "app": app, "jsonify": jsonify, "DB_TRADING": str(tmp_path / "ledger.db")}
    functions_from_source("quant/dashboard/app.py",
                          ["_open_readonly_db", "query_db", "_get_breaker_state", "api_risk_status", "engine_positions", "api_positions"], scope)
    return app.test_client(), scope


@pytest.mark.parametrize("kind", ["missing", "corrupt", "schema", "stale", "invalid", "zero", "normal"])
def test_python_risk_unknown_is_not_normal_and_reads_never_create_db(dashboard, kind):
    client, scope = dashboard
    path = Path(scope["DB_TRADING"])
    if kind == "corrupt":
        path.write_bytes(b"corrupt")
    elif kind != "missing":
        with sqlite3.connect(path) as conn:
            conn.executescript("CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value TEXT);"
                               "CREATE TABLE equity(ts TEXT,equity REAL);"
                               "CREATE TABLE event_log(timestamp TEXT,event_type TEXT,data TEXT);")
            now = datetime.now(timezone.utc)
            ts = now - timedelta(minutes=5) if kind == "stale" else now
            conn.execute("INSERT INTO equity VALUES (?,?)", (ts.strftime("%Y-%m-%d %H:%M:%S"), 0 if kind == "zero" else 949))
            values = {"kill_switch_stopped": "1", "consecutive_losses": "0", "peak_equity": "1000",
                      "day_start_equity": "1000", "daily_anchor_day": now.strftime("%Y-%m-%d")}
            if kind == "invalid":
                values["consecutive_losses"] = "oops"
            conn.executemany("INSERT INTO shadow_state VALUES (?,?)", values.items())
            if kind == "schema":
                conn.execute("DROP TABLE shadow_state")
    before = path.read_bytes() if path.exists() else None
    response = client.get("/api/risk_status")
    data = response.get_json()
    if kind in ("normal", "zero"):
        assert response.status_code == 200 and data["valid"] is True
        assert data["current_equity"] == (0 if kind == "zero" else 949)
        assert data["daily_loss_pct"] == (100 if kind == "zero" else 5.1)
    else:
        assert response.status_code == 503 and data["valid"] is False
        assert data["is_stopped"] is None and data["current_equity"] is None
    assert (path.read_bytes() if path.exists() else None) == before
    assert not Path(str(path) + "-wal").exists()
    assert not Path(str(path) + "-shm").exists()
    if kind == "normal":
        assert "error" in scope["query_db"](path, "UPDATE shadow_state SET value='0'")[0]


def rotation_scope(tmp_path, monkeypatch):
    config = types.ModuleType("audit_universe.config")
    config._DB_PATH = str(tmp_path / "universe.db")
    config.ASSET_SCORE_V2 = {"rotation_days": 14, "production_pool_size": 2}
    scores = types.ModuleType("audit_universe.asset_score_v2")
    scores.compute_asset_scores = lambda *a, **kw: [{"symbol": "A"}, {"symbol": "B"}]
    package = types.ModuleType("audit_universe")
    package.__path__ = []
    for name, module in [(package.__name__, package), (config.__name__, config), (scores.__name__, scores)]:
        monkeypatch.setitem(sys.modules, name, module)
    transitions = []
    scope = {"__package__": "audit_universe", "datetime": datetime, "timezone": timezone,
             "sqlite3": sqlite3, "sys": sys, "os": os,
             "evaluate_transitions": lambda **kw: transitions.append(kw) or [],
             "get_all_symbols": lambda: [{"symbol": "A", "state": "PRODUCTION"}, {"symbol": "B", "state": "PRODUCTION"}]}
    functions_from_source("quant/universe/run_daily.py",
                          ["step4_rotate", "_finish_rotation_bridge", "_commit_rotation",
                           "_resume_pending_rotation", "_report_rotation", "main"], scope)
    for name in ["init_db", "step1_scan", "step2_evaluate", "step3_score", "step35_v2_pipeline",
                 "step46_breadth_gate", "step5_report"]:
        scope[name] = lambda: None
    monkeypatch.setattr(sys, "argv", ["run_daily", "--eval-only", "--skip-refresh"])
    monkeypatch.setenv("XNLH_RUN_DAILY_LOCK", str(tmp_path / "daily.lock"))
    return scope, config._DB_PATH, transitions


def test_rotation_failed_bridge_retries_frozen_decision_then_stamps(tmp_path, monkeypatch):
    scope, path, transitions = rotation_scope(tmp_path, monkeypatch)
    def refuse():
        raise RuntimeError("bridge refused")
    scope["step45_bridge"] = refuse
    with pytest.raises(RuntimeError, match="bridge refused"):
        scope["main"]()
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT v FROM kv WHERE k='last_rotation_date'").fetchone() is None
        pending = json.loads(conn.execute("SELECT v FROM kv WHERE k='rotation_bridge_pending'").fetchone()[0])
    assert pending["pool"] == ["A", "B"]
    assert len(transitions) == 1
    scope["step45_bridge"] = lambda: None
    scope["main"]()
    assert transitions[1:] == [{"allow_rotation": False}], "bridge retry must not rotate again"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT v FROM kv WHERE k='last_rotation_date'").fetchone()[0] == pending["date"]
        assert conn.execute("SELECT v FROM kv WHERE k='rotation_bridge_pending'").fetchone() is None
    assert scope["step4_rotate"]() is False


def test_rotation_crash_after_bridge_before_stamp_is_retryable(tmp_path, monkeypatch):
    scope, path, transitions = rotation_scope(tmp_path, monkeypatch)
    assert scope["step4_rotate"]()
    assert scope["step4_rotate"]()
    assert len(transitions) == 1
    scope["_finish_rotation_bridge"]()
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM kv WHERE k='rotation_bridge_pending'").fetchone()[0] == 0


def test_rotation_pending_pool_changed_is_not_silently_bridged(tmp_path, monkeypatch):
    scope, _, _ = rotation_scope(tmp_path, monkeypatch)
    assert scope["step4_rotate"]()
    scope["get_all_symbols"] = lambda: [{"symbol": "C", "state": "PRODUCTION"}]
    with pytest.raises(RuntimeError, match="Pending rotation pool changed"):
        scope["step4_rotate"]()


def deploy_module():
    spec = importlib.util.spec_from_file_location("audit_deploy", ROOT / "quant/scripts/deploy_rust_binary.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("failure", ["upload", "packed_sha", "binary_sha", "sha_query", "decompress", "ops_sha", "service_upload", "service_sha", "none"])
def test_deployment_verifies_staging_before_any_activation(tmp_path, monkeypatch, failure):
    module = deploy_module()
    main = tmp_path / "main"
    ops = tmp_path / "ops"
    main.write_bytes(b"main artifact")
    ops.write_bytes(b"ops artifact")
    monkeypatch.setattr(module, "LOCAL_BIN", str(main))
    monkeypatch.setattr(module, "LOCAL_OPS_BIN", str(ops))
    monkeypatch.setattr(module, "check_dirty_inputs", lambda **kw: None)
    monkeypatch.setattr(module, "check_local_binary", lambda: module.compute_sha256(main))
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "check_remote_safety", lambda **kw: None)
    monkeypatch.setattr(module, "backup_remote_binaries", lambda **kw: None)
    monkeypatch.setattr(module.time, "sleep", lambda *a: None)
    remote = {}
    calls = []

    def upload(local, destination):
        calls.append("upload " + destination)
        if failure == "upload" or (failure == "service_upload" and destination.endswith(".service")):
            return False, "", "upload failed"
        remote[destination] = Path(local).read_bytes()
        return True, "", ""

    def ssh(command):
        calls.append(command)
        if command.startswith("sha256sum "):
            path = shlex.split(command)[1]
            if failure == "sha_query":
                return False, "", "sha query failed"
            digest = hashlib.sha256(remote[path]).hexdigest()
            if ((failure == "packed_sha" and path.endswith(".gz"))
                    or (failure == "binary_sha" and path.endswith(".tmp"))
                    or (failure == "ops_sha" and path.endswith("xnlh-ops.tmp"))
                    or (failure == "service_sha" and path.endswith(".service"))):
                digest = "0" * 64
            return True, digest + "  " + path, ""
        if command.startswith("gzip -dc "):
            if failure == "decompress":
                return False, "", "gzip failed"
            words = shlex.split(command)
            remote[words[-1]] = gzip.decompress(remote[words[2]])
        if command == "systemctl is-active xnlh-real":
            return True, "active", ""
        return True, "", ""

    monkeypatch.setattr(module, "run_scp_upload", upload)
    monkeypatch.setattr(module, "run_ssh", ssh)
    if failure == "none":
        module.execute_cutover(False)
        first_activate = next(i for i, c in enumerate(calls) if "mv -f" in c)
        last_verify = max(i for i, c in enumerate(calls) if c.startswith("sha256sum "))
        assert last_verify < first_activate
        assert any("restart xnlh-real" in c for c in calls)
    else:
        with pytest.raises(RuntimeError):
            module.execute_cutover(False)
        assert not any("mv -f" in c or "daemon-reload" in c or "restart" in c for c in calls)


def test_report_generated_at_is_utc_across_host_timezones(monkeypatch):
    from backtest.engine import SLTPEngine
    original = os.environ.get("TZ")
    try:
        for zone in ["UTC", "Asia/Shanghai"]:
            monkeypatch.setenv("TZ", zone)
            time.tzset()
            now = datetime.now(timezone.utc)
            result = SLTPEngine.generate_report({}, [], pd.Series(dtype=float))
            generated = datetime.strptime(result["generated_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            assert abs((generated - now).total_seconds()) < 2
    finally:
        if original is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = original
        time.tzset()


def test_actual_dashboard_route_in_isolated_interpreter(tmp_path):
    import subprocess
    env = {k:v for k,v in os.environ.items() if not any(x in k.upper() for x in ("PRIVATE_KEY","SECRET","TOKEN","API_KEY"))}
    env.update(XNLH_DATA_DIR=str(tmp_path), DASHBOARD_USER="audit", DASHBOARD_PASS="test",
               PYTHONPATH=str(ROOT)+":"+str(ROOT/"quant"))
    code = """import runpy
ns = runpy.run_path('quant/dashboard/app.py')
client = ns['app'].test_client()
response = client.get('/api/risk_status', headers={'Authorization': 'Basic YXVkaXQ6dGVzdA=='})
assert response.status_code == 503, response.get_data(as_text=True)
assert response.get_json()['valid'] is False
"""
    result = subprocess.run([sys.executable,"-c",code],cwd=ROOT,env=env,capture_output=True,text=True,timeout=30)
    assert result.returncode == 0, result.stderr[-2000:]
    assert not (tmp_path/"trading_log.db").exists()


@pytest.mark.parametrize("relative", ["quant/dashboard/static/js/panel.js",
                                     "quant-go/pkg/serve/assets/static/js/panel.js"])
def test_panel_risk_render_clears_old_normal_state_when_data_unavailable(relative):
    import shutil
    import subprocess
    node = os.environ.get("XNLH_NODE_BIN") or shutil.which("node")
    if not node:
        pytest.skip("Node unavailable: frontend behaviour not verified in this environment")
    source = (ROOT / relative).read_text()
    syntax = subprocess.run([node, "--check"], input=source, text=True, capture_output=True, timeout=20)
    assert syntax.returncode == 0, syntax.stderr
    fetch = source[source.index("async function fetchRisk()"):source.index("// v6.1", source.index("async function fetchRisk()"))]
    start = source.index("function renderRisk()")
    end = source.index("let prevLatestSigKey", start)
    render = source[start:end]
    script = """const vm = require('vm');
const el = {innerHTML: ''};
const context = {DATA: {risk: {valid:true,is_stopped:false}}, document:{getElementById:()=>el},
                 esc: String, fmt: (n)=>String(n), api:async()=>null};
vm.createContext(context);
vm.runInContext(SOURCE,context);
(async()=>{
 vm.runInContext('renderRisk()',context);
 if(!el.innerHTML.includes('熔断未触发')) throw Error('normal evidence not rendered');
 await vm.runInContext('fetchRisk()',context);
 vm.runInContext('renderRisk()',context);
 if(el.innerHTML.includes('ACTIVE')||el.innerHTML.includes('熔断未触发')||!el.innerHTML.includes('未确认'))
   throw Error('old normal state retained after read failure');
 context.DATA.risk={valid:true,is_stopped:true,stop_reason:'loss',daily_loss_pct:5.1};
 vm.runInContext('renderRisk()',context);
 if(!el.innerHTML.includes('5.1%')) throw Error('positive loss consumption hidden');
})().catch(e=>{console.error(e);process.exitCode=1});
""".replace("SOURCE", json.dumps(fetch+render))
    result = subprocess.run([node], input=script, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_local_smoke_sanitises_environment_and_uses_private_working_directory(tmp_path, monkeypatch):
    import subprocess
    module = deploy_module()
    artifact = tmp_path / "binary"
    artifact.write_bytes(b"fake artifact")
    monkeypatch.setattr(module, "LOCAL_BIN", str(artifact))
    monkeypatch.setenv("HL_AGENT_PRIVATE_KEY", "fake-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "fake-secret")
    monkeypatch.setenv("XNLH_DATA_DIR", str(tmp_path / "live"))
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        if "--dry-run" in args:
            env = kwargs["env"]
            assert "HL_AGENT_PRIVATE_KEY" not in env and "BINANCE_API_SECRET" not in env
            assert kwargs["cwd"] == env["XNLH_DATA_DIR"]
            assert env["XNLH_ALPHA_DB"].startswith(env["XNLH_DATA_DIR"] + "/")
            assert Path(kwargs["cwd"]).is_dir()
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.check_local_binary() == hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert len(calls) == 2
    assert not Path(calls[1][1]["cwd"]).exists(), "smoke directory must be removed"


@pytest.mark.parametrize("kind",["missing","stale","flat","held"])
def test_python_positions_unknown_is_not_a_trusted_empty_account(dashboard,kind):
    client,scope=dashboard
    path=Path(scope["DB_TRADING"])
    if kind!="missing":
        now=datetime.now(timezone.utc)
        stamp=(now-timedelta(minutes=6) if kind=="stale" else now).strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(path) as conn:
            conn.executescript("CREATE TABLE position_snapshots(ts TEXT,symbol TEXT,size REAL,entry_price REAL,mark_price REAL);"
                               "CREATE TABLE shadow_state(key TEXT,value TEXT);")
            conn.execute("INSERT INTO position_snapshots VALUES (?,?,?,?,?)",(stamp,"__FLAT__" if kind=="flat" else "NBIS",0 if kind=="flat" else 1,100,100))
    response=client.get("/api/positions")
    if kind in ("missing","stale"):
        assert response.status_code==503 and response.get_json()["valid"] is False
    elif kind=="flat":
        assert response.status_code==200 and response.get_json()==[]
    else:
        assert response.status_code==200 and response.get_json()[0]["symbol"]=="NBIS"
    if kind=="missing":
        assert not path.exists()


def test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths(tmp_path):
    import re
    import subprocess
    binary=ROOT/"quant-rs/target/release/xnlh-real"
    if not binary.is_file():
        pytest.skip("fresh release binary unavailable; smoke not verified")
    live=tmp_path/"live"
    live.mkdir()
    for name in ("trading_log.db","alpha_os.db","real_engine.lock"):
        (live/name).write_bytes(b"must not touch")
    before={p.name:p.read_bytes() for p in live.iterdir()}
    env={k:v for k,v in os.environ.items() if not any(x in k.upper() for x in ("PRIVATE_KEY","SECRET","TOKEN","API_KEY"))}
    env.update(XNLH_DATA_DIR=str(live),XNLH_ALPHA_DB=str(live/"alpha_os.db"),
               HL_AGENT_PRIVATE_KEY="0x"+"1"*64,HL_MASTER_ADDRESS="0x"+"2"*40,
               HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1")
    result=subprocess.run([str(binary),"--once","--dry-run"],cwd=ROOT,env=env,capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stderr[-1500:]
    assert {p.name:p.read_bytes() for p in live.iterdir()}==before
    match=re.search(r"Connecting to database: ([^\n]+)",result.stdout)
    assert match and "/tmp/xnlh-dry-run-" in match.group(1)
    assert not Path(match.group(1)).parent.exists(),"binary must clean its private data directory"
