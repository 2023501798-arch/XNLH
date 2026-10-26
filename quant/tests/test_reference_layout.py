"""Frozen Python reference layout and real production import boundaries."""
import ast
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "quant/reference/trading"
FROZEN = ("alpha_engine", "engine", "risk", "health")
FORMER_ARCHIVE = (
    "bar_watch", "daily_report", "drawdown_monitor", "event_log",
    "exchange", "exit_rules", "monitor", "order_manager", "portfolio",
    "portfolio_manager", "shadow_exchange", "snapshot",
)
MODULES = FROZEN + FORMER_ARCHIVE

CHILD = r"""
import importlib, json, os, socket, sqlite3, sys
from pathlib import Path
from urllib.parse import unquote, urlparse
base = Path(sys.argv[1]).resolve()
sandbox = Path(os.environ["XNLH_DATA_DIR"]).resolve()
mode = sys.argv[2]
sys.path[:0] = [str(base), str(base / "quant")]
import dotenv
dotenv.load_dotenv = lambda *a, **k: False
dotenv.find_dotenv = lambda *a, **k: ""
def blocked(*args, **kwargs):
    raise AssertionError("Network forbidden in reference layout verification")
socket.socket.connect = blocked
socket.socket.connect_ex = blocked
socket.getaddrinfo = blocked
import requests
requests.sessions.Session.request = blocked
original_connect = sqlite3.connect
def connect(path, *args, **kwargs):
    text = str(path)
    if text != ":memory:":
        path = unquote(urlparse(text).path) if text.startswith("file:") else text
        assert Path(path).resolve().is_relative_to(sandbox), str(path)
    return original_connect(path, *args, **kwargs)
sqlite3.connect = connect
if mode == "reference":
    names = json.loads(sys.argv[3])
    import trading
    reference = base / "quant/reference/trading"
    assert reference in [Path(p).resolve() for p in trading.__path__]
    assert not any("archive" in Path(p).parts for p in trading.__path__)
    loaded = {}
    for name in names:
        module = importlib.import_module("trading." + name)
        assert Path(module.__file__).resolve() == reference / (name + ".py")
        assert module is importlib.import_module("trading." + name)
        loaded[name] = module
    models = importlib.import_module("trading.models")
    assert loaded["engine"].Direction is models.Direction
    assert loaded["engine"].event_log is loaded["event_log"].event_log
    assert loaded["engine"].snapshot is loaded["snapshot"].snapshot
    original = loaded["engine"].get_connection
    marker = object()
    loaded["engine"].get_connection = marker
    assert importlib.import_module("trading.engine").get_connection is marker
    loaded["engine"].get_connection = original
    assert not any(n.startswith("quant.reference.") for n in sys.modules)
    print(json.dumps({"loaded": sorted(loaded), "shared_identity": True}))
else:
    import dashboard.app as dashboard
    import universe.run_daily
    import quant.scripts.market_collector
    import trading
    assert [Path(p).resolve() for p in trading.__path__] == [base / "quant/trading"]
    assert dashboard.create_production_app().test_client().get("/api/fast_poll").status_code == 401
    names = ("trading", "config", "data", "hl", "universe", "backtest", "dashboard", "quant")
    for name, module in list(sys.modules.items()):
        if any(name == n or name.startswith(n + ".") for n in names):
            file = getattr(module, "__file__", None)
            if file:
                assert Path(file).resolve().is_relative_to(base), (name, file)
    assert not any(n.startswith("quant.reference.") for n in sys.modules)
    assert not any(n == "trading." + m for n in sys.modules for m in json.loads(sys.argv[3]))
    print(json.dumps({"runtime_imports": True, "unauth_http": 401, "reference_required": False}))
"""


def _run_child(base, tmp_path, mode):
    data = tmp_path / "private-data"
    data.mkdir()
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "XNLH_DATA_DIR": str(data),
        "DASHBOARD_USER": "layout-probe",
        "DASHBOARD_PASS": "layout-probe",
        "TZ": "UTC",
    }
    result = subprocess.run(
        [sys.executable, "-B", "-c", CHILD, str(base), mode, json.dumps(MODULES)],
        cwd=base, env=env, text=True, capture_output=True, timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.splitlines()[-1])


def test_frozen_reference_tree_is_complete():
    assert {p.stem for p in REFERENCE.glob("*.py")} == set(MODULES)
    assert not any((ROOT / "quant/trading" / (m + ".py")).exists() for m in FROZEN)
    assert not list((ROOT / "archive/legacy/trading").glob("*.py"))


def test_old_imports_keep_module_and_singleton_identity(tmp_path):
    result = _run_child(ROOT, tmp_path, "reference")
    assert result["loaded"] == sorted(MODULES)
    assert result["shared_identity"] is True


def _manifest():
    return runpy.run_path(str(ROOT / "quant/scripts/deploy.py"))["FILES"]


def test_release_manifest_excludes_all_reference_modules():
    manifest = _manifest()
    paths = {row[0] for row in manifest}
    assert all(not p.startswith(("quant/reference/", "archive/")) for p in paths)
    assert not paths.intersection("quant/trading/" + m + ".py" for m in FROZEN)
    assert {
        "quant/trading/__init__.py", "quant/trading/db.py",
        "quant/trading/state.py", "quant/trading/models.py",
        "quant/trading/pool_bridge.py", "quant/trading/signal_builder.py",
        "quant/dashboard/app.py", "quant/universe/run_daily.py",
        "quant/scripts/market_collector.py",
    } <= paths
    assert all((ROOT / path).is_file() for path in paths)


def test_actual_runtime_entries_import_from_release_payload_only(tmp_path):
    release = tmp_path / "release"
    release.mkdir()
    for name, _ in _manifest():
        source = ROOT / name
        target = release / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    assert not (release / "archive").exists()
    assert not (release / "quant/reference").exists()
    result = _run_child(release, tmp_path, "runtime")
    assert result["runtime_imports"] is True
    assert result["reference_required"] is False

def test_static_runtime_import_closure_stays_inside_release_manifest():
    """Follow local imports, including deferred function imports and parents."""
    manifest = {p for p, _ in _manifest()}
    modules = {}
    for file in (ROOT / "quant").rglob("*.py"):
        relative = file.relative_to(ROOT).as_posix()
        name = relative[:-3].replace("/", ".")
        if name.endswith(".__init__"):
            name = name[:-9]
        modules[name] = relative
        if name.startswith("quant."):
            modules[name[6:]] = relative
    for name in MODULES:
        modules["trading." + name] = "quant/reference/trading/" + name + ".py"
        modules["quant.trading." + name] = modules["trading." + name]
    pending = [
        "quant/dashboard/app.py", "quant/universe/run_daily.py",
        "quant/scripts/market_collector.py",
        # run_daily.step46 loads this exact file via spec_from_file_location.
        "quant/scripts/check_breadth.py",
    ]
    visited = set()
    while pending:
        relative = pending.pop()
        if relative in visited:
            continue
        assert relative in manifest, "Runtime import missing from release: " + relative
        assert not relative.startswith("quant/reference/"), relative
        visited.add(relative)
        package = relative[:-3].replace("/", ".")
        package = package[:-9] if package.endswith(".__init__") else package.rsplit(".", 1)[0]
        for node in ast.walk(ast.parse((ROOT / relative).read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [item.name for item in node.names]
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level:
                    parents = package.split(".")
                    module = ".".join(parents[:len(parents) - node.level + 1] + ([module] if module else []))
                names = [module] + [module + "." + item.name for item in node.names]
            for name in names:
                parts = name.split(".")
                for size in range(1, len(parts) + 1):
                    dependency = modules.get(".".join(parts[:size]))
                    if dependency and dependency not in visited:
                        if dependency.endswith("/__init__.py") and dependency not in manifest:
                            # The existing payload uses namespace packages here.
                            # A marker cannot hide executable initialization.
                            marker = ast.parse((ROOT / dependency).read_text())
                            for statement in marker.body:
                                assert (
                                    isinstance(statement, ast.Expr)
                                    and isinstance(statement.value, ast.Constant)
                                    and isinstance(statement.value.value, str)
                                ) or (
                                    isinstance(statement, ast.Assign)
                                    and isinstance(statement.value, ast.Constant)
                                    and all(isinstance(t, ast.Name) and t.id == "__version__" for t in statement.targets)
                                ), "Unpackaged initialization: " + dependency
                            continue
                        pending.append(dependency)
