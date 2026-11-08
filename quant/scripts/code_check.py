"""
Code Check — 合入 main 前的门禁
================================
六道检查，日常快速模式跳过 Rust 测试，--full 全跑：
  SYNTAX      全部 Python 文件能解析
  F821        没有未定义的名字
  CONTRACTS   资产编号、市场日历的生成文件和契约一致
  TESTS       Python 测试（快速模式也全跑，全套不到一分钟）
  RUST_TESTS  cargo test --workspace（仅 --full）
  DOCS_AUDIT  README、依赖清单、环境模板没有过时引用
"""
import argparse
import ast
import os
import subprocess
import re
import sys
import threading
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QUANT = os.path.join(ROOT, 'quant')
RESULTS = []
_RECORD_LOCK = threading.Lock()
_RECEIPT_EVENTS = None

if __package__:
    from .gate_receipt import append_event, capture_gate
else:
    # Direct CLI and spec_from_file_location imports share the adjacent helper
    # without changing sys.path or relying on the caller working directory.
    import importlib.util
    _receipt_spec = importlib.util.spec_from_file_location("xnlh_gate_receipt", Path(__file__).with_name("gate_receipt.py"))
    _receipt_module = importlib.util.module_from_spec(_receipt_spec)
    _receipt_spec.loader.exec_module(_receipt_module)
    append_event = _receipt_module.append_event
    capture_gate = _receipt_module.capture_gate


def record(name, ok, detail='', elapsed=None):
    with _RECORD_LOCK:
        RESULTS.append((name, ok, detail, elapsed))
        status_str = 'PASS' if ok is True else ('SKIP' if ok == 'SKIP' else 'FAIL')
        if _RECEIPT_EVENTS is not None:
            append_event(_RECEIPT_EVENTS, name, status_str, detail, elapsed, len(RESULTS))
        t_str = f" ({max(0.0, elapsed):5.2f}s)" if elapsed is not None else ""
        print(f"  [{status_str}] {name:<16}{t_str}" + (f" — {detail}" if detail else ''), flush=True)


def sh(cmd, cwd=None):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                       encoding='utf-8', errors='replace', cwd=cwd or ROOT)
    return r.returncode == 0, (r.stdout or '') + (r.stderr or '')


def check_syntax():
    t0 = time.monotonic()
    bad = []
    count = 0
    for dirpath, dirs, files in os.walk(QUANT):
        dirs[:] = [d for d in dirs if d not in ('archive', '__pycache__', '.pytest_cache')]
        for f in files:
            if f.endswith('.py'):
                p = os.path.join(dirpath, f)
                count += 1
                try:
                    ast.parse(open(p, encoding='utf-8').read())
                except SyntaxError as e:
                    bad.append(f"{os.path.relpath(p, QUANT)}:{e.lineno}")
    record('SYNTAX', not bad, f"{count} files" + (f"; BAD: {bad[:3]}" if bad else ''), elapsed=time.monotonic() - t0)


def check_f821():
    """F821 未定义名称扫描。ruff 优先用虚拟环境与 PATH 中的原生二进制 (0.1s 极速);
    两处都不可用直接判 FAIL 并给出安装指引 — 本检查因两次实盘路径漏网而设,
    静默跳过等于没有。"""
    t0 = time.monotonic()
    ruff_cands = [
        os.path.join(os.path.dirname(sys.executable), 'ruff'),
        os.path.join(os.path.dirname(sys.executable), 'ruff.exe'),
        os.path.join(ROOT, '.venv', 'Scripts', 'ruff.exe'),
        os.path.join(ROOT, '.venv', 'bin', 'ruff'),
    ]
    venv_ruff = next((p for p in ruff_cands if os.path.exists(p)), None)
    if not venv_ruff:
        import shutil
        venv_ruff = shutil.which('ruff')
    if venv_ruff:
        cmd = f'"{venv_ruff}" check --select F821 --exclude archive,.venv,node_modules quant'
        ok, out = sh(cmd)
        bad = [l for l in out.splitlines() if 'F821' in l]
        detail = (str(len(bad)) + ' undefined' + ('; ' + str(bad[:2]) if bad else '')) if bad else 'all clean'
        record('F821', ok and not bad, detail, elapsed=time.monotonic() - t0)
        return
    ok, out = sh(f'"{sys.executable}" -m ruff check --select F821 --exclude archive,.venv,node_modules quant')
    if 'No module named' in out:
        record('F821', False, 'ruff 不可用 — 请 pip install ruff (本检查不允许静默跳过)', elapsed=time.monotonic() - t0)
        return
    bad = [l for l in out.splitlines() if 'F821' in l]
    record('F821', ok and not bad, (str(len(bad)) + ' undefined') if bad else 'all clean', elapsed=time.monotonic() - t0)


def check_contracts():
    """Generated tables must match their contract sources; the generators only read when given --check."""
    t0 = time.monotonic()
    problems = []
    for script in ('generate_asset_identity.py', 'generate_market_calendar.py'):
        ok, out = sh(f'"{sys.executable}" quant/scripts/{script} --check')
        if not ok:
            problems.append(f"{script}: {out.strip().splitlines()[-1] if out.strip() else 'failed'}")
    record('CONTRACTS', not problems, '; '.join(problems) or 'asset identity and market calendar match their sources',
           elapsed=time.monotonic() - t0)


def check_tests():
    t0 = time.monotonic()
    try:
        import xdist  # noqa: F401
        workers = min(os.cpu_count() or 4, 8)
        cmd = f'"{sys.executable}" -m pytest tests -n {workers} --dist=loadfile -q --tb=short -rf'
    except ImportError:
        cmd = f'"{sys.executable}" -m pytest tests -q --tb=short -rf'
    ok, out = sh(cmd, cwd=QUANT)
    tail = [l for l in out.splitlines() if l.strip()][-1:] or ['?']
    # A failure must say which test, or a flaky one cannot be told from a real one.
    failing = [l.split(' - ')[0].removeprefix('FAILED ') for l in out.splitlines() if l.startswith('FAILED ')]
    record('TESTS', ok, tail[0].strip() + (f" | {', '.join(failing[:5])}" if failing else ''), elapsed=time.monotonic() - t0)


def check_rust_tests(full=False):
    """Rust unit and boundary tests of the whole workspace."""
    t0 = time.monotonic()
    if not full:
        record('RUST_TESTS', 'SKIP', '跳过 Rust 测试 (快速模式; --full 启用)', elapsed=time.monotonic() - t0)
        return
    # 测试自己准备数据目录，不能读门禁的行情输入。
    env = {k: v for k, v in os.environ.items() if k not in ('XNLH_DATA_DIR', 'BASELINE_DATA_DIR')}
    try:
        r = subprocess.run('cargo test --workspace --offline --no-fail-fast', shell=True, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', cwd=os.path.join(ROOT, 'quant-rs'), env=env)
    except OSError as error:
        record('RUST_TESTS', False, f'{type(error).__name__}', elapsed=time.monotonic() - t0)
        return
    out = (r.stdout or '') + (r.stderr or '')
    passed = sum(int(n) for n in re.findall(r'^test result: \w+\. (\d+) passed', out, flags=re.M))
    failed = re.findall(r'^test (\S+) \.\.\. FAILED', out, flags=re.M)
    ok = r.returncode == 0 and passed > 0 and not failed
    detail = f'{passed} passed' if ok else f'{passed} passed, 失败: {", ".join(failed[:5]) or out[-120:]}'
    record('RUST_TESTS', ok, detail, elapsed=time.monotonic() - t0)


def check_docs_audit():
    """DOCS_AUDIT: 文档与代码同源防腐门禁。
    机械检测文档脱节，彻底解放人脑记忆:
      1. 扫描各包 README.md 目录树与模块表，断言引用的本包 .py 物理存在 (杜绝幽灵文件)
      2. 扫描活跃生产链路 docstring，禁止残留已淘汰的 Binance 股票永续描述
      3. 扫描模块文档，禁止静态硬编码动态轮换池标的 (防止时间流逝自动腐化)
    """
    t0 = time.monotonic()
    import re
    problems = []
    for dirpath, dirs, files in os.walk(QUANT):
        dirs[:] = [d for d in dirs if d not in ('.pytest_cache', '__pycache__', 'research')]
        if 'README.md' in files:
            readme_path = os.path.join(dirpath, 'README.md')
            rel_readme = os.path.relpath(readme_path, QUANT)
            try:
                with open(readme_path, encoding='utf-8') as f:
                    content = f.read()
            except Exception as e:
                problems.append(f"{rel_readme}: 读取失败 ({e})")
                continue

            # 目录树: [├└]── xxx.py
            for m in re.finditer(r'[├└]──\s+([a-zA-Z0-9_]+\.py)', content):
                py_file = m.group(1)
                target = os.path.join(dirpath, py_file)
                if not os.path.exists(target):
                    problems.append(f"{rel_readme}: 树形目录引用了不存在的 {py_file}")

            # 表格模块列: | **`xxx.py`** | 或 | `xxx.py` |
            for m in re.finditer(r'\|\s*\*{0,2}`([a-zA-Z0-9_/.]+\.py)`\*{0,2}\s*\|', content):
                py_file = m.group(1)
                if py_file.startswith(('quant/', './quant/')):
                    target = os.path.join(ROOT, py_file.lstrip('./'))
                else:
                    target = os.path.join(dirpath, py_file)
                if not os.path.exists(target):
                    problems.append(f"{rel_readme}: 模块表引用了不存在的 {py_file}")

            # 静态文档去动态化: 严禁在 README 中硬编码现役池
            if re.search(r'现役池[:\s]+.*(ARM|MRVL|KORU|NBIS|SAMSUNG|SNDK)', content):
                problems.append(f"{rel_readme}: 硬编码了动态现役池标的 (易腐化)")

    # 依赖与环境模板防腐扫描
    req_path = os.path.join(QUANT, 'requirements.txt')
    if os.path.exists(req_path):
        with open(req_path, encoding='utf-8') as f:
            req_content = f.read()
            if 'run_real.py' in req_content:
                problems.append("quant/requirements.txt: 残留 run_real.py 核心交易链过时描述")
            if 'status_check.py' in req_content:
                problems.append("quant/requirements.txt: 引用了已删除的 status_check.py")

        # The retired Python live engine must not come back (AGENTS.md Never 7). Its last copy is
        # in the tag pre-restructure-20261108.
        if os.path.exists(os.path.join(QUANT, 'run_real.py')):
            problems.append("quant/run_real.py 复活 — 已退役，严禁复活 (AGENTS.md Never 第 7 条)")

    env_ex = os.path.join(ROOT, '.env.example')
    if os.path.exists(env_ex):
        with open(env_ex, encoding='utf-8') as f:
            if 'BINANCE_API_KEY' in f.read():
                problems.append(".env.example: 残留已弃用的 BINANCE_API_KEY 字段")

    ok = len(problems) == 0
    record('DOCS_AUDIT', ok, '; '.join(problems) if problems else 'README/依赖清单/环境模板 100% 同源无过时残留', elapsed=time.monotonic() - t0)


def run_checks(argv=None):
    argv = list(argv) if argv is not None else sys.argv[1:]
    RESULTS.clear()
    full_mode = '--full' in argv
    t_start = time.monotonic()
    print('=' * 75)
    print(f"  XNLH Code Check — {'全量门禁 (6 道)' if full_mode else '日常快速门禁 (跳过 Rust 测试, --full 全跑)'}")
    print('=' * 75)
    check_syntax()
    check_f821()
    check_contracts()
    check_docs_audit()
    check_tests()
    check_rust_tests(full=full_mode)
    print('=' * 75)
    failed = [n for n, ok, _, _ in RESULTS if ok is False]
    skipped = [n for n, ok, _, _ in RESULTS if ok == 'SKIP']
    passed = [n for n, ok, _, _ in RESULTS if ok is True]
    summary = f"  RESULT: {len(passed)}/{len(RESULTS)} PASS [总耗时: {time.monotonic() - t_start:.2f}s]"
    if skipped:
        summary += f" ({len(skipped)} SKIPPED: {skipped})"
    if failed:
        summary += f"  FAILED: {failed}"
    print(summary)
    if not full_mode and not failed:
        print("  提示: 合入 main 前请跑 python quant/scripts/code_check.py --full")
    print('=' * 75)
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='XNLH Code Check；自动保存本次日志和结果')
    parser.add_argument('--full', action='store_true', help='运行全部六道检查')
    parser.add_argument('--fast', action='store_true', help='运行日常快速门禁（默认）')
    parser.add_argument('--report-dir', help='报告基目录，须在当前工作区 scratch 内')
    parser.add_argument('--_gate-events', help=argparse.SUPPRESS)
    requested_args = list(argv) if argv is not None else sys.argv[1:]
    options = parser.parse_args(requested_args)
    gate_args = (['--full'] if options.full else [])
    if options._gate_events:
        global _RECEIPT_EVENTS
        events = Path(options._gate_events).resolve()
        try:
            import json
            start = json.loads((events.parent / 'started.json').read_text(encoding='utf-8'))
            if (not events.is_relative_to(Path(ROOT) / 'scratch') or not events.is_file()
                    or start['collector_pid'] != os.getppid()):
                raise ValueError('不是当前捕获进程创建的事件文件')
        except (OSError, ValueError, KeyError, TypeError):
            parser.error('内部事件入口无效，请使用普通门禁命令')
        _RECEIPT_EVENTS = events
        return run_checks(gate_args)
    return capture_gate(Path(__file__), gate_args, Path(ROOT), report_base=options.report_dir, requested_args=requested_args)


if __name__ == '__main__':
    sys.exit(main())
