"""Real import/read/write entrypoints in private source/env/network namespaces."""
import hashlib
import json
import os
import shutil
from pathlib import Path
import sqlite3
import subprocess
import tempfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYTHON = "/home/man_shan_ji/xnlh-venv/bin/python"
CHILD = r"""
import sys, json, sqlite3, socket
from pathlib import Path
base=Path(sys.argv[1]).resolve(); source=Path(sys.argv[2]); action=sys.argv[3]
sys.path[:0]=[str(source),str(source/'quant')]
import dotenv
dotenv.load_dotenv=lambda *a,**k:False
socket.getaddrinfo=lambda *a,**k:(_ for _ in ()).throw(AssertionError('network forbidden'))
socket.socket.connect=lambda *a,**k:(_ for _ in ()).throw(AssertionError('network forbidden'))
original=sqlite3.connect
def guarded(value,*args,**kwargs):
 from urllib.parse import unquote,urlparse
 raw=str(value)
 if raw!=':memory:':
  p=Path(unquote(urlparse(raw).path) if raw.startswith('file:') else raw).resolve()
  assert p.is_relative_to(base),str(p)
 return original(value,*args,**kwargs)
sqlite3.connect=guarded
if action=='paths':
 from quant.config.paths import get_db_path
 result={'path':get_db_path()}
elif action=='trading_path':
 from quant.trading.db import get_db_path
 result={'path':get_db_path()}
elif action=='writer':
 from quant.trading.db import get_connection
 with get_connection() as c:
  c.execute('CREATE TABLE sentinel(x INT)')
  c.execute('INSERT INTO sentinel VALUES(42)')
 result={'written':True}
elif action in ('alpha','stock','stock_unconfigured'):
 from quant.universe import data_refresh as m
 m.get_tradifi_listed=lambda:[]
 m._fetch_listed_symbols=lambda:[]
 def no_fetch(*a,**k):raise AssertionError('unexpected market fetch')
 result={'refreshed':m.refresh_alpha_os(verbose=False,fetch_page=no_fetch) if action=='alpha'
         else m.refresh_stock_perp(verbose=False)}
elif action=='state':
 from trading import state
 state.set_value('trading_log.db','private_key',42)
 assert state.get_value('trading_log.db','private_key')=='42'
 state.del_value('trading_log.db','private_key')
 assert state.get_value('trading_log.db','private_key') is None
 result={'written':True}
else:
 from quant.trading import pool_bridge as m
 m._universe_db_path=lambda:str(base/'universe #? ü space.db')
 result={'precision':m._cfg_from_universe_table('TEST')}
print(json.dumps(result))
"""


@pytest.fixture(scope="module")
def source():
    scratch = ROOT / "scratch"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="path-tail-python-") as temp:
        root = Path(temp)
        stage = root / "src"
        names = subprocess.check_output(
            ["git", "-C", str(ROOT), "ls-files", "quant", "contracts"], text=True
        ).splitlines()
        for name in names:
            # Import dependencies include shared pure JSON, never host data or dotenv.
            if ((name.endswith(".py") and not name.startswith("quant/tests/"))
                    or (name.startswith("contracts/") and name.endswith(".json"))):
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / name).read_bytes())
        yield root, stage


@pytest.fixture
def case(source):
    root, stage = source
    with tempfile.TemporaryDirectory(dir=root, prefix="case-") as temp:
        yield Path(temp), stage


def snapshot(base):
    return {
        str(p.relative_to(base)): (
            "dir" if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
        )
        for p in base.rglob("*")
    }


def invoke(case, action):
    base, stage = case
    if action == 'stock_unconfigured':
        destination = base / 'source'
        shutil.copytree(stage, destination)
        stage = destination
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(base),
        "XNLH_DATA_DIR": str(base / "selected"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "TELEGRAM_BOT_TOKEN": "",
    }
    if action == "stock_unconfigured":
        env.pop("XNLH_DATA_DIR")
    p = subprocess.run(
        [
            "unshare", "-Urnm", "--", "setpriv",
            "--bounding-set=-dac_override,-dac_read_search", "--",
            PYTHON, "-c", CHILD, str(base), str(stage), action,
        ],
        cwd=base, env=env, text=True, capture_output=True, timeout=40,
    )
    assert p.returncode == 0, p.stdout + p.stderr
    return json.loads(p.stdout)


@pytest.mark.parametrize("action", ["paths", "trading_path"])
@pytest.mark.parametrize("existing", [False, True])
def test_resolving_paths_never_creates_directories(case, action, existing):
    base, _ = case
    if existing:
        (base / "selected").mkdir()
    before = snapshot(base)
    result = invoke(case, action)
    assert Path(result["path"]).parent == base / "selected"
    assert snapshot(base) == before


@pytest.mark.parametrize("action,filename", [
    ("writer", "trading_log.db"), ("alpha", "alpha_os.db"), ("stock", "hyperliquid_1h.db"),
])
def test_actual_writers_keep_first_use_directory_creation(case, action, filename):
    base, _ = case
    assert not (base / "selected").exists()
    result = invoke(case, action)
    target = base / "selected" / filename
    assert target.is_file()
    with sqlite3.connect(target.as_uri() + "?mode=ro", uri=True) as conn:
        if action == "writer":
            assert conn.execute("SELECT x FROM sentinel").fetchall() == [(42,)]
        else:
            assert result["refreshed"] == [0, []]
            assert conn.execute("SELECT count(*) FROM ohlcv_1h").fetchone() == (0,)


@pytest.mark.parametrize("kind", ["missing", "empty", "corrupt", "no_table", "valid"])
def test_precision_reads_do_not_create_or_change_database(case, kind):
    base, _ = case
    target = base / "universe #? ü space.db"
    if kind == "empty":
        target.touch()
    elif kind == "corrupt":
        target.write_bytes(b"corrupt database")
    elif kind in ("no_table", "valid"):
        with sqlite3.connect(target) as conn:
            conn.execute("CREATE TABLE sentinel(x INT)")
            if kind == "valid":
                conn.execute(
                    "CREATE TABLE symbols(symbol TEXT,base_asset TEXT,stock_code TEXT,"
                    "step_size REAL,min_qty REAL,min_cost REAL,price_precision INT)"
                )
                conn.execute(
                    "INSERT INTO symbols VALUES('TEST','TEST','TEST',0.01,0.02,10,2)"
                )
    before = snapshot(base)
    result = invoke(case, "bridge")
    assert snapshot(base) == before
    if kind == "valid":
        assert result["precision"] == {
            "step_size": 0.01, "min_qty": 0.02, "min_cost": 10.0, "price_precision": 2,
        }
    else:
        assert result["precision"] is None


def test_state_first_use_keeps_existing_key_value_roundtrip(case):
    base, _ = case
    invoke(case, "state")
    with sqlite3.connect((base / "selected/trading_log.db").as_uri() + "?mode=ro", uri=True) as conn:
        assert conn.execute("SELECT count(*) FROM shadow_state").fetchone() == (0,)


def test_default_stock_writer_without_environment_keeps_first_use_creation(case):
    base, _ = case
    result = invoke(case, "stock_unconfigured")
    assert result["refreshed"] == [0, []]
    target = base / "source/data/hyperliquid_1h.db"
    with sqlite3.connect(target.as_uri() + "?mode=ro", uri=True) as conn:
        assert conn.execute("SELECT count(*) FROM ohlcv_1h").fetchone() == (0,)
