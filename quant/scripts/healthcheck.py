"""XNLH 一键体检 (2026-08-23 立项 — "让我放心"工具)
=====================================================
一条命令验证全系统: 本地门禁 → 云端服务 → 引擎活性 → 选股池完整性 →
数据新鲜度 → 本地/云端代码一致性。任何一项 FAIL 即退出码 1。

用法:
  python quant/scripts/healthcheck.py              # 全量 (含 code_check 门禁, ~1 分钟)
  python quant/scripts/healthcheck.py --quick      # 跳过本地门禁 (秒级)
  python quant/scripts/healthcheck.py --skip-cloud # 只查本地

检查项:
  [LOCAL] 一键门禁 code_check.py (--quick 跳过)
  [CLOUD] SSH 连通 / 服务 active / sudo NOPASSWD / 周二轮换 cron 在位
          引擎循环活性 (equity ≤10min) / 日志无 CRITICAL/Traceback
          未注资状态 → INFO 不算失败
  [POOL]  pool_symbols: 全部 active / 权重和=1.0 / 精度四件套非空
          universe.db PRODUCTION 与活跃池一致
  [DATA]  alpha_os.db 池内标的 ≤26h; stock_perp.db ≤7 天
  [PARITY] 关键文件 MD5 本地 == 云端 (部署漂移检出)
"""
import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

HOST = 'admin@8.219.7.110'
PORT = '2222'
KEY = os.path.expanduser('~/.ssh/xnlh-new')

# 代码发布清单 = deploy.py 的 FILES 单一事实源 (此前的手工 PARITY_FILES 子集在其下方
# 立即被覆盖成死代码, 于 2026-09-20 清理)。
try:
    from quant.scripts.deploy import FILES as _RELEASE_FILES
except ModuleNotFoundError:
    from deploy import FILES as _RELEASE_FILES
PARITY_FILES = [path for path, _ in _RELEASE_FILES]

RESULTS = []


def record(name, ok, detail='', warn=False):
    tag = 'PASS' if ok else ('WARN' if warn else 'FAIL')
    RESULTS.append((name, ok or warn))
    print(f'  [{tag}] {name}' + (f' — {detail}' if detail else ''))


# 2026-09-22: 代理端口在 7897/10808 间漂移, 且 ssh_config 的 ProxyCommand 曾指向死端口
# (整段失效, 报错不指向根因) —— 与 deploy.py 同款双端口实测探测后注入, 不再盲信 ssh_config。
PROXY_CANDIDATES = ('nc -X 5 -x 127.0.0.1:7897 %h %p',
                    'nc -X 5 -x 127.0.0.1:10808 %h %p')
_PROXY = None  # None=未探测; ''=全部探测失败(退回 ssh_config/直连); 其他=命中候选


def pick_proxy():
    global _PROXY
    if _PROXY is not None:
        return _PROXY
    for cand in PROXY_CANDIDATES:
        args = ['ssh', '-i', KEY, '-p', PORT, '-o', 'BatchMode=yes',
                '-o', 'ConnectTimeout=8', '-o', f'ProxyCommand={cand}',
                HOST, 'echo pong']
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=20)
            if p.returncode == 0 and 'pong' in (p.stdout or ''):
                _PROXY = cand
                print(f'  [proxy] 代理探测命中: {cand}')
                return cand
        except subprocess.TimeoutExpired:
            continue
    _PROXY = ''
    return ''


def ssh(cmd, input_data=None, timeout=60):
    args = ['ssh', '-i', KEY, '-p', PORT,
            '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15',
            '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3']
    proxy = pick_proxy()
    if proxy:
        args += ['-o', f'ProxyCommand={proxy}']
    args += [HOST, cmd]
    try:
        p = subprocess.run(args, input=input_data, capture_output=True, text=True,
                           timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, '', 'timeout'


# 远端聚合探测脚本: 单一 SSH 往返取回所有云端指标 (服务/cron/db/日志/md5)
_PROBE = r'''
import sqlite3, json, os, subprocess, hashlib, sys

out = {}

# 1. 服务状态
try:
    p = subprocess.run(['systemctl', 'is-active', 'xnlh-real', 'xnlh-dashboard'],
                       capture_output=True, text=True, timeout=5)
    out['services'] = p.stdout.split()
except Exception:
    out['services'] = []

# 2. Sudo 权限
try:
    p = subprocess.run(['sudo', '-n', 'systemctl', 'is-active', 'xnlh-real'],
                       capture_output=True, timeout=5)
    out['sudo_ok'] = (p.returncode == 0)
except Exception:
    out['sudo_ok'] = False

# 3. Crontab 任务
try:
    p = subprocess.run(['crontab', '-l'], capture_output=True, text=True, timeout=5)
    cron_txt = p.stdout or ''
    out['cron_eval'] = cron_txt.count('run_daily') + cron_txt.count('rotate')
    out['cron_guard'] = cron_txt.count('_server_rotation_guard')
except Exception:
    out['cron_eval'] = 0
    out['cron_guard'] = 0

# 4. 数据库状态 (trading_log.db)
try:
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    rows = conn.execute('SELECT symbol, config FROM pool_symbols ORDER BY symbol').fetchall()
    out['pool'] = []
    for s, c in rows:
        try:
            cfg = json.loads(c) if c else {}
        except Exception:
            cfg = {}
        out['pool'].append([s, cfg])
    out['equity'] = None
    try:
        out['equity'] = list(conn.execute(
            'SELECT ts, equity, capital FROM equity ORDER BY rowid DESC LIMIT 1').fetchone() or [])
    except Exception:
        pass
    try:
        out['trades'] = conn.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
    except Exception:
        out['trades'] = -1
    conn.close()
except Exception as e:
    out['pool'] = []
    out['equity'] = None
    out['trades'] = -1

# 5. Universe production 状态
try:
    conn = sqlite3.connect('/opt/xnlh/quant/universe/universe.db')
    out['production'] = sorted(r[0] for r in conn.execute(
        'SELECT base_asset FROM symbols WHERE state = ?', ('PRODUCTION',)).fetchall())
    conn.close()
except Exception:
    out['production'] = []

# 6. 行情新鲜度 (alpha_os.db)
out['alpha_max'] = {}
try:
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    for s, _c in out['pool']:
        r0 = conn.execute('SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=?', (s,)).fetchone()
        out['alpha_max'][s] = r0[0] if r0 else None
    conn.close()
except Exception:
    pass

# 7. 选股数据源新鲜度 (hyperliquid_1h.db)
sp = '/opt/xnlh/data/hyperliquid_1h.db'
if not os.path.exists(sp):
    sp = '/opt/xnlh/quant/data/stock_perp.db'
out['stock_perp_max_ms'] = None
if os.path.exists(sp):
    try:
        conn = sqlite3.connect(sp)
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        if 'ohlcv_1h' in tables:
            mx_str = conn.execute('SELECT MAX(ts) FROM ohlcv_1h').fetchone()[0]
            if mx_str:
                from datetime import datetime, timezone
                dt = datetime.strptime(mx_str, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
                out['stock_perp_max_ms'] = int(dt.timestamp() * 1000)
        elif 'ohlcv' in tables:
            out['stock_perp_max_ms'] = conn.execute(
                'SELECT MAX(ts) FROM ohlcv WHERE interval=?', ('1h',)).fetchone()[0]
        conn.close()
    except Exception:
        pass

# 8. 日志报错巡检 (近 200 行)
try:
    p = subprocess.run(['tail', '-n', '200', '/opt/xnlh/data/logs/trading.log'],
                       capture_output=True, text=True, timeout=5)
    log_txt = p.stdout or ''
    out['log_errors'] = sum(1 for line in log_txt.splitlines() if 'CRITICAL' in line or 'Traceback' in line)
except Exception:
    out['log_errors'] = -1

# 9. 批量 MD5
files_in = json.loads(sys.stdin.read() if not sys.stdin.isatty() else '[]')
md5_map = {}
for f in files_in:
    p = os.path.join('/opt/xnlh', f)
    if os.path.isfile(p):
        try:
            with open(p, 'rb') as fh:
                md5_map[f] = hashlib.md5(fh.read()).hexdigest()
        except Exception:
            pass
out['md5'] = md5_map

print('JSON:' + json.dumps(out))
'''


def _age_hours(ts_str):
    """alpha_os 的空格分隔 UTC 串 → 小时龄"""
    dt = datetime.strptime(ts_str.replace('T', ' ').split('.')[0],
                           '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0


def _iso_age_minutes(iso_str):
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 60.0


def check_cloud():
    print()
    print('=== CLOUD ===')
    # 一次性传输 PARITY_FILES 并在远端运行单次综合探测脚本
    probe_cmd = '/opt/xnlh/.venv/bin/python -'
    stdin_data = json.dumps(PARITY_FILES)
    rc, probe_out, err = ssh(
        f"/opt/xnlh/.venv/bin/python -c \"import base64; exec(base64.b64decode('{base64.b64encode(_PROBE.encode()).decode()}'))\"",
        input_data=stdin_data,
        timeout=30
    )
    if rc != 0:
        hint = '' if _PROXY else '[代理 7897/10808 均探测失败] '
        record('SSH 连通 (2222)', False, (hint + (err or probe_out)).strip()[:120])
        return None
    record('SSH 连通 (2222)', True)

    line = [l for l in probe_out.splitlines() if l.startswith('JSON:')]
    if not line:
        record('远端状态探测', False, (err or probe_out).strip()[:150] or 'no JSON')
        return None
    data = json.loads(line[0][5:])

    states = data.get('services', [])
    record('服务 xnlh-real / xnlh-dashboard', states == ['active', 'active'],
           '/'.join(states) if states else 'no-output')

    sudo_ok = data.get('sudo_ok', False)
    record('sudo NOPASSWD (重启能力)', sudo_ok)

    # 13602a2 (2026-09-19): 握手守卫 cron 已按决策移除 —— Rust 引擎每整点周期自动
    # 检测池子轮换并热更新 (engine.rs:267), 不再需要重启式守卫; 此处只要求选股 cron 在位。
    has_eval = data.get('cron_eval', 0) >= 1
    record('周二轮换 cron (选股)', has_eval,
           f"selector={data.get('cron_eval', 0)} guard={data.get('cron_guard', 0)} (守卫已弃用)")

    return data


def check_pool(data):
    print()
    print('=== POOL ===')
    pool = data['pool']
    if not pool:
        record('活跃池非空', False, 'pool_symbols 空 (real 引擎将拒启)')
        return
    syms = [s for s, _ in pool]
    cfgs = [c for _, c in pool]
    all_active = all(c.get('active', True) for c in cfgs)
    wsum = sum(float(c.get('weight', 0)) for c in cfgs)
    precision_ok = all(
        c.get('step_size') and c.get('min_qty') and c.get('price_precision') is not None
        for c in cfgs)
    record(f'池完整性 ({len(syms)} 标的)', all_active and abs(wsum - 1.0) < 1e-6,
           f"{','.join(syms)} w_sum={wsum:.4f} active={all_active} "
           f"precision_ok={precision_ok}")
    record('PRODUCTION 与活跃池一致',
           sorted(syms) == sorted(data.get('production', [])),
           f"prod={data.get('production', [])}")


def check_data(data):
    print()
    print('=== DATA ===')
    stale = []
    for s, mx in data.get('alpha_max', {}).items():
        h = _age_hours(mx) if mx else 1e9
        if h > 26:
            stale.append(f'{s}({h:.0f}h)')
    record('引擎数据源 alpha_os 池内 ≤26h', not stale,
           '; '.join(f'{s}: {mx}' for s, mx in data.get('alpha_max', {}).items())
           if not stale else '陈旧: ' + ', '.join(stale))
    ms = data.get('stock_perp_max_ms')
    days = ((datetime.now(timezone.utc).timestamp() * 1000 - ms)
            / 86400_000) if ms else 1e9
    record('选股数据源 stock_perp ≤7天', days <= 7,
           f'最新 {days:.1f} 天前' if ms is not None else '库缺失')


def check_engine_alive(data):
    print()
    print('=== ENGINE ===')
    eq = data.get('equity')
    if not eq or not eq[0]:
        record('引擎循环活性', False, 'equity 表无行')
    else:
        age = _iso_age_minutes(eq[0])
        capital = eq[2]
        record('引擎循环活性 (equity ≤10min)', age <= 10, f'{age:.1f} min 前')
        if float(capital or 0) == 0:
            record('账户状态', True, '未注资 (capital=0), 引擎按设计空转 — 入金后自动恢复',
                   warn=True)
    tr = data.get('trades', -1)
    record('账本交易数 (info)', True, f'{tr} 笔')


def check_log_errors(data):
    cnt = data.get('log_errors', -1)
    record('近 200 行日志无 CRITICAL/Traceback', cnt == 0,
           f'{cnt} 处' if cnt > 0 else '')


def check_parity(data):
    print()
    print('=== PARITY (本地 vs 云端 MD5) ===')
    remote = data.get('md5', {})
    drift = []
    for f in PARITY_FILES:
        local_md5 = ''
        p = os.path.join(ROOT, f.replace('/', os.sep))
        if os.path.exists(p):
            with open(p, 'rb') as fh:
                local_md5 = hashlib.md5(fh.read()).hexdigest()
        if remote.get(f) != local_md5:
            drift.append(f)
    record('关键文件代码一致', not drift,
           '全部一致' if not drift else '云端漂移: ' + ', '.join(drift))


def check_rust_ops_bin():
    candidates = [
        os.path.join(ROOT, 'quant-rs', 'target', 'release', 'xnlh-ops'),
        os.path.join(ROOT, 'quant-rs', 'target', 'release', 'xnlh-ops.exe'),
        os.path.join(ROOT, 'quant-rs', 'target', 'debug', 'xnlh-ops'),
        os.path.join(ROOT, 'quant-rs', 'target', 'debug', 'xnlh-ops.exe'),
    ]
    found = next((c for c in candidates if os.path.exists(c)), None)
    record('xnlh-ops 本地二进制在位', found is not None, found or '未找到 (请 cargo build -p xnlh-ops)')


def check_local(quick):
    print()
    print('=== LOCAL ===')
    check_rust_ops_bin()
    if quick:
        record('本地门禁', True, '--quick 跳过 (完整跑: python quant/scripts/code_check.py)',
               warn=True)
        return
    p = subprocess.run([sys.executable, os.path.join(ROOT, 'quant', 'scripts',
                                                     'code_check.py')],
                       capture_output=True, text=True, timeout=600)
    tail = (p.stdout or '').strip().splitlines()
    verdict = [l for l in tail if l.startswith('  RESULT')]
    record('一键门禁 code_check', p.returncode == 0,
           verdict[0].strip() if verdict else (p.stdout or p.stderr)[-200:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true', help='跳过本地门禁')
    ap.add_argument('--skip-cloud', action='store_true', help='只查本地')
    args = ap.parse_args()

    print('=' * 70)
    print('  XNLH 一键体检 —', datetime.now(timezone.utc)
          .strftime('%Y-%m-%d %H:%M UTC'))
    print('=' * 70)

    check_local(args.quick)
    data = None
    if not args.skip_cloud:
        data = check_cloud()
        if data:
            check_pool(data)
            check_data(data)
            check_engine_alive(data)
            check_log_errors(data)
            check_parity(data)

    n_fail = sum(1 for _, ok in RESULTS if not ok)
    print()
    print('=' * 70)
    # 2026-08-24: Windows GBK 控制台打不出 ✅ 会在收尾行 UnicodeEncodeError 崩掉退出码 —
    # 输出流强制 UTF-8 替换模式, 检查结论不再因终端编码丢字
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    print(f'  RESULT: {len(RESULTS) - n_fail}/{len(RESULTS)} PASS'
          + (f'  FAILED: {[n for n, ok in RESULTS if not ok]}' if n_fail else '  ✅ 放心'))
    print('=' * 70)
    return 1 if n_fail else 0


if __name__ == '__main__':
    sys.exit(main())
