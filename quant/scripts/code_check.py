"""
Code Check — 一键代码检验门禁 (分级加速版)
============================================
聚合十三道检查, 区分日常快速门禁与发布全量门禁:
  日常快速模式 (默认 / --fast, ≤25s):
    - 静态与语法: SYNTAX + F821 + DOCS_AUDIT
    - 契约与同源: PARAM_AUDIT + RUST_CONTRACT + PARITY_CONTRACT
    - 数据与环境: DATA + GO (vet + test)
    - 核心单测:   TESTS (定向运行关键回归套件)
  全量发布模式 (--full, 13/13 PASS):
    - 涵盖快速模式全部项
    - BLIND (14天滚动盲测冒烟)
    - TESTS (全量 pytest 套件)
    - INTEGRATION (选股交易全链 verify_integration.py)
    - RUST_PARITY (compare_rust_py.py 双引擎逐笔对账)
    - OPS_PARITY (verify_ops_parity.py Ops 双端长周期对账)
    - GO (构建核验 bin/xnlh-ctl)
"""
import ast
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QUANT = os.path.join(ROOT, 'quant')
RESULTS = []
_RECORD_LOCK = threading.Lock()


def record(name, ok, detail='', elapsed=None):
    with _RECORD_LOCK:
        RESULTS.append((name, ok, detail, elapsed))
        status_str = 'PASS' if ok is True else ('SKIP' if ok == 'SKIP' else 'FAIL')
        t_str = f" ({max(0.0, elapsed):5.2f}s)" if elapsed is not None else ""
        print(f"  [{status_str}] {name:<16}{t_str}" + (f" — {detail}" if detail else ''), flush=True)


def sh(cmd, cwd=None, env=None):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                       encoding='utf-8', errors='replace', cwd=cwd or ROOT,
                       env=env if env is not None else os.environ)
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


def check_param_audit():
    """T-14: 白盒参数一致性审计。验证 RiskController/TradingEngine 默认值与 presets 100% 同源对齐。"""
    t0 = time.monotonic()
    ok, out = sh(f'"{sys.executable}" quant/scripts/param_audit.py')
    lines = [l.strip() for l in out.splitlines() if '审计' in l or '吻合' in l or '失败' in l]
    detail = lines[-1] if lines else ('ok' if ok else 'failed')
    record('PARAM_AUDIT', ok, detail, elapsed=time.monotonic() - t0)


def check_tests(full=False):
    t0 = time.monotonic()
    if not full:
        # 日常核心测试套件: 覆盖预设冻结断言、风控回归守卫、工单防腐守卫
        cmd = f'"{sys.executable}" -m pytest tests/test_backtest_presets.py tests/test_risk_review_regressions.py tests/test_task_board_regressions.py -q --tb=no'
    else:
        # 全量模式: 检测 pytest-xdist，若可用则启用多核文件级并发调度 (--dist=loadfile)
        xdist_avail = False
        try:
            import xdist  # noqa: F401
            xdist_avail = True
        except ImportError:
            pass

        if xdist_avail:
            workers = min(os.cpu_count() or 4, 8)
            cmd = f'"{sys.executable}" -m pytest tests -n {workers} --dist=loadfile -q --tb=no'
        else:
            cmd = f'"{sys.executable}" -m pytest tests -q --tb=no'
    ok, out = sh(cmd, cwd=QUANT)
    tail = [l for l in out.splitlines() if l.strip()][-1:] or ['?']
    prefix = "" if full else "[core] "
    record('TESTS', ok, prefix + tail[0].strip(), elapsed=time.monotonic() - t0)


def check_parity_contract():
    """R02: fabricated equality, empty data and injected mismatches are release blockers.

    This tests the acceptance contract, not equivalence of production trades.
    """
    t0 = time.monotonic()
    ok, out = sh(f'"{sys.executable}" -m pytest quant/tests/test_risk_review_regressions.py -k r02 -q --tb=short')
    record('PARITY_CONTRACT', ok and 'passed' in out, out.strip().splitlines()[-1] if out.strip() else 'no output', elapsed=time.monotonic() - t0)


def check_integration(full=False, data_dir=None):
    t0 = time.monotonic()
    if not full:
        record('INTEGRATION', 'SKIP', '跳过选股全链集成仿真 (快速模式; --full 启用)', elapsed=time.monotonic() - t0)
        return
    env = dict(os.environ, XNLH_DATA_DIR=data_dir) if data_dir else None
    ok, out = sh(f'"{sys.executable}" quant/scripts/verify_integration.py', env=env)
    line = [l for l in out.splitlines() if 'RESULT' in l]
    record('INTEGRATION', ok and '0 FAIL' in out, line[0].strip() if line else out[-80:], elapsed=time.monotonic() - t0)


def check_rust_parity(full=False):
    """Python vs Rust 双引擎逐笔物理同源 (Rust 源码改动后必须先 cargo build --release)。

    背景: 2026-09-15 Mode A 退役提交只改了 Python signal_builder, Rust signal-builder
    仍是双模态, compare_rust_py 报 1103 处差异, 而当时 8/8 门禁全绿 — 该对账不在门禁内。
    """
    t0 = time.monotonic()
    if not full:
        record('RUST_PARITY', 'SKIP', '跳过双引擎逐笔物理对账 (快速模式; --full 启用)', elapsed=time.monotonic() - t0)
        return
    ok, out = sh(f'"{sys.executable}" quant/scripts/compare_rust_py.py')
    line = [l for l in out.splitlines() if 'RESULT' in l]
    detail = line[0].strip() if line else out[-80:]
    if ok and '0 discrepancies' not in out:
        detail += ' | 提示: Rust 源码改动后需先 cargo build --release'
    record('RUST_PARITY', ok and '0 discrepancies' in out, detail, elapsed=time.monotonic() - t0)


def check_rust_contract():
    """Rust 引擎契约静态审计 (RUST_ENGINE_CONTRACT.md C-xx 的可执行形式)。

    2026-09-21 接线: 该审计器 09-16 建好但从未接入任何门禁（"写了不跑"）。
    通过标准 = 实盘域 ERROR 0；行内 `@contract-exempt:...` 为人工复核豁免（见脚本头），
    WARN 为疑似级不阻塞。
    """
    t0 = time.monotonic()
    ok, out = sh(f'"{sys.executable}" quant/scripts/rust_contract_audit.py')
    line = [l for l in out.splitlines() if '汇总:' in l]
    record('RUST_CONTRACT', ok, line[0].strip() if line else out[-80:], elapsed=time.monotonic() - t0)


def _q(db, sql, params=()):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return c.execute(sql, params).fetchall()
    finally:
        c.close()


def _resolve_db(name):
    """数据文件定位 —— 统一走 config.paths 单一事实源 (T-68/T-69 同款教训:
    自带第二套硬编码回退, 会在数据目录迁移后恒读空库 → 门禁假红/假绿)。
    0 字节桩文件一律跳过 (>1KB 才算有效); 全无返回 None。"""
    cands = []
    if QUANT not in sys.path:
        sys.path.insert(0, QUANT)
    try:
        from config.paths import get_db_path
        cands.append(get_db_path(name))
    except Exception:
        pass
    cands.append(os.path.join(QUANT, 'data', name))
    for p in cands:
        try:
            if os.path.exists(p) and os.path.getsize(p) > 1024:
                return p
        except OSError:
            pass
    return None


def _snapshot_sqlite(src_path: str, dst_path: str):
    """通过 SQLite 原生 backup API 创建物理一致性只读快照。
    确保即便源库存在未 checkpoint 的已提交 WAL 事务，快照也包含完整一致数据。
    若源非有效 SQLite 数据库则回退为安全普通复制。
    """
    dst_parent = os.path.dirname(dst_path)
    if dst_parent and not os.path.exists(dst_parent):
        os.makedirs(dst_parent, exist_ok=True)
    try:
        src_uri = f"file:{os.path.realpath(src_path)}?mode=ro"
        with sqlite3.connect(src_uri, uri=True) as src_conn:
            with sqlite3.connect(dst_path) as dst_conn:
                src_conn.backup(dst_conn)
    except Exception:
        shutil.copyfile(src_path, dst_path)


class ShmGateCache:
    """WSL/Linux 内存镜像加速器 (T-FIX-20261026-GATE-SHM-EQUIVALENCE):
    在 /dev/shm 建立只读数据库副本，规避 Windows NTFS 跨盘 9P/drvfs 高延迟 I/O 争用。
    严格满足四项等价性与恢复不变量：
    1. 角色独立：alpha_os.db 与 hyperliquid_1h.db 分别解析来源，仅在底层文件同一（samefile）时复用软链，严禁实体混用；
    2. 显式基线：优先尊重调用者显式传入的 BASELINE_DATA_DIR，按快照原件复制/镜像，绝不以实时库替代固定快照；
    3. WAL 一致性：使用 SQLite 原生 backup API 捕获源库已提交未 checkpoint 的 WAL 记录，确保快照 100% 数据等价；
    4. 环境恢复：精确追踪并还原自身注入的环境变量，未启用（enabled=False）或初始化失败时绝对不修改/不删除调用者已有环境。
    """
    def __init__(self, enabled=True, base_dir=None):
        self.enabled = enabled
        self.base_dir = base_dir
        self.temp_dir = None
        self._applied_env = {}

    def _set_env(self, key: str, value: str):
        if key not in self._applied_env:
            self._applied_env[key] = (key in os.environ, os.environ.get(key))
        os.environ[key] = value

    def __enter__(self):
        if not self.enabled:
            return self

        target_base = Path(self.base_dir) if self.base_dir else Path('/dev/shm')
        if not target_base.exists() or not os.access(str(target_base), os.W_OK):
            return self

        alpha_src = _resolve_db('alpha_os.db')
        if not alpha_src or not os.path.exists(alpha_src):
            return self

        try:
            self.temp_dir = tempfile.mkdtemp(prefix='xnlh_gate_shm_', dir=str(target_base))
            target_alpha = os.path.join(self.temp_dir, 'alpha_os.db')
            _snapshot_sqlite(alpha_src, target_alpha)

            # 1. 独立解析 hyperliquid_1h.db (G1 修复: 角色独立)
            hl_src = _resolve_db('hyperliquid_1h.db')
            if hl_src and os.path.exists(hl_src):
                target_hl = os.path.join(self.temp_dir, 'hyperliquid_1h.db')
                is_same = False
                try:
                    is_same = os.path.samefile(alpha_src, hl_src)
                except OSError:
                    is_same = os.path.realpath(alpha_src) == os.path.realpath(hl_src)
                if is_same:
                    try:
                        os.symlink('alpha_os.db', target_hl)
                    except OSError:
                        _snapshot_sqlite(hl_src, target_hl)
                else:
                    _snapshot_sqlite(hl_src, target_hl)

            # 2. 显式固定 BASELINE_DATA_DIR 处理 (G1 修复: 尊重显式基线)
            caller_baseline = os.environ.get('BASELINE_DATA_DIR')
            baseline_source_dir = Path(caller_baseline) if caller_baseline else Path(ROOT) / 'data' / 'baseline'
            if baseline_source_dir.exists() and baseline_source_dir.is_dir():
                mirrored_baseline = os.path.join(self.temp_dir, 'baseline')
                os.makedirs(mirrored_baseline, exist_ok=True)
                for item in baseline_source_dir.iterdir():
                    if item.is_file() and not item.name.endswith(('-wal', '-shm')):
                        target_file = os.path.join(mirrored_baseline, item.name)
                        try:
                            if item.is_symlink():
                                link_target = os.readlink(str(item))
                                os.symlink(link_target, target_file)
                            else:
                                shutil.copyfile(str(item), target_file)
                        except OSError:
                            shutil.copyfile(str(item), target_file)
                self._set_env('BASELINE_DATA_DIR', mirrored_baseline)

            # 3. 注册只读内存镜像路径环境变量
            self._set_env('XNLH_SHM_DATA_DIR', self.temp_dir)
        except Exception:
            self.cleanup()
        return self

    def cleanup(self):
        if self.temp_dir and os.path.exists(self.temp_dir):
            try:
                shutil.rmtree(self.temp_dir, ignore_errors=True)
            except Exception:
                pass
            self.temp_dir = None

        for key, (was_set, orig_val) in self._applied_env.items():
            if was_set:
                os.environ[key] = orig_val
            else:
                os.environ.pop(key, None)
        self._applied_env.clear()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()


def check_data():
    t0 = time.monotonic()
    problems = []
    a_db = _resolve_db('alpha_os.db')
    if not a_db:
        record('DATA', False, 'alpha_os.db 不存在或为空壳 (0 字节)', elapsed=time.monotonic() - t0)
        return
    # 0 字节/损坏库也要走 FAIL 分支而不是把 code_check 炸掉 (此前 OperationalError
    # 直接抛异常终止整个门禁流程 —— 一个数据门禁不该有让全部门禁瘫痪的能力)
    try:
        n_t = _q(a_db, "SELECT COUNT(*) FROM ohlcv_1h WHERE ts LIKE '%T%'")[0][0]
    except sqlite3.Error as e:
        record('DATA', False, f'alpha_os.db 不可用 ({e}); 0 字节或损坏', elapsed=time.monotonic() - t0)
        return
    if n_t:
        problems.append(f'{n_t} 条 T 格式残留')
    dup = _q(a_db, "SELECT COUNT(*) FROM (SELECT ts,symbol,COUNT(*) n FROM ohlcv_1h GROUP BY ts,symbol HAVING n>1)")[0][0]
    if dup:
        problems.append(f'{dup} 组重复 (ts,symbol)')
    core = _q(a_db, "SELECT symbol, COUNT(*) FROM ohlcv_1h WHERE symbol IN ('SNDK','SPCX') GROUP BY symbol")
    if len(core) < 2 or any(r[1] < 100 for r in core):
        problems.append(f'长周期哨兵标的数据不足: {core}')
    u_db = os.path.join(QUANT, 'universe', 'universe.db')
    if os.path.exists(u_db):
        n_pool = _q(u_db, "SELECT COUNT(DISTINCT symbol) FROM asset_scores")[0][0]
        if n_pool < 10:
            problems.append(f'universe asset_scores 仅 {n_pool} 标的')
    # 选股主源质检 (T-29, 2026-09-12): hyperliquid_1h.db — T-21 原生化后选股主源已切换,
    # 旧 stock_perp.db 冻结退役; 门禁若继续读它将在 09-16 起恒红且修复指令失真
    sp_db = _resolve_db('hyperliquid_1h.db')
    sp_note = ''
    if sp_db:
        dup_sp = _q(sp_db, "SELECT COUNT(*) FROM (SELECT symbol, ts, COUNT(*) n FROM ohlcv_1h "
                           "GROUP BY symbol, ts HAVING n>1)")[0][0]
        if dup_sp:
            problems.append(f'hyperliquid_1h {dup_sp} 组重复 (symbol,ts)')
        n_sp = _q(sp_db, "SELECT COUNT(DISTINCT symbol) FROM ohlcv_1h")[0][0]
        if n_sp < 50:
            problems.append(f'hyperliquid_1h 仅 {n_sp} 标的有 1H 数据')
        mx_sp = _q(sp_db, "SELECT MAX(ts) FROM ohlcv_1h")[0][0]
        if mx_sp:
            import calendar as _cal
            import time as _t
            mx_epoch = _cal.timegm(_t.strptime(mx_sp, '%Y-%m-%d %H:%M:%S'))
            age_d = (_t.time() - mx_epoch) / 86400
            sp_note = f", hyperliquid_1h {n_sp} 标的 (最新 {age_d:.1f} 天前)"
            if age_d > 7:
                problems.append(f'hyperliquid_1h 1H 过期 {age_d:.1f} 天 (>7) — '
                                f'跑 python -m quant.universe.data_refresh')

    # 读取当前实盘轮换池 (区分实盘池与历史深度哨兵标的，消除歧义)
    live_pool = []
    t_db = _resolve_db('trading_log.db')
    if t_db:
        try:
            live_pool = [r[0] for r in _q(t_db, "SELECT symbol FROM pool_symbols ORDER BY symbol")]
        except Exception:
            pass
    pool_desc = f"实盘池 {live_pool}, " if live_pool else ""
    record('DATA', not problems, '; '.join(problems) if problems else
           f"{pool_desc}长周期哨兵 {[(r[0], r[1]) for r in core]}, universe {n_pool} 标的{sp_note}, 格式统一无重复",
           elapsed=time.monotonic() - t0)


def check_blind(full=False, skip=False, data_dir=None):
    t0 = time.monotonic()
    if not full:
        record('BLIND', 'SKIP', '跳过 14 天滚动盲测 (快速模式; 提 PR/合主干请跑 --full)', elapsed=time.monotonic() - t0)
        return
    if skip:
        record('BLIND', 'SKIP', 'skipped (--skip-blind)', elapsed=time.monotonic() - t0)
        return
    env = dict(os.environ, XNLH_DATA_DIR=data_dir) if data_dir else None
    ok, out = sh(f'"{sys.executable}" -m quant.universe.rolling_backtest '
                 f'--mode v2 --pool 5 --days 14 --capital 500', env=env)
    line = [l for l in out.splitlines() if 'Total Return' in l]
    overlap_free = '[U-1] overlap guard' in out
    record('BLIND', ok and overlap_free,
           (line[0].strip() if line else out[-60:]) + (' | U-1 guard ON' if overlap_free else ' | ⚠ guard 未打印'),
           elapsed=time.monotonic() - t0)


def check_ops_parity(full=False, data_dir=None):
    """Ops 生产双端 (Python vs Rust) 100% 对账门禁 verify_ops_parity.py。"""
    t0 = time.monotonic()
    if not full:
        record('OPS_PARITY', 'SKIP', '跳过 Ops 双端长周期对账 (快速模式; --full 启用)', elapsed=time.monotonic() - t0)
        return
    env = dict(os.environ, XNLH_DATA_DIR=data_dir) if data_dir else None
    ok, out = sh(f'"{sys.executable}" quant/scripts/verify_ops_parity.py', env=env)
    line = [l for l in out.splitlines() if 'ALL OPS PARITY' in l]
    detail = line[0].strip() if line else out[-80:]
    record('OPS_PARITY', ok and 'ALL OPS PARITY CHECKS PASSED' in out, detail, elapsed=time.monotonic() - t0)


def check_go(full=False):
    """Go 外测运维模块静态门禁: 静态资源同源比对 + go vet + go test + 构建核验。"""
    t0 = time.monotonic()
    go_dir = os.path.join(ROOT, 'quant-go')
    if not os.path.exists(go_dir):
        record('GO', False, 'quant-go 目录缺失，门禁失败', elapsed=time.monotonic() - t0)
        return

    ok_which, _ = sh('which go || where go')
    if not ok_which:
        record('GO', False, '系统未找到 go 编译环境', elapsed=time.monotonic() - t0)
        return

    # 1. 静态资源同源防腐校验 (防止 Python 与 Go 双端前端副本漂移)
    py_assets = os.path.join(ROOT, 'quant', 'dashboard')
    go_assets = os.path.join(go_dir, 'pkg', 'serve', 'assets')
    asset_pairs = [
        ('templates/terminal_v6.html', 'templates/terminal_v6.html'),
        ('static/js/panel.js', 'static/js/panel.js'),
        ('static/css/panel.css', 'static/css/panel.css'),
    ]
    for rel_py, rel_go in asset_pairs:
        f_py = os.path.join(py_assets, rel_py)
        f_go = os.path.join(go_assets, rel_go)
        if not (os.path.exists(f_py) and os.path.exists(f_go)):
            record('GO', False, f'面板静态资源缺失: py_exists={os.path.exists(f_py)}, go_exists={os.path.exists(f_go)} ({rel_py})', elapsed=time.monotonic() - t0)
            return
        with open(f_py, 'rb') as fp, open(f_go, 'rb') as fg:
            h_py = hashlib.sha256(fp.read()).hexdigest()
            h_go = hashlib.sha256(fg.read()).hexdigest()
            if h_py != h_go:
                record('GO', False, f'面板静态资源同源漂移: {rel_py} 与 Go 副本哈希不一致 (可运行 python quant/scripts/sync_assets.py --to-go 同步)', elapsed=time.monotonic() - t0)
                return

    ok_vet, out_vet = sh('go vet ./...', cwd=go_dir)
    if not ok_vet:
        record('GO', False, f'go vet 失败: {out_vet[:100].strip()}', elapsed=time.monotonic() - t0)
        return

    ok_test, out_test = sh('go test ./...', cwd=go_dir)
    if not ok_test:
        record('GO', False, f'go test 失败: {out_test[:100].strip()}', elapsed=time.monotonic() - t0)
        return

    if not full:
        record('GO', True, '静态同源 / vet / test 全通 (快速模式; --full 跑完整构建)', elapsed=time.monotonic() - t0)
        return

    ok_build, out_build = sh('GOTOOLCHAIN=local go build -buildvcs=false -trimpath -ldflags="-s -w" -o bin/xnlh-ctl ./cmd/xnlh-ctl', cwd=go_dir)
    if not ok_build:
        record('GO', False, f'原生构建失败: {out_build[:100].strip()}', elapsed=time.monotonic() - t0)
        return

    record('GO', True, '静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)', elapsed=time.monotonic() - t0)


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
        dirs[:] = [d for d in dirs if d not in ('archive', '.pytest_cache', '__pycache__', 'research')]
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

    # 生产入口 docstring 扫描
    rd_path = os.path.join(QUANT, 'universe', 'run_daily.py')
    if os.path.exists(rd_path):
        with open(rd_path, encoding='utf-8') as f:
            if 'Binance 股票永续' in f.read():
                problems.append("universe/run_daily.py: 残留 Binance 股票永续 过时架构描述")

    # 依赖与环境模板防腐扫描
    req_path = os.path.join(QUANT, 'requirements.txt')
    if os.path.exists(req_path):
        with open(req_path, encoding='utf-8') as f:
            req_content = f.read()
            if 'run_real.py' in req_content:
                problems.append("quant/requirements.txt: 残留 run_real.py 核心交易链过时描述")
            if 'status_check.py' in req_content:
                problems.append("quant/requirements.txt: 引用了已删除的 status_check.py")

        # T-OPS-18 (2026-10-06): run_real.py 防复活断言 (双向)。
        # 该文件是 Rust 化之前的 Python 实盘引擎入口, 已归档至
        # archive/legacy/run_real.py, 全仓 import 引用 = 0。
        # AGENTS.md Never 第 7 条禁止复活已归档模块, 这里把它变成门禁可判定的:
        # 归档副本必须存在 (否则等于"删了但没留档"), 原路径必须不存在 (否则复活)。
        _legacy_rr = os.path.join(ROOT, 'archive', 'legacy', 'run_real.py')
        _live_rr = os.path.join(QUANT, 'run_real.py')
        if not os.path.exists(_legacy_rr):
            problems.append(
                "T-OPS-18: archive/legacy/run_real.py 缺失 — 退役代码必须有归档副本"
            )
        if os.path.exists(_live_rr):
            problems.append(
                "T-OPS-18: quant/run_real.py 复活 — 该文件已退役归档 "
                "(archive/legacy/run_real.py), 严禁复活 (AGENTS.md Never 第 7 条)"
            )

    env_ex = os.path.join(ROOT, '.env.example')
    if os.path.exists(env_ex):
        with open(env_ex, encoding='utf-8') as f:
            if 'BINANCE_API_KEY' in f.read():
                problems.append(".env.example: 残留已弃用的 BINANCE_API_KEY 字段")

    ok = len(problems) == 0
    record('DOCS_AUDIT', ok, '; '.join(problems) if problems else 'README/依赖清单/环境模板 100% 同源无过时残留', elapsed=time.monotonic() - t0)


if __name__ == '__main__':
    full_mode = '--full' in sys.argv
    skip_blind = '--skip-blind' in sys.argv
    mode_desc = "全量发布门禁 (13/13 完整验证)" if full_mode else "日常快速门禁 (≤25s 极速回归, --full 可切全量)"

    t_start = time.monotonic()
    print('=' * 75)
    print(f'  XNLH Code Check — {mode_desc}')
    print('=' * 75)
    # ── Phase 1: 轻量与静态检查 (秒级完成, 快速拦截语法/参数/数据错误) ──
    check_syntax()
    check_f821()
    check_docs_audit()
    check_param_audit()
    check_rust_contract()
    check_data()
    check_parity_contract()

    # 快速失败守卫: 若 Phase 1 已经有 FAIL，立刻阻断退出，避免无谓跑重型回测
    phase1_failed = [n for n, ok, _, _ in RESULTS if ok is False]
    if phase1_failed:
        print('=' * 75)
        print(f"  🚨 快速静态门禁发现失败项: {phase1_failed}，已阻断后续重型测试。")
        sys.exit(1)

    # ── Phase 2: 重型任务并发执行 (充分利用 16 核并发, 消除单进程死等) ──
    from concurrent.futures import ThreadPoolExecutor

    with ShmGateCache(enabled=full_mode) as shm:
        shm_data_dir = shm.temp_dir
        heavy_tasks = [
            lambda: check_blind(full=full_mode, skip=skip_blind, data_dir=shm_data_dir),
            lambda: check_tests(full=full_mode),
            lambda: check_integration(full=full_mode, data_dir=shm_data_dir),
            lambda: check_rust_parity(full=full_mode),
            lambda: check_ops_parity(full=full_mode, data_dir=shm_data_dir),
            lambda: check_go(full=full_mode),
        ]

        with ThreadPoolExecutor(max_workers=len(heavy_tasks)) as executor:
            futures = [executor.submit(fn) for fn in heavy_tasks]
            for f in futures:
                f.result()

    total_elapsed = time.monotonic() - t_start
    print('=' * 75)
    failed = [n for n, ok, _, _ in RESULTS if ok is False]
    skipped = [n for n, ok, _, _ in RESULTS if ok == 'SKIP']
    passed = [n for n, ok, _, _ in RESULTS if ok is True]

    summary = f"  RESULT: {len(passed)}/{len(RESULTS)} PASS [总耗时: {total_elapsed:.2f}s]"
    if skipped:
        summary += f" ({len(skipped)} SKIPPED: {skipped})"
    if failed:
        summary += f"  FAILED: {failed}"
    print(summary)

    # 打印耗时最高的 Top 3 检查项，便于持续监控瓶颈
    timed_results = [(name, el) for name, _, _, el in RESULTS if el is not None]
    timed_results.sort(key=lambda x: x[1], reverse=True)
    if timed_results and full_mode:
        top_str = ', '.join([f"{n}: {t:.1f}s" for n, t in timed_results[:3]])
        print(f"  ⏱ 耗时前三: {top_str}")

    if not full_mode and not failed:
        print("  💡 提示: 日常快速门禁已全通。提 PR 或合入 main 前请跑 python quant/scripts/code_check.py --full")
    print('=' * 75)
    sys.exit(1 if failed else 0)
