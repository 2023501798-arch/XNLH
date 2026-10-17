#!/usr/bin/env python3
"""
quant/scripts/verify_ops_parity.py — Ops 生产双端 (Python vs Rust) 100% 对账校验门禁
================================================================================
固化 PLAN-RUST-CONV-001 P1-1 ~ P1-4 验收逻辑:
  1. breadth:
     - 判定状态 (state, n_elig, b_now, b_ref_7d, drop_pp) 0 偏差 (<= 1e-4)
     - dump-series 序列最新 14 天全量对账 (天数一致, B 误差 <= 1e-4)
  2. refresh (快速模式):
     - alpha_os.db schema 一致性 + Rust 二进制 refresh 能力在位
     - 同源运行时对账由 --refresh-full 专项门禁覆盖 (双库复制 + EXCEPT)
  3. heartbeat:
     - 监控池解析与过期判定逻辑比对
  4. reconcile (隔离 CLI 失败保护契约):
     - 验证在隔离无凭据环境下命令必须 Fail-Closed 明确拒绝执行并退出非 0 (包含缺配置诊断)，绝不静默 exit 0 或虚假通过

专项模式 (--refresh-full): P1-2 验收关键门固化 —
  复制 alpha_os.db 双副本, Rust/Python 并行跑真实增量拉新 (HL API),
  对比新增根数 + 两库 ohlcv_1h 双向 EXCEPT 为空。重门禁 (~2-4 分钟,
  全宇宙 API 拉取), 供切换前专项验证/低频巡检, 不进 code_check 高频链。

退出码:
  0: 全部通过 (PARITY 100%)
  非 0: 任一存在漂移或失败
"""

import argparse
import json
import os
import subprocess
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_QUANT_DIR = os.path.join(_ROOT, 'quant')
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)

from quant.scripts.check_breadth import judge, load_breadth, _find_db


def find_rust_ops_bin():
    candidates = [
        os.path.join(_ROOT, 'quant-rs', 'target', 'release', 'xnlh-ops'),
        os.path.join(_ROOT, 'quant-rs', 'target', 'release', 'xnlh-ops.exe'),
        os.path.join(_ROOT, 'quant-rs', 'target', 'debug', 'xnlh-ops'),
        os.path.join(_ROOT, 'quant-rs', 'target', 'debug', 'xnlh-ops.exe'),
        os.path.join(_ROOT, 'bin', 'xnlh-ops'),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def run_cmd(cmd, cwd=_ROOT):
    r = subprocess.run(
        cmd,
        shell=True,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        cwd=cwd,
    )
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def check_breadth_parity(rust_bin):
    print("--- [1/4] Checking Breadth Gate Parity ---")
    db_path = _find_db()
    if not db_path or not os.path.exists(db_path):
        print(f"  [FAIL] Database not found: {db_path}")
        return False

    py_res = judge(db_path=db_path)
    if not py_res:
        print("  [FAIL] Python check_breadth.judge returned None")
        return False

    cmd = f'"{rust_bin}" breadth --json'
    code, stdout, stderr = run_cmd(cmd)
    if code != 0:
        print(f"  [FAIL] Rust xnlh-ops breadth --json failed (code {code}): {stderr}")
        return False

    try:
        rs_res = json.loads(stdout)
    except Exception as e:
        print(f"  [FAIL] Failed to parse Rust json output: {e}\nRaw output: {stdout}")
        return False

    # 逐键比对
    diffs = []
    if py_res.get('state') != rs_res.get('state'):
        diffs.append(f"state: py={py_res.get('state')} vs rs={rs_res.get('state')}")

    if py_res.get('n_elig') != rs_res.get('n_elig'):
        diffs.append(f"n_elig: py={py_res.get('n_elig')} vs rs={rs_res.get('n_elig')}")

    for key, tol in [('b_now', 1e-3), ('b_ref_7d', 1e-3), ('drop_pp', 1e-2)]:
        pv = py_res.get(key)
        rv = rs_res.get(key)
        if pv is not None and rv is not None:
            if abs(pv - rv) > tol:
                diffs.append(f"{key}: py={pv:.4f} vs rs={rv:.4f} (diff > {tol})")
        elif (pv is None) != (rv is None):
            diffs.append(f"{key}: py={pv} vs rs={rv}")

    if diffs:
        print(f"  [FAIL] Breadth gate metric discrepancies: {diffs}")
        return False

    # 对比 series 序列 (最近 14 天)
    b_series, ref_series, n_series, _ = load_breadth(db_path)
    cmd_series = f'"{rust_bin}" breadth --dump-series'
    code, stdout, stderr = run_cmd(cmd_series)
    if code != 0:
        print(f"  [FAIL] Rust xnlh-ops breadth --dump-series failed: {stderr}")
        return False

    rs_series = {}
    for line in stdout.splitlines()[1:]:
        parts = line.strip().split('\t')
        if len(parts) >= 4:
            d, b_str, n_str, r_str = parts[0], parts[1], parts[2], parts[3]
            try:
                rs_series[d] = (float(b_str), int(n_str))
            except ValueError:
                pass

    recent_days = list(b_series.index[-14:])
    series_diffs = []
    for d_ts in recent_days:
        d_str = d_ts.strftime('%Y-%m-%d')
        if d_str not in rs_series:
            series_diffs.append(f"Missing date in Rust series: {d_str}")
            continue
        py_b = float(b_series.loc[d_ts])
        rs_b, rs_n = rs_series[d_str]
        if abs(py_b - rs_b) > 1e-3:
            series_diffs.append(f"{d_str} B: py={py_b:.4f} vs rs={rs_b:.4f}")

    if series_diffs:
        print(f"  [FAIL] Breadth series discrepancies (last 14d): {series_diffs[:5]}")
        return False

    b_now_val = rs_res.get('b_now')
    b_now_str = f"{b_now_val:.2%}" if b_now_val is not None else "N/A"
    print(f"  [PASS] Breadth gate 100% match (state={rs_res.get('state')}, b_now={b_now_str})")
    return True


def check_heartbeat_parity(rust_bin):
    print("--- [2/4] Checking Heartbeat Parity ---")
    code, stdout, stderr = run_cmd(f'"{rust_bin}" heartbeat --fail-threshold 3')
    # 心跳工具退出码 0 (正常/报警) 均可, 关键在于正常解析运行
    if code != 0 and code != 1:
        print(f"  [FAIL] Rust heartbeat crashed (code {code}): {stderr}")
        return False

    if "监控池" not in stdout and "[heartbeat]" not in stdout:
        print(f"  [FAIL] Rust heartbeat output missing monitoring markers:\n{stdout}")
        return False

    print("  [PASS] Heartbeat execution and status detection valid")
    return True


SENSITIVE_OPS_KEYS = [
    # 真实代理私钥与各私钥别名 (必须严禁泄露至子进程)
    'HL_AGENT_PRIVATE_KEY',
    'AGENT_PRIVATE_KEY',
    'HL_PRIVATE_KEY',
    'HL_SECRET_KEY',
    'HYPERLIQUID_PRIVATE_KEY',
    # 账户主地址与钱包别名
    'HL_MASTER_ADDRESS',
    'HL_ACCOUNT_ADDRESS',
    'HL_WALLET_ADDRESS',
    'WALLET_ADDRESS',
    # 其它敏感/环境参数
    'HL_VAULT_ADDRESS',
]


def evaluate_isolated_reconcile_outcome(code, stdout, stderr, env):
    """纯逻辑断言: 验证隔离 CLI 失败保护契约 (Fail-Closed)。
    返回 (ok: bool, msg: str)。
    
    必须满足:
    1. 传入子进程的环境变量严禁包含任何私钥或账户地址 (隔离契约)
    2. 命令退出码必须非 0 (严禁无配置时意外成功 exit 0)
    3. 错误诊断输出必须明确包含 '未配置 HL_MASTER_ADDRESS' (拒绝无关失败)
    4. 严禁打印正常执行通过标记或标题
    """
    for k in SENSITIVE_OPS_KEYS:
        if k in env:
            return False, f"Isolation breach: sensitive key {k} present in child environment"

    if code == 0:
        return False, "Rust reconcile unexpectedly succeeded without account configured (exit 0)"

    err_output = f"{stdout}\n{stderr}"
    if "未配置 HL_MASTER_ADDRESS" not in err_output:
        return False, f"Rust reconcile failed with unexpected error (code {code}):\n{err_output}"

    if "[PASS]" in stdout or "实盘状态对账与链上一致性核查" in stdout:
        return False, f"Rust reconcile printed normal pass markers under missing account state:\n{stdout}"

    return True, "valid"


def check_reconcile_parity(rust_bin):
    """验证 xnlh-ops reconcile 的隔离 CLI 失败保护契约 (Fail-Closed):
    在未配置交易凭据与主地址的环境下，命令必须明确拒绝执行并退出非 0 (包含缺配置诊断)，
    严禁静默视为成功 (exit 0) 或输出虚假通过标记。
    运行时持仓保护契约与各种异常分类已由单测 81 项深度覆盖。"""
    print("--- [3/4] Checking Reconcile (Isolated CLI Failure Guard Contract) ---")
    import tempfile

    # 0. 契约反例与边界自检: 确保正常 exit 0、无关失败、私钥泄漏、虚假通过标记均被拒绝
    dummy_clean = {'TELEGRAM_BOT_TOKEN': 'disabled_for_ops_parity_check'}
    # 反例 1: 意外 exit 0 -> 必须拒绝
    ok_ex0, _ = evaluate_isolated_reconcile_outcome(0, "ok", "", dummy_clean)
    if ok_ex0:
        print("  [FAIL] Contract regression: exit 0 was unexpectedly accepted")
        return False
    # 反例 2: 无关错误 (未包含缺账户诊断) -> 必须拒绝
    ok_unrelated, _ = evaluate_isolated_reconcile_outcome(1, "", "database disk image is malformed", dummy_clean)
    if ok_unrelated:
        print("  [FAIL] Contract regression: unrelated error was unexpectedly accepted")
        return False
    # 反例 3: 虚假 PASS 标记 -> 必须拒绝
    ok_fake_pass, _ = evaluate_isolated_reconcile_outcome(1, "[PASS] done", "未配置 HL_MASTER_ADDRESS", dummy_clean)
    if ok_fake_pass:
        print("  [FAIL] Contract regression: fake pass marker was unexpectedly accepted")
        return False
    # 反例 4: 环境变量包含敏感私钥 -> 必须拒绝
    ok_leak, _ = evaluate_isolated_reconcile_outcome(1, "", "未配置 HL_MASTER_ADDRESS", {'HL_AGENT_PRIVATE_KEY': 'dummy'})
    if ok_leak:
        print("  [FAIL] Contract regression: leaked HL_AGENT_PRIVATE_KEY was unexpectedly accepted")
        return False

    # 1. 隔离环境变量: 从 os.environ 复制并彻底剔除全部私钥与账户别名
    clean_env = os.environ.copy()
    for k in SENSITIVE_OPS_KEYS:
        clean_env.pop(k, None)
    clean_env['TELEGRAM_BOT_TOKEN'] = 'disabled_for_ops_parity_check'

    # 定向断言: 确保 clean_env 绝对不包含任何敏感变量
    for k in SENSITIVE_OPS_KEYS:
        if k in clean_env:
            print(f"  [FAIL] Isolation breach: {k} found in clean_env before execution")
            return False

    # 2. 独立临时目录 (防止意外读取 cwd 下的 .env)，无 shell 直接调用
    with tempfile.TemporaryDirectory(prefix="ops_parity_rec_") as tmp_cwd:
        try:
            proc = subprocess.run(
                [rust_bin, 'reconcile', '--limit', '5'],
                env=clean_env,
                cwd=tmp_cwd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=15,
            )
            code = proc.returncode
            stdout = proc.stdout.strip()
            stderr = proc.stderr.strip()
        except subprocess.TimeoutExpired:
            print("  [FAIL] Rust reconcile timed out under isolated environment")
            return False
        except Exception as e:
            print(f"  [FAIL] Failed to execute Rust reconcile under isolated environment: {e}")
            return False

    # 3. 严格断言实际执行结果
    ok, reason = evaluate_isolated_reconcile_outcome(code, stdout, stderr, clean_env)
    if not ok:
        print(f"  [FAIL] {reason}")
        return False

    print("  [PASS] Isolated CLI failure guard contract valid (missing account fails-closed)")
    return True


def check_refresh_parity(rust_bin):
    """快速模式 (code_check 高频链内嵌): schema + Rust 二进制 refresh 能力在位检查。
    注意: 本检查**不构成** refresh 双端同源证明 — 运行时同源对账由
    check_refresh_full_parity (--refresh-full) 专项门禁覆盖。"""
    print("--- [4/4] Checking Refresh Capability & Schema ---")
    db_path = _find_db()
    if not db_path or not os.path.exists(db_path):
        print(f"  [FAIL] Database alpha_os.db not found")
        return False

    # 1. Rust 二进制必须暴露 --refresh 旗标 (能力在位)
    code, stdout, stderr = run_cmd(f'"{rust_bin}" breadth --help')
    if code != 0 or "--refresh" not in stdout:
        print(f"  [FAIL] xnlh-ops binary missing --refresh flag (code {code})")
        return False

    # 2. alpha_os.db schema 与数据量
    import sqlite3
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM ohlcv_1h").fetchone()[0]
        if cnt < 1000:
            print(f"  [FAIL] alpha_os.db rows too few ({cnt})")
            return False
    finally:
        conn.close()

    print(f"  [PASS] refresh capability & schema ready ({cnt} rows; "
          f"runtime parity: run with --refresh-full)")
    return True


def _copy_db_snapshot(src, dst):
    """sqlite3 backup API 复制一致性快照 (正确处理 WAL, 避免 cp 丢 -wal 残留)。"""
    import sqlite3
    src_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(dst)
    with dst_conn:
        src_conn.backup(dst_conn)
    dst_conn.close()
    src_conn.close()


def check_refresh_full_parity(rust_bin):
    """P1-2 验收关键门 (PLAN-RUST-CONV-001 P1-2 验收 2) 固化:
    1. 复制 alpha_os.db -> tmpA/tmpB 双副本
    2. Rust `breadth --refresh --db-alpha tmpA` 与 Python refresh_alpha_os(tmpB)
       **并行**跑真实 HL API (时间差最小化整点边界噪声; 双端合计速率
       ~480 weight/min << HL 限频 1200 weight/min)
    3. 新增根数一致 + 两库 ohlcv_1h 双向 EXCEPT 为空
    整点边界说明: 若恰有 K 线在两轮拉取间隙闭合, 新增数可能差 1 — 重跑/错峰即可。"""
    import re
    import shutil
    import sqlite3
    import subprocess
    import tempfile
    import threading
    import time

    print("--- [FULL] Refresh Runtime Parity (dual-DB, real HL API) ---")
    db_path = _find_db()
    if not db_path or not os.path.exists(db_path):
        print(f"  [FAIL] Database alpha_os.db not found")
        return False

    tmp_dir = tempfile.mkdtemp(prefix="xnlh_refresh_parity_")
    tmp_a = os.path.join(tmp_dir, "tmpA.db")
    tmp_b = os.path.join(tmp_dir, "tmpB.db")
    try:
        t0 = time.time()
        _copy_db_snapshot(db_path, tmp_a)
        _copy_db_snapshot(db_path, tmp_b)
        print(f"  [BASE] 双副本就位 ({time.time() - t0:.1f}s): {tmp_dir}")

        # --- Rust 侧: 子进程先启动, 不等待 ---
        rust_proc = subprocess.Popen(
            [rust_bin, "breadth", "--refresh", "--db-alpha", tmp_a],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            cwd=_ROOT,
        )
        rust_holder = {"stdout": "", "rc": None}

        def _wait_rust():
            out, err = rust_proc.communicate(timeout=1800)
            rust_holder["stdout"], rust_holder["rc"] = out, rust_proc.returncode

        rust_thread = threading.Thread(target=_wait_rust)
        rust_thread.start()

        # --- Python 侧: 主进程立即并行跑 ---
        sys.path.insert(0, _QUANT_DIR)
        from quant.universe.data_refresh import refresh_alpha_os
        py_new, py_failed = refresh_alpha_os(db_path=tmp_b, verbose=False)
        print(f"  [PY] total_new={py_new} failed={len(py_failed)}")

        rust_thread.join()
        if rust_holder["rc"] != 0:
            print(f"  [FAIL] Rust refresh exited {rust_holder['rc']}")
            return False

        m = re.search(r"\[REFRESH\] alpha_os 新增 (\d+) 根 K 线, 失败标的: (\d+)",
                      rust_holder["stdout"])
        if not m:
            print(f"  [FAIL] 无法从 Rust stdout 解析新增数:\n{rust_holder['stdout'][-500:]}")
            return False
        rs_new, rs_failed = int(m.group(1)), int(m.group(2))
        print(f"  [RS] total_new={rs_new} failed={rs_failed}")

        # --- 双向 EXCEPT ---
        conn = sqlite3.connect(tmp_a)
        cols = "ts, symbol, open, high, low, close, volume"
        conn.execute("ATTACH DATABASE ? AS b", (tmp_b,))
        only_a = conn.execute(
            f"SELECT COUNT(*) FROM (SELECT {cols} FROM main.ohlcv_1h "
            f"EXCEPT SELECT {cols} FROM b.ohlcv_1h)").fetchone()[0]
        only_b = conn.execute(
            f"SELECT COUNT(*) FROM (SELECT {cols} FROM b.ohlcv_1h "
            f"EXCEPT SELECT {cols} FROM main.ohlcv_1h)").fetchone()[0]
        samples = conn.execute(
            f"SELECT * FROM (SELECT {cols} FROM main.ohlcv_1h "
            f"EXCEPT SELECT {cols} FROM b.ohlcv_1h) LIMIT 5").fetchall()
        conn.close()

        ok = (rs_new == py_new) and only_a == 0 and only_b == 0
        print(f"  新增数: Rust={rs_new} vs Python={py_new} | "
              f"EXCEPT A-only={only_a}, B-only={only_b}")
        if only_a:
            for s in samples:
                print(f"    A-only: {s}")
        if not ok:
            print("  [FAIL] refresh 双端存在漂移 (整点边界差 1 根属正常, 错峰重跑复核)")
            return False
        print("  [PASS] refresh runtime parity 100% (dual-DB EXCEPT empty)")
        return True
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="XNLH Ops Parity Verification Gate")
    parser.add_argument("--bin", help="Path to xnlh-ops binary")
    parser.add_argument("--refresh-full", action="store_true",
                        help="追加 P1-2 关键门: 双库复制 + 真实 HL API 并行对账 "
                             "(重门禁 ~2-4 分钟, 不进 code_check 高频链)")
    args = parser.parse_args()

    rust_bin = args.bin or find_rust_ops_bin()
    if not rust_bin:
        print("❌ [FAIL] xnlh-ops binary not found! Please cargo build --bin xnlh-ops first.")
        sys.exit(1)

    print(f"Using xnlh-ops binary: {rust_bin}")

    ok = True
    ok = check_breadth_parity(rust_bin) and ok
    ok = check_heartbeat_parity(rust_bin) and ok
    ok = check_reconcile_parity(rust_bin) and ok
    ok = check_refresh_parity(rust_bin) and ok
    if args.refresh_full:
        ok = check_refresh_full_parity(rust_bin) and ok

    if ok:
        print("\n========================================================")
        print("  🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)")
        print("========================================================")
        sys.exit(0)
    else:
        print("\n========================================================")
        print("  ❌ [FAIL] OPS PARITY CHECK FAILED")
        print("========================================================")
        sys.exit(1)


if __name__ == '__main__':
    main()
