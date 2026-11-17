"""Every file a production entry imports ships in the release payload, and nothing else is needed."""
import ast
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENTRIES = (
    "quant/dashboard/app.py",
    "quant/scripts/market_collector.py",
    "quant/scripts/onchain_recorder.py",
    "quant/scripts/sync_candles_1m.py",
    "quant/scripts/watch.py",
)

CHILD = r"""
import json, os, socket, sqlite3, sys
from pathlib import Path
from urllib.parse import unquote, urlparse
base = Path(sys.argv[1]).resolve()
sandbox = Path(os.environ["XNLH_DATA_DIR"]).resolve()
sys.path[:0] = [str(base), str(base / "quant")]
import dotenv
dotenv.load_dotenv = lambda *a, **k: False
dotenv.find_dotenv = lambda *a, **k: ""
def blocked(*args, **kwargs):
    raise AssertionError("Network forbidden in release layout verification")
socket.socket.connect = blocked
socket.socket.connect_ex = blocked
socket.getaddrinfo = blocked
original_connect = sqlite3.connect
def connect(path, *args, **kwargs):
    text = str(path)
    if text != ":memory:":
        path = unquote(urlparse(text).path) if text.startswith("file:") else text
        assert Path(path).resolve().is_relative_to(sandbox), str(path)
    return original_connect(path, *args, **kwargs)
sqlite3.connect = connect
import quant.dashboard.app as dashboard
import quant.scripts.market_collector
import quant.scripts.onchain_recorder
import quant.scripts.sync_candles_1m
import quant.scripts.watch
assert dashboard.create_production_app().test_client().get("/api/overview").status_code == 401
for name, module in list(sys.modules.items()):
    if name == "quant" or name.startswith(("quant.", "config", "hl", "core", "dashboard")):
        file = getattr(module, "__file__", None)
        if file:
            assert Path(file).resolve().is_relative_to(base), (name, file)
print(json.dumps({"runtime_imports": True}))
"""


def _manifest():
    return runpy.run_path(str(ROOT / "quant/scripts/release_manifest.py"))["FILES"]


def test_release_manifest_lists_only_existing_files_and_the_entries():
    paths = set(_manifest())
    assert set(ENTRIES) <= paths
    assert all((ROOT / path).is_file() for path in paths)


def test_actual_runtime_entries_import_from_release_payload_only(tmp_path):
    release = tmp_path / "release"
    for name in _manifest():
        target = release / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    data = tmp_path / "private-data"
    data.mkdir()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHON_DOTENV_DISABLED": "1", "XNLH_DATA_DIR": str(data), "DASHBOARD_USER": "layout-probe",
           "DASHBOARD_PASS": "layout-probe", "TZ": "UTC"}
    # Windows Winsock/asyncio fails with WinError 10106 if SYSTEMROOT is stripped from subprocess env.
    for key in ("SYSTEMROOT", "SYSTEMDRIVE"):
        if key in os.environ:
            env[key] = os.environ[key]
    result = subprocess.run([sys.executable, "-B", "-c", CHILD, str(release)], cwd=release, env=env,
                            encoding="utf-8", errors="replace", capture_output=True, timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr


def test_static_runtime_import_closure_stays_inside_release_manifest():
    """Follow local imports, including deferred function imports and parents."""
    manifest = set(_manifest())
    modules = {}
    for file in (ROOT / "quant").rglob("*.py"):
        relative = file.relative_to(ROOT).as_posix()
        name = relative[:-3].replace("/", ".")
        if name.endswith(".__init__"):
            name = name[:-9]
        modules[name] = relative
        if name.startswith("quant."):
            modules[name[6:]] = relative
    pending = list(ENTRIES)
    visited = set()
    while pending:
        relative = pending.pop()
        if relative in visited:
            continue
        assert relative in manifest, "Runtime import missing from release: " + relative
        visited.add(relative)
        package = relative[:-3].replace("/", ".")
        package = package[:-9] if package.endswith(".__init__") else package.rsplit(".", 1)[0]
        for node in ast.walk(ast.parse((ROOT / relative).read_text(encoding="utf-8"))):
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
                            marker = ast.parse((ROOT / dependency).read_text(encoding="utf-8"))
                            assert all((isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
                                       or (isinstance(s, ast.Assign) and isinstance(s.value, ast.Constant)
                                           and all(isinstance(t, ast.Name) and t.id == '__version__' for t in s.targets))
                                       for s in marker.body), "Unpackaged initialization: " + dependency
                            continue
                        pending.append(dependency)
