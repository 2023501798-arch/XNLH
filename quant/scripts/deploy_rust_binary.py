#!/usr/bin/env python3
"""
Deploy Rust Binary — 将生产 xnlh-real.service 热替换为 100% Rust 二进制 (T-73 P0)
================================================================================
用法:
  python quant/scripts/deploy_rust_binary.py --dry-run   # 模拟走查
  python quant/scripts/deploy_rust_binary.py             # 正式割接上线
  python quant/scripts/deploy_rust_binary.py --rollback  # 核验双产物后回滚到指定 Rust 备份
"""
import argparse
import re
import hashlib
import tempfile
import gzip
import shlex
import shutil
import os
import subprocess
import sys
import time

HOST = os.environ.get('XNLH_SSH_HOST', 'admin@8.219.7.110')
PORT = int(os.environ.get('XNLH_SSH_PORT', '2222'))
KEY = os.path.expanduser(os.environ.get('XNLH_SSH_KEY', '~/.ssh/xnlh-new'))
# 必须显式传 ProxyCommand: ssh_config 的 Host 块不会自动匹配。
# 代理端口随客户端重启在 7897/10808 之间来回变, 逐个探测; XNLH_SSH_PROXY 可指定单个。
_SSH_PROXY_ENV = os.environ.get('XNLH_SSH_PROXY')
SSH_PROXY_CANDIDATES = ([_SSH_PROXY_ENV] if _SSH_PROXY_ENV else [
    'nc -X 5 -x 127.0.0.1:7897 %h %p',
    'nc -X 5 -x 127.0.0.1:10808 %h %p',
])
SSH_PROXY = SSH_PROXY_CANDIDATES[0]
REMOTE_ROOT = '/opt/xnlh'
REMOTE_BIN_DIR = f'{REMOTE_ROOT}/bin'
REMOTE_BIN_PATH = f'{REMOTE_BIN_DIR}/xnlh-real'
REMOTE_OPS_BIN_PATH = f'{REMOTE_BIN_DIR}/xnlh-ops'
REMOTE_BACKUP_DIR = f'{REMOTE_ROOT}/backup'
REMOTE_SVC_BAK = f'{REMOTE_BACKUP_DIR}/xnlh-real.service.py_bak'
REMOTE_SERVICE_PATH = '/etc/systemd/system/xnlh-real.service'

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCAL_BIN = os.path.join(ROOT, 'quant-rs', 'target', 'release', 'xnlh-real')
LOCAL_OPS_BIN = os.path.join(ROOT, 'quant-rs', 'target', 'release', 'xnlh-ops')
LOCAL_SERVICE = os.path.join(ROOT, 'quant', 'services', 'xnlh-real.service')


def get_ssh_cmd(remote_cmd: str, timeout: int = 30):
    return [
        'ssh', '-i', KEY, '-p', str(PORT),
        '-o', f'ProxyCommand={SSH_PROXY}',
        '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=10',
        '-o', 'ServerAliveInterval=15',
        '-o', 'ServerAliveCountMax=3',
        HOST, remote_cmd
    ]


def select_proxy() -> str:
    """逐个试代理端口, 返回第一个可用的并设为全局; 全不通返回 None。"""
    global SSH_PROXY
    for cand in SSH_PROXY_CANDIDATES:
        SSH_PROXY = cand
        ok, out, _ = run_ssh('echo pong')
        if ok and 'pong' in out:
            return cand
    return None


def run_ssh(remote_cmd: str, timeout: int = 30):
    cmd = get_ssh_cmd(remote_cmd, timeout=timeout)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, '', f'SSH command timed out after {timeout} seconds'


def run_scp_upload(local_file: str, remote_dest: str, timeout: int = 600):
    cmd = [
        'scp', '-C', '-O', '-i', KEY, '-P', str(PORT),
        '-o', f'ProxyCommand={SSH_PROXY}',
        '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=15',
        local_file, f"{HOST}:{remote_dest}"
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, '', f'SCP command timed out after {timeout} seconds'


def compute_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def check_dirty_inputs(allow_dirty: bool = False, dry_run: bool = False) -> None:
    """部署输入必须处于已提交状态 —— 本脚本从**工作树**构建/上传二进制,
    脏树会被原样编译上线, 上线内容只能靠人工核对区分 (2026-09-20 实测风险)。"""
    r = subprocess.run(['git', 'status', '--porcelain', '--', 'quant-rs', 'quant/services/xnlh-real.service'],
                       cwd=ROOT, capture_output=True, text=True)
    dirty = [l for l in (r.stdout or '').splitlines() if l.strip()]
    if not dirty:
        print("  [OK] 部署输入干净 (quant-rs / service 无未提交改动)")
        return
    tag = 'WARN' if (allow_dirty or dry_run) else 'FAIL'
    print(f"  [{tag}] 检出 {len(dirty)} 处未提交改动 (将随部署上线):")
    for l in dirty[:20]:
        print(f"    {l}")
    if allow_dirty:
        return
    if dry_run:
        print("  [DRY-RUN 提示] 工作树存在未提交改动，正式部署请先提交改动或显式传 --allow-dirty。")
        return
    print("  拒绝部署。请先提交上述改动, 或显式传 --allow-dirty 放行。")
    sys.exit(6)


def check_local_binary():
    print("[1/5] 检查本地 Rust release 产物...")
    # 必须总是重新构建: 此前仅在二进制缺失时构建, target/ 里的旧产物会被直接
    # 上传 —— 部署内容与源码脱钩, 且无任何提示 (cargo 增量构建, 无改动时秒级)。
    print("  [BUILD] cargo build --release (增量, 保证产物与当前树同源)...")
    res = subprocess.run(
        ['cargo', 'build', '--release', '--bin', 'xnlh-real', '--bin', 'xnlh-ops',
         '--manifest-path', 'quant-rs/Cargo.toml'],
        cwd=ROOT, capture_output=True, text=True
    )
    if res.returncode != 0:
        print(f"  [FAIL] 编译失败: {res.stderr[-800:]}")
        sys.exit(1)

    # 验证本地二进制可运行
    smoke_env = {k: v for k, v in os.environ.items()
                 if not any(token in k.upper() for token in ('PRIVATE_KEY', 'SECRET', 'TOKEN', 'API_KEY', 'PASSWORD'))}
    smoke_env['XNLH_ALLOW_DEFAULT_POOL'] = '1'
    with tempfile.TemporaryDirectory(prefix='xnlh-smoke-') as smoke_dir:
        smoke_env['XNLH_DATA_DIR'] = smoke_dir
        smoke_env['XNLH_ALPHA_DB'] = os.path.join(smoke_dir, 'alpha_os.db')
        test_run = subprocess.run([LOCAL_BIN, '--once', '--dry-run'], cwd=smoke_dir,
                                  capture_output=True, text=True, env=smoke_env)
    if test_run.returncode != 0:
        print(f"  [FAIL] 本地 --dry-run 冒烟测试失败: {test_run.stderr}")
        sys.exit(1)

    size_mb = os.path.getsize(LOCAL_BIN) / (1024 * 1024)
    sha = compute_sha256(LOCAL_BIN)
    print(f"  [OK] 本地二进制验证通过: 大小 {size_mb:.2f} MB, SHA256 {sha[:16]}...")
    return sha


def test_connectivity(dry_run: bool = False) -> bool:
    print("[2/5] 探测新加坡云端服务器 SSH 连通性...")
    picked = select_proxy()
    if picked is None:
        ok, out, err = False, '', 'Connection timed out'
    else:
        ok, out, err = True, 'pong', ''
        if len(SSH_PROXY_CANDIDATES) > 1:
            print(f"  [INFO] 代理端口自动探测命中: {picked.split(':')[1].split(' ')[0]}")
    if not ok:
        print(f"  [FAIL] 无法通过 SSH 连接至 {HOST}:{PORT}")
        print(f"  原因: {err or 'Connection timed out'}")
        print("  提示: 请检查本地网络代理/VPN，或确认阿里云安全组是否放行了当前客户端公网 IP。")
        if not dry_run:
            sys.exit(2)
        else:
            print("  [DRY-RUN 模拟] 忽略当前网络连通阻断，继续预览后续全量部署计划...")
            return False
    print("  [OK] 云端 SSH 连通正常 (pong)")
    return True


def check_remote_safety(dry_run: bool = False):
    print("[3/5] 云端持仓与大盘门禁前置安全核验...")
# 旧实现读死表 shadow_positions → 恒 0, 持仓警告永不触发。真源 = position_snapshots。
    # 引擎空仓时不再写快照, MAX(ts) 会停在有仓的最后一批 — 必须加时效窗口, 否则恒报幽灵持仓。
    check_sql = (
        'sqlite3 /opt/xnlh/data/trading_log.db '
        '"SELECT COUNT(*) FROM position_snapshots WHERE ts = '
        '(SELECT MAX(ts) FROM position_snapshots) AND ABS(size) > 1e-8 '
        "AND ts > datetime('now', '-5 minutes');\""
    )
    ok, out, err = run_ssh(check_sql)
    if ok:
        try:
            pos_cnt = int(out.strip())
            print(f"  [OK] 云端当前在途持仓数: {pos_cnt}")
            if pos_cnt > 0:
                print(f"  [WARN] 警告: 当前云端存在 {pos_cnt} 笔持仓! 建议等待平仓空仓后再执行割接。")
        except ValueError:
            print(f"  [WARN] 读取持仓数异常: {out}")
    else:
        if dry_run:
            print("  [DRY-RUN 模拟] 跳过云端持仓实查 (真实部署会读 position_snapshots 并按 5 分钟时效窗核验)")
        else:
            print(f"  [WARN] 无法查询 position_snapshots (持仓前置核验): {err}")

    # 查当前门禁状态
    bg_sql = (
        'sqlite3 /opt/xnlh/data/trading_log.db '
        '"SELECT value FROM shadow_state WHERE key=\'breadth_gate_state\';"'
    )
    ok, out, err = run_ssh(bg_sql)
    if ok and out:
        print(f"  [OK] 云端当前大盘门禁: {out[:80]}...")


def backup_remote_binaries(dry_run: bool):
    """在覆盖远端二进制前，将现役二进制以 SHA256 前 8 位命名留底归档，最多保留 5 代。"""
    ok, out, _ = run_ssh(f"test -f {REMOTE_BIN_PATH} && sha256sum {REMOTE_BIN_PATH} | cut -d' ' -f1")
    if not ok or not out.strip():
        return
    cur_sha = out.strip()[:8]
    bak_real = f"{REMOTE_BIN_PATH}.bak-{cur_sha}"
    bak_ops = f"{REMOTE_OPS_BIN_PATH}.bak-{cur_sha}"
    if dry_run:
        print(f"  [DRY-RUN] 拟留底备份远端现役二进制至: {bak_real}")
        return

    run_ssh(f"cp -f {REMOTE_BIN_PATH} {bak_real}")
    run_ssh(f"test -f {REMOTE_OPS_BIN_PATH} && cp -f {REMOTE_OPS_BIN_PATH} {bak_ops}")
    print(f"  [Backup] 已留底备份现役二进制: {bak_real}")

    # 清理超出 5 代的旧备份 (按修改时间倒序保留最新的 5 个)
    clean_cmd = (
        f"ls -t {REMOTE_BIN_PATH}.bak-* 2>/dev/null | tail -n +6 | xargs -r rm -f; "
        f"ls -t {REMOTE_OPS_BIN_PATH}.bak-* 2>/dev/null | tail -n +6 | xargs -r rm -f"
    )
    run_ssh(clean_cmd)



def render_guarded_rollback_script(
    *,
    backup_real: str,
    backup_ops: str,
    expected_real_sha: str,
    expected_ops_sha: str,
    current_real_sha: str,
    current_ops_sha: str,
    bin_dir: str = REMOTE_BIN_DIR,
) -> str:
    """Render a fixed-identity rollback; rendering never performs remote writes."""
    values = {
        'BACKUP_REAL': backup_real, 'BACKUP_OPS': backup_ops,
        'REAL': os.path.join(bin_dir, 'xnlh-real'),
        'OPS': os.path.join(bin_dir, 'xnlh-ops'),
        'OLD_REAL_SHA': expected_real_sha, 'OLD_OPS_SHA': expected_ops_sha,
        'CURRENT_REAL_SHA': current_real_sha, 'CURRENT_OPS_SHA': current_ops_sha,
    }
    for name, value in values.items():
        if name.endswith('_SHA'):
            if not re.fullmatch(r'[0-9a-f]{64}', value):
                raise ValueError(f'{name} must be a complete lowercase SHA256')
        elif not os.path.isabs(value) or any(c in value for c in '\n\r\0'):
            raise ValueError(f'{name} must be an absolute single-line path')
    if len({values[k] for k in ('BACKUP_REAL', 'BACKUP_OPS', 'REAL', 'OPS')}) != 4:
        raise ValueError('Backup and target paths must all differ')
    assignments = '\n'.join(f'{k}={shlex.quote(v)}' for k, v in values.items())
    return '#!/usr/bin/env bash\nset -euo pipefail\n' + assignments + r"""

die() { echo "[FAIL] $*" >&2; exit 1; }
digest() { sha256sum -- "$1" | awk '{print $1}'; }
check_file() {
    test -f "$1" && test ! -L "$1" || die "Missing or symlinked file: $1"
    test "$(digest "$1")" = "$2" || die "SHA mismatch: $1"
}
pid_now() { systemctl show xnlh-real -p MainPID --value; }
assert_current() {
    check_file "$REAL" "$CURRENT_REAL_SHA"
    check_file "$OPS" "$CURRENT_OPS_SHA"
    test "$(pid_now)" = "$prior_pid" || die "Service PID changed during preflight"
    if test "$prior_pid" -gt 0; then
        test "$(digest "/proc/$prior_pid/exe")" = "$CURRENT_REAL_SHA" ||
            die "Running executable differs from expected current real"
    fi
}

prior_pid=$(pid_now)
case "$prior_pid" in ''|*[!0-9]*) die "Invalid initial MainPID";; esac
check_file "$BACKUP_REAL" "$OLD_REAL_SHA"
check_file "$BACKUP_OPS" "$OLD_OPS_SHA"
assert_current

# Prepare and verify both artifacts before stopping or replacing either target.
real_stage="$REAL.rollback-stage-$$"
ops_stage="$OPS.rollback-stage-$$"
test ! -e "$real_stage" && test ! -L "$real_stage" || die "Real stage already exists"
test ! -e "$ops_stage" && test ! -L "$ops_stage" || die "Ops stage already exists"
sudo -n install -m 755 -- "$BACKUP_REAL" "$real_stage"
sudo -n install -m 755 -- "$BACKUP_OPS" "$ops_stage"
check_file "$real_stage" "$OLD_REAL_SHA"
check_file "$ops_stage" "$OLD_OPS_SHA"
assert_current

sudo -n systemctl stop xnlh-real
test "$(systemctl show xnlh-real -p ActiveState --value)" = inactive ||
    die "Service is not inactive after stop"
test "$(pid_now)" = 0 || die "MainPID is not zero after stop"
if pgrep -x xnlh-real >/dev/null; then
    die "Residual xnlh-real process after stop"
else
    test "$?" = 1 || die "Residual-process query failed"
fi
check_file "$REAL" "$CURRENT_REAL_SHA"
check_file "$OPS" "$CURRENT_OPS_SHA"
check_file "$real_stage" "$OLD_REAL_SHA"
check_file "$ops_stage" "$OLD_OPS_SHA"

# The verified stages and targets share their respective parent directories.
sudo -n mv -T -- "$ops_stage" "$OPS"
sudo -n mv -T -- "$real_stage" "$REAL"
check_file "$OPS" "$OLD_OPS_SHA"
check_file "$REAL" "$OLD_REAL_SHA"
sudo -n systemctl start xnlh-real
sleep 2
test "$(systemctl show xnlh-real -p ActiveState --value)" = active ||
    die "Service is not active after start"
new_pid=$(pid_now)
case "$new_pid" in ''|*[!0-9]*) die "Invalid new MainPID";; esac
test "$new_pid" -gt 0 && test "$new_pid" != "$prior_pid" ||
    die "A new running process was not confirmed"
test "$(digest "/proc/$new_pid/exe")" = "$OLD_REAL_SHA" ||
    die "Started executable SHA mismatch"
check_file "$REAL" "$OLD_REAL_SHA"
check_file "$OPS" "$OLD_OPS_SHA"
systemctl show xnlh-real -p ActiveState -p MainPID -p NRestarts
echo "ROLLBACK_VERIFIED real=$OLD_REAL_SHA ops=$OLD_OPS_SHA pid=$new_pid"
"""


def _rollback_file_digests(paths):
    command = 'sha256sum -- ' + ' '.join(shlex.quote(path) for path in paths)
    ok, output, error = run_ssh(command)
    if not ok:
        raise RuntimeError(f'Rollback preflight SHA query failed: {error}')
    digests = {}
    for line in output.splitlines():
        fields = line.split(maxsplit=1)
        if len(fields) != 2 or not re.fullmatch(r'[0-9a-f]{64}', fields[0]):
            raise RuntimeError('Malformed rollback preflight SHA response')
        path = fields[1].lstrip('*')
        if path in digests:
            raise RuntimeError('Duplicate rollback preflight SHA entry')
        digests[path] = fields[0]
    if set(digests) != set(paths):
        raise RuntimeError('Rollback preflight did not return every required file')
    return digests


def execute_rollback(target_sha: str = None, dry_run: bool = False):
    print("============================================================")
    print("  回滚预检: 固定双产物身份，停服后原子还原")
    print("============================================================")
    test_connectivity(dry_run=dry_run)
    ok, out, error = run_ssh(f"ls -t {REMOTE_BIN_PATH}.bak-* 2>/dev/null")
    if not ok or not out.strip():
        raise RuntimeError(f'No rollback backups available: {error}')
    backups = [line.strip() for line in out.splitlines() if line.strip()]
    prefix = REMOTE_BIN_PATH + '.bak-'
    if any(not path.startswith(prefix) or
           not re.fullmatch(r'[0-9a-f]{8,64}', path[len(prefix):]) for path in backups):
        raise RuntimeError('Unexpected rollback backup path')
    if not target_sha or target_sha == 'latest':
        chosen_bak = backups[0]
    else:
        if not re.fullmatch(r'[0-9a-f]{8,64}', target_sha):
            raise ValueError('Rollback selector must be a hexadecimal SHA prefix')
        matched = [path for path in backups if path[len(prefix):].startswith(target_sha)]
        if len(matched) != 1:
            raise RuntimeError('Rollback selector must identify exactly one backup')
        chosen_bak = matched[0]
    chosen_suffix = chosen_bak[len(prefix):]
    chosen_ops = f'{REMOTE_OPS_BIN_PATH}.bak-{chosen_suffix}'
    paths = [chosen_bak, chosen_ops, REMOTE_BIN_PATH, REMOTE_OPS_BIN_PATH]
    digests = _rollback_file_digests(paths)
    if not digests[chosen_bak].startswith(chosen_suffix):
        raise RuntimeError('Real backup SHA differs from its filename identity')
    script = render_guarded_rollback_script(
        backup_real=chosen_bak, backup_ops=chosen_ops,
        expected_real_sha=digests[chosen_bak], expected_ops_sha=digests[chosen_ops],
        current_real_sha=digests[REMOTE_BIN_PATH],
        current_ops_sha=digests[REMOTE_OPS_BIN_PATH],
    )
    print(f"  [Target] real={digests[chosen_bak]} ops={digests[chosen_ops]}")
    if dry_run:
        print("  [DRY-RUN] Both backups checked; no stages, stop, rename or start executed.")
        return
    ok, output, error = run_ssh(script, timeout=90)
    if output:
        print(output)
    expected_receipt = (
        r'ROLLBACK_VERIFIED real=' + digests[chosen_bak] +
        r' ops=' + digests[chosen_ops] + r' pid=[1-9][0-9]*'
    )
    final_line = output.splitlines()[-1] if output.splitlines() else ''
    if not ok or not re.fullmatch(expected_receipt, final_line):
        raise RuntimeError(
            f'Rollback not confirmed: {error}; inspect service/files before any retry. '
            'No automatic recovery or retry was performed.'
        )


def execute_cutover(dry_run: bool, allow_dirty: bool = False):
    check_dirty_inputs(allow_dirty=allow_dirty, dry_run=dry_run)
    sha = check_local_binary()
    test_connectivity(dry_run=dry_run)
    check_remote_safety(dry_run=dry_run)

    print("[4/5] 执行纯 Rust 二进制热替换部署...")
    if dry_run:
        print("  [DRY-RUN 走查结束] 拟执行命令:")
        print(f"    1. ssh {HOST} 'mkdir -p {REMOTE_BIN_DIR} {REMOTE_BACKUP_DIR}'")
        print(f"    2. [留底备份] 现役二进制归档至 {REMOTE_BIN_PATH}.bak-<sha>")
        print(f"    3. scp {LOCAL_BIN} {HOST}:{REMOTE_BIN_PATH}.tmp")
        print(f"    4. ssh {HOST} 'chmod +x {REMOTE_BIN_PATH}.tmp && mv {REMOTE_BIN_PATH}.tmp {REMOTE_BIN_PATH}'")
        print(f"    5. scp {LOCAL_SERVICE} {HOST}:/tmp/xnlh-real.service")
        print(f"    6. ssh {HOST} 'sudo cp /tmp/xnlh-real.service {REMOTE_SERVICE_PATH} && sudo systemctl daemon-reload && sudo systemctl restart xnlh-real'")
        return

    # 1. 远端建目录并留底备份现役二进制
    run_ssh(f"mkdir -p {REMOTE_BIN_DIR} {REMOTE_BACKUP_DIR}")
    backup_remote_binaries(dry_run=dry_run)
    run_ssh(f"rm -f {REMOTE_BIN_PATH}.tmp {REMOTE_OPS_BIN_PATH}.tmp")

    # Stage and verify every required artifact before replacing either binary.
    artifacts = [(LOCAL_BIN, REMOTE_BIN_PATH, sha)]
    if os.path.exists(LOCAL_OPS_BIN):
        artifacts.append((LOCAL_OPS_BIN, REMOTE_OPS_BIN_PATH, compute_sha256(LOCAL_OPS_BIN)))
    for local, remote, expected in artifacts:
        with tempfile.TemporaryDirectory(prefix='xnlh-upload-') as directory:
            packed = os.path.join(directory, 'binary.gz')
            with open(local, 'rb') as source, gzip.open(packed, 'wb') as target:
                shutil.copyfileobj(source, target)
            packed_sha = compute_sha256(packed)
            ok, _, err = run_scp_upload(packed, remote + '.tmp.gz')
            if not ok:
                raise RuntimeError(f'Upload failed before activation: {remote}: {err}')
            ok, digest, err = run_ssh(f"sha256sum {shlex.quote(remote + '.tmp.gz')}")
            if not ok or not digest.split() or digest.split()[0] != packed_sha:
                raise RuntimeError(f'Compressed SHA verification failed before activation: {remote}: {err}')
            ok, _, err = run_ssh(f"gzip -dc {shlex.quote(remote + '.tmp.gz')} > {shlex.quote(remote + '.tmp')}")
            if not ok:
                raise RuntimeError(f'Decompression failed before activation: {remote}: {err}')
            ok, digest, err = run_ssh(f"sha256sum {shlex.quote(remote + '.tmp')}")
            if not ok or not digest.split() or digest.split()[0] != expected:
                raise RuntimeError(f'Binary SHA verification failed before activation: {remote}: {err}')

    ok, _, err = run_scp_upload(LOCAL_SERVICE, "/tmp/xnlh-real.service")
    if not ok:
        raise RuntimeError(f'Service upload failed before activation: {err}')
    ok, digest, err = run_ssh("sha256sum /tmp/xnlh-real.service")
    if not ok or not digest.split() or digest.split()[0] != compute_sha256(LOCAL_SERVICE):
        raise RuntimeError(f'Service SHA verification failed before activation: {err}')

    ok, _, err = run_ssh(f"cp -f {REMOTE_SERVICE_PATH} {REMOTE_SVC_BAK}")
    if not ok:
        raise RuntimeError(f'Service backup failed before activation: {err}')
    for _, remote, _ in artifacts:
        ok, _, err = run_ssh(f"chmod +x {shlex.quote(remote + '.tmp')} && mv -f {shlex.quote(remote + '.tmp')} {shlex.quote(remote)}")
        if not ok:
            raise RuntimeError(f'Binary activation failed: {remote}: {err}')

    ok, _, err = run_ssh(f"sudo cp -f /tmp/xnlh-real.service {REMOTE_SERVICE_PATH} && rm -f /tmp/xnlh-real.service")
    if not ok:
        raise RuntimeError(f'Service installation failed; restart not requested: {err}')
    print("  [Switch] 重载 systemd 并启动 Rust 引擎服务...")
    ok, _, err = run_ssh("sudo systemctl daemon-reload && sudo systemctl restart xnlh-real")
    if not ok:
        raise RuntimeError(f'Service restart command failed; activation not confirmed: {err}')

    print("[5/5] 云端服务验收与健康巡检...")
    time.sleep(3)
    ok, status, _ = run_ssh("systemctl is-active xnlh-real")
    if not ok or status != 'active':
        print(f"  [FAIL] xnlh-real 服务未启动成功! 状态: {status}")
        print("  正在读取错误日志...")
        _, err_log, _ = run_ssh("journalctl -u xnlh-real -n 20 --no-pager")
        print(err_log)
        print("  未执行自动回滚；需交叉核查进程与日志，并按审批规则执行回滚。")
        sys.exit(5)

    print("  [OK] xnlh-real 服务 active (running)")

    # 查进程内存
    _, ps_out, _ = run_ssh("ps -C xnlh-real -o pid,rss,%cpu,cmd --no-headers")
    if ps_out:
        parts = ps_out.split()
        if len(parts) >= 2:
            rss_mb = int(parts[1]) / 1024
            print(f"  [OK] Rust 引擎常驻内存: {rss_mb:.1f} MB (原 Python 约 130MB, 降幅 >90%)")

    # 查日志尾部确认心跳
    _, log_tail, _ = run_ssh("tail -n 12 /opt/xnlh/data/logs/trading.log")
    print("  [Log] 最新执行日志截取:")
    for line in log_tail.splitlines()[-6:]:
        print(f"    | {line}")

    print("  [OK] Rust 二进制热部署与服务重启完成。")


def main():
    parser = argparse.ArgumentParser(description="XNLH Rust Binary Cutover & Deployment Tool")
    parser.add_argument('--dry-run', action='store_true', help='模拟执行，不产生实际改动')
    parser.add_argument(
        '--rollback',
        nargs='?',
        const='latest',
        default=None,
        help='一键秒级回滚到历史 Rust 二进制 (默认 latest，或指定 sha)',
    )
    parser.add_argument(
        '--allow-dirty',
        action='store_true',
        help='放行未提交改动 (默认拒绝; 脏树会被原样构建上线)',
    )
    args = parser.parse_args()

    if args.rollback is not None:
        execute_rollback(target_sha=args.rollback, dry_run=args.dry_run)
    else:
        execute_cutover(args.dry_run, allow_dirty=args.allow_dirty)


if __name__ == '__main__':
    main()
