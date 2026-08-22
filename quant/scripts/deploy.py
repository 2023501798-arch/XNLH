"""
Deploy — 本地→云端 一键部署 (Phase 4, 固化 SYSTEM_MANUAL §11 流程)
==================================================================
用法:
  python scripts/deploy.py --dry-run          # 只打印计划
  python scripts/deploy.py                    # 上传→服务器DB迁移(含备份)→MD5校验→清缓存→重启
  python scripts/deploy.py --skip-migrate     # 服务器时间戳已迁移过则跳过该步

前提: ~/.ssh/xnlh-new 私钥; 目标 ubuntu@43.160.193.84
⚠ 时序: 重启会中断轮询数秒, 避开 14:00-16:00 UTC 入场窗执行。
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
# ⚠ 依赖闭环: engine → state.py + exit_rules.py; risk → exit_rules.py
#    必须同批上传, 缺一服务器重启即 ImportError
FILES = [
    ('quant/trading/engine.py',          'quant/trading/'),
    ('quant/trading/signal_builder.py',  'quant/trading/'),
    ('quant/trading/state.py',           'quant/trading/'),
    ('quant/trading/exit_rules.py',      'quant/trading/'),
    ('quant/trading/risk.py',            'quant/trading/'),
    ('quant/trading/models.py',          'quant/trading/'),
    ('quant/trading/order_manager.py',   'quant/trading/'),
    ('quant/trading/strategy_config.py', 'quant/trading/'),
    ('quant/run_real.py',                'quant/'),
    ('quant/data/master_fetch.py',       'quant/data/'),
    ('quant/data/market_store.py',       'quant/data/'),
    ('quant/scripts/_server_migrate.py', 'quant/data/'),
    ('quant/dashboard/app.py',           'quant/dashboard/'),
]

SERVICES = ['xnlh-real', 'xnlh-dashboard']


def sh(cmd):
    print('  $', cmd[:160])
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print('  !! FAILED:', (r.stderr or r.stdout)[:300])
        return False
    out = (r.stdout or '').strip()
    if out:
        print('   ', out[:200])
    return True


def ssh(cmd_remote):
    return sh(f'ssh -i "{KEY}" -o BatchMode=yes {HOST} "{cmd_remote}"')


def md5sum(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--skip-migrate', action='store_true',
                    help='服务器 alpha_os.db 时间戳已迁移过则跳过')
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # scripts->quant->XNLH

    print('=== XNLH Deploy Plan ===')
    plan = []
    for local, remote_dir in FILES:
        lp = os.path.join(root, local.replace('/', os.sep))
        if not os.path.exists(lp):
            print(f'  [MISSING] {local}')
            return 1
        plan.append((lp, local, remote_dir))
        print(f'  upload {local} -> {REMOTE_ROOT}/{remote_dir}')
    if not args.skip_migrate:
        print('  server: backup alpha_os.db -> alpha_os_db_pre_tsfix_server.db')
        print('  server: run _server_migrate.py (T->space ts migration)')
    print(f'  server: rm __pycache__, restart {" + ".join(SERVICES)}')
    print('  verify: MD5 x' + str(len(plan)))

    if args.dry_run:
        print('(dry-run, 未执行)')
        return 0

    ok = True
    for lp, local, remote_dir in plan:
        ok &= sh(f'scp -i "{KEY}" -o BatchMode=yes "{lp}" {HOST}:{REMOTE_ROOT}/{remote_dir}')
    # P# 修复 (2026-08-22 回炉): 任一 scp 失败立即中止返回 1 — 不带残缺文件集执行迁移/重启
    if not ok:
        print('!! 存在 scp 上传失败 — 中止: 不执行迁移/重启 (fail-closed)')
        return 1

    if not args.skip_migrate:
        mig_local = os.path.join(root, 'quant', 'scripts', '_server_migrate.py')
        ok &= sh(f'scp -i "{KEY}" -o BatchMode=yes "{mig_local}" {HOST}:{REMOTE_ROOT}/quant/data/')
        # P# 修复 (2026-08-22 回炉): 迁移脚本上传失败同样中止, 不在远端旧文件上跑迁移
        if not ok:
            print('!! _server_migrate.py 上传失败 — 中止: 不执行迁移/重启')
            return 1
        ok &= ssh(f'cd {REMOTE_ROOT}/quant/data && python3 _server_migrate.py')
        # P# 修复 (2026-08-22 验收): 远端迁移失败必须中止 — 半迁移库上 ORDER BY ts
        # 会取错最新 bar, 带病重启等于让实盘在脏数据上跑
        if not ok:
            print('!! 服务器端迁移失败 — 中止: 不重启服务 (fail-closed)')
            return 1

    # P# 修复 (2026-08-22 验收): MD5 前置到重启之前 — 先确认文件集完整一致,
    # 才允许重启; 旧顺序"先重启后校验"把不一致变成线上事故。
    print('=== MD5 校验 ===')
    for lp, local, remote_dir in plan:
        lm = md5sum(lp)
        remote_path = f'{REMOTE_ROOT}/{remote_dir}{os.path.basename(local)}'
        r = subprocess.run(
            f'ssh -i "{KEY}" -o BatchMode=yes {HOST} "md5sum {remote_path}"',
            shell=True, capture_output=True, text=True)
        remote_hash = (r.stdout.split() or ['?'])[0]
        match = 'OK' if remote_hash == lm else 'MISMATCH'
        print(f'  [{match}] {local}')
        if match != 'OK':
            print('!! MD5 MISMATCH — 中止: 不重启服务 (fail-closed)')
            return 1

    ok &= ssh(f'rm -rf {REMOTE_ROOT}/quant/trading/__pycache__ {REMOTE_ROOT}/quant/data/__pycache__')
    ok &= ssh('sudo systemctl restart ' + ' '.join(SERVICES))

    # 冒烟: 引擎起来后 equity 循环应在 2 分钟内刷新 (人工确认日志亦可)
    print('=== 完成 ===')
    print('RESULT:', 'SUCCESS' if ok else 'FAILED — 检查上方 !! 行')
    print('建议: tail -f /opt/xnlh/data/logs/trading.log 观察 1-2 个周期')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
