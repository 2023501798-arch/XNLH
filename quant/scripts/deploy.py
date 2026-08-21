"""
Deploy — 本地→云端 一键部署 (Phase 4, 固化 SYSTEM_MANUAL §11 流程)
==================================================================
用法:
  python scripts/deploy.py --dry-run      # 只打印计划
  python scripts/deploy.py                # 执行: 上传→服务器DB迁移→清缓存→重启→MD5校验

前提: ~/.ssh/xnlh-new 私钥; 目标 ubuntu@43.160.193.84
"""
import argparse
import hashlib
import subprocess
import sys
import os

HOST = 'ubuntu@43.160.193.84'
KEY = os.path.expanduser('~/.ssh/xnlh-new')
REMOTE_ROOT = '/opt/xnlh'

# (本地路径, 远程目录) — 实盘引擎相关文件; 新增部署文件在此登记
FILES = [
    ('quant/trading/engine.py',          'quant/trading/'),
    ('quant/trading/signal_builder.py',  'quant/trading/'),
    ('quant/run_real.py',                'quant/'),
    ('quant/data/master_fetch.py',       'quant/data/'),
    ('quant/data/market_store.py',       'quant/data/'),
    ('quant/dashboard/app.py',           'quant/dashboard/'),
]

MIGRATE_SNIPPET = (
    "import sqlite3;"
    "c=sqlite3.connect('/opt/xnlh/data/alpha_os.db');"
    "c.execute("DELETE FROM ohlcv_1h WHERE ts LIKE '%T%' AND EXISTS ""
    "(SELECT 1 FROM ohlcv_1h o2 WHERE o2.ts = replace(ohlcv_1h.ts,'T',' ') AND o2.symbol=ohlcv_1h.symbol));"
    "c.execute("UPDATE ohlcv_1h SET ts=replace(ts,'T',' ') WHERE ts LIKE '%T%'");"
    "c.commit(); c.close(); print('server ts migration done')"
)


def sh(cmd):
    print('  $', cmd)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print('  !! FAILED:', r.stderr[:300])
        return False
    if r.stdout.strip():
        print('  ', r.stdout.strip()[:200])
    return True


def md5_local(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--skip-migrate', action='store_true',
                    help='服务器 alpha_os.db 时间戳迁移已做过则跳过')
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print('=== XNLH Deploy Plan ===')
    for local, remote_dir in FILES:
        lp = os.path.join(root, local.replace('/', os.sep))
        if not os.path.exists(lp):
            print(f'  [MISSING] {local}')
            return 1
        print(f'  upload {local} -> {remote_dir}')

    if args.dry_run:
        print('(dry-run, 未执行)')
        return 0

    base = ['ssh', '-i', KEY, '-o', 'BatchMode=yes', HOST]
    ok = True
    for local, remote_dir in FILES:
        lp = os.path.join(root, local.replace('/', os.sep))
        ok &= sh(f'scp -i "{KEY}" -o BatchMode=yes "{lp}" {HOST}:{REMOTE_ROOT}/{remote_dir}')
    if not args.skip_migrate:
        ok &= sh(' '.join(base) + f' "python3 -c \"{MIGRATE_SNIPPET}\""')
    ok &= sh(' '.join(base) + ' "rm -rf /opt/xnlh/quant/trading/__pycache__"')
    ok &= sh(' '.join(base) + ' "sudo systemctl restart xnlh-real xnlh-dashboard"')

    print('=== MD5 校验 ===')
    for local, remote_dir in FILES:
        lm = md5_local(os.path.join(root, local.replace('/', os.sep)))
        rm = subprocess.run(
            ' '.join(base) + f' "md5sum {REMOTE_ROOT}/{remote_dir}{os.path.basename(local)}"',
            shell=True, capture_output=True, text=True).stdout.split()[0]             if subprocess.run('true').returncode == 0 else '?'
        status = 'OK' if rm == lm else 'MISMATCH'
        print(f'  [{status}] {local} {lm[:8]} vs {str(rm)[:8]}')
        ok &= (status == 'OK')

    print('RESULT:', 'SUCCESS' if ok else 'FAILED (见上方 !! 行)')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
