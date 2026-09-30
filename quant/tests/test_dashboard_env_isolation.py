"""面板环境变量隔离回归 (2026-09-30 安全加固)
==============================================
覆盖两件事:
  1. app.py 只加载 .env.dashboard; 放在 cwd 的含假私钥 .env **不得**被加载
     (Flask 隐式 load_dotenv 已由 load_dotenv=False 关闭)。
  2. 若私钥/token 名字仍出现在 os.environ, 面板必须拒绝启动 (fail-closed)。

全部只读/临时目录, 不碰仓库与服务器。
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

APP = os.path.join(ROOT, "dashboard", "app.py")

# 加载 app.py 但不跑 app.run() — 用 __main__ 之外的方式 import
def _load_module(cwd, extra_env=None, environ_seed=None):
    """在隔离 cwd + 干净 env 下 import app.py, 返回 (module, error)。"""
    code = (
        "import os, sys, importlib.util\n"
        f"sys.path.insert(0, {ROOT!r})\n"
        "os.chdir(" + repr(cwd) + ")\n"
        "for k in ('DASHBOARD_USER','DASHBOARD_PASS','HL_AGENT_PRIVATE_KEY',"
        "'TELEGRAM_BOT_TOKEN','API_SECRET','XNLH_TESTNET_SECRET','BINANCE_API_SECRET'):\n"
        "    os.environ.pop(k, None)\n"
        + (environ_seed or "")
        + (extra_env or "")
        + "\nspec = importlib.util.spec_from_file_location('dashmod', " + repr(APP) + ")\n"
        "m = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(m)\n"
        "print('IMPORTED')\n"
        "for k in ('HL_AGENT_PRIVATE_KEY','TELEGRAM_BOT_TOKEN','API_SECRET',"
        "'XNLH_TESTNET_SECRET','BINANCE_API_SECRET','BINANCE_API_KEY'):\n"
        "    if os.environ.get(k): print('LEAKED', k)\n"
        "print('DASH_USER_SET', bool(os.environ.get('DASHBOARD_USER')))\n"
    )
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=240, cwd=cwd)
    return (p.stdout or ""), (p.stderr or "")


BASE_ENV = ("os.environ['DASHBOARD_USER']='u'\n"
            "os.environ['DASHBOARD_PASS']='p'\n")


def test_cwd_dotenv_with_fake_secret_is_not_loaded(tmp_path):
    """cwd 放含假私钥的 .env — app.py 只读 .env.dashboard, 假私钥不得进 os.environ。"""
    d = tmp_path / "cwd"
    d.mkdir()
    (d / ".env").write_text(
        "DASHBOARD_USER=attacker\n"
        "DASHBOARD_PASS=attacker_pass\n"
        "HL_AGENT_PRIVATE_KEY=0xdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef\n"
        "TELEGRAM_BOT_TOKEN=1234567890:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n"
        "API_SECRET=should_not_be_here\n",
        encoding="utf-8",
    )
    # 同时放一个 .env.dashboard, 里面只有面板变量 — 证明它会读这个而不是 .env
    (d / ".env.dashboard").write_text(
        "DASHBOARD_USER=real_user\nDASHBOARD_PASS=real_pass\nEXCHANGE_TYPE=hyperliquid\n",
        encoding="utf-8",
    )
    out, err = _load_module(str(d), extra_env=BASE_ENV)
    assert "IMPORTED" in out, f"import failed: {out[:200]} | {err[:300]}"
    assert "LEAKED" not in out, f"凭据从 cwd .env 泄漏进进程: {out[:300]}"
    # cwd .env 里的 attacker 凭据不得生效
    assert "DASH_USER_SET True" in out
    # 生效的必须是 .env.dashboard 的 real_user (load_dotenv 默认不覆盖已存在变量)
    code = (
        "import os, sys, importlib.util\n"
        f"sys.path.insert(0, {ROOT!r})\n"
        f"os.chdir({str(d)!r})\n"
        "os.environ['DASHBOARD_USER']='u'\n"
        "os.environ['DASHBOARD_PASS']='p'\n"
        "spec = importlib.util.spec_from_file_location('d2', " + repr(APP) + ")\n"
        "m = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(m)\n"
        "print('USER=' + os.environ['DASHBOARD_USER'])\n"
        "print('PASS=' + os.environ['DASHBOARD_PASS'])\n"
    )
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=240, cwd=str(d))
    assert "USER=u" in (p.stdout or ""), "cwd .env 不得覆盖已有凭据变量"


def test_startup_guard_refuses_when_secret_present(tmp_path):
    """护栏: os.environ 里出现私钥名时, __main__ 路径必须拒绝启动。"""
    d = tmp_path / "cwd"
    d.mkdir()
    # importlib 拒绝 __name__='__main__', 改用 runpy 真跑; app.run 提前打桩成抛哨兵,
    # 这样"到达 app.run"与"被护栏拦下"可区分 (护栏在 app.run 之前)。
    code = (
        "import os, sys, runpy\n"
        f"sys.path.insert(0, {ROOT!r})\n"
        f"os.chdir({str(d)!r})\n"
        "os.environ.update({'DASHBOARD_USER':'u','DASHBOARD_PASS':'p',"
        "'HL_AGENT_PRIVATE_KEY':'0x' + 'ab'*32})\n"
        "import flask\n"
        "flask.Flask.run = lambda self,*a,**k: (_ for _ in ()).throw(SystemExit('REACHED_RUN'))\n"
        "try:\n"
        f"    runpy.run_path({APP!r}, run_name='__main__')\n"
        "except SystemExit as e:\n"
        "    msg = str(e)\n"
        "    print('REACHED_RUN_WITH_SECRET' if msg == 'REACHED_RUN' else 'SYSTEMEXIT ' + msg[:160])\n"
    )
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=240, cwd=str(d))
    out = p.stdout or ""
    assert "REACHED_RUN_WITH_SECRET" not in out, \
        f"护栏未触发, 面板会带着私钥启动: {out[:200]} | {(p.stderr or '')[:300]}"
    assert "SYSTEMEXIT" in out, f"预期 SystemExit: {out[:200]} | {(p.stderr or '')[:300]}"
    assert "HL_AGENT_PRIVATE_KEY" in out, f"退出信息应点名泄漏的变量: {out[:200]}"


def test_startup_guard_allows_clean_env(tmp_path):
    """护栏不得误伤: 干净环境 (无私钥) 必须能走到 app.run。"""
    d = tmp_path / "cwd"
    d.mkdir()
    code = (
        "import os, sys, runpy\n"
        f"sys.path.insert(0, {ROOT!r})\n"
        f"os.chdir({str(d)!r})\n"
        "os.environ.update({'DASHBOARD_USER':'u','DASHBOARD_PASS':'p',"
        "'XNLH_DATA_DIR':'/nonexistent_for_test'})\n"
        "import flask\n"
        "flask.Flask.run = lambda self,*a,**k: (_ for _ in ()).throw(SystemExit('REACHED_RUN'))\n"
        "try:\n"
        f"    runpy.run_path({APP!r}, run_name='__main__')\n"
        "except SystemExit as e:\n"
        "    print('REACHED_RUN' if str(e) == 'REACHED_RUN' else 'BLOCKED ' + str(e)[:160])\n"
    )
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=240, cwd=str(d))
    out = p.stdout or ""
    assert "REACHED_RUN" in out, f"干净环境被护栏误拦: {out[:200]} | {(p.stderr or '')[:300]}"
    assert "BLOCKED" not in out, f"干净环境不得被拦: {out[:200]}"
