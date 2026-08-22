"""
Deploy — 本地→云端 一键部署 (Phase 4, 固化 SYSTEM_MANUAL §11 流程)
==================================================================
用法:
  python scripts/deploy.py --dry-run          # 只打印计划
  python scripts/deploy.py                    # 上传→服务器DB迁移(含备份)→MD5校验→清缓存→重启
  python scripts/deploy.py --skip-migrate     # 服务器时间戳已迁移过则跳过该步
  python scripts/deploy.py --full --dry-run   # 清空重建预览 (2026-08-22 立项)
  python scripts/deploy.py --full             # ⚠ 停服→清空远端 quant/+data→全量上传
                                              #   (引擎批+universe批+pool_bridge+模板
                                              #    +alpha_os/stock_perp/universe 三库)
                                              #   →MD5→装cron(周二12:00UTC eval-only)→重启
                                              # 保留 /opt/xnlh/.env; 不上传本地 trading_log.db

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

# --full 追加: universe 生产管线 + 桥接 + 面板模板 + 门禁 (2026-08-22 立项)
FULL_EXTRA_FILES = [
    ('quant/trading/pool_bridge.py',       'quant/trading/'),
    ('quant/universe/run_daily.py',        'quant/universe/'),
    ('quant/universe/registry.py',         'quant/universe/'),
    ('quant/universe/asset_score_v2.py',   'quant/universe/'),
    ('quant/universe/quality_scorer.py',   'quant/universe/'),
    ('quant/universe/rolling_backtest.py', 'quant/universe/'),
    ('quant/universe/rolling_engine.py',   'quant/universe/'),
    ('quant/universe/context_features.py', 'quant/universe/'),
    ('quant/universe/momentum_selector.py','quant/universe/'),
    ('quant/universe/config.py',           'quant/universe/'),
    ('quant/universe/db.py',               'quant/universe/'),
    ('quant/universe/models.py',           'quant/universe/'),
    ('quant/universe/report.py',           'quant/universe/'),
    ('quant/dashboard/templates/terminal_v6.html', 'quant/dashboard/templates/'),
    ('quant/scripts/code_check.py',        'quant/scripts/'),
]
# --full 数据上传 (本地为权威源; trading_log.db 明确不上传 — 引擎自建全新账本)
FULL_DATA_UPLOADS = [
    ('quant/data/alpha_os.db',            'data/'),
    ('quant/data/stock_perp.db',          'quant/data/'),
    ('quant/universe/universe.db',        'quant/universe/'),
]
CRON_EVAL_ONLY = ('0 12 * * 2 cd /opt/xnlh && /opt/xnlh/.venv/bin/python '
                  '-m quant.universe.run_daily --eval-only '
                  '>> /opt/xnlh/data/logs/universe.log 2>&1')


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
    ap.add_argument('--full', action='store_true',
                    help='清空重建模式: 停服清空远端, 全量上传含选股侧与数据库, 装cron')
    args = ap.parse_args()
    if args.full:
        args.skip_migrate = True  # 本地 alpha_os 已是规范格式, 全新库无需迁移

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # scripts->quant->XNLH

    print('=== XNLH Deploy Plan ===' + ('  [FULL 清空重建]' if args.full else ''))
    file_list = list(FILES)
    if args.full:
        file_list += FULL_EXTRA_FILES + FULL_DATA_UPLOADS
    plan = []
    for local, remote_dir in file_list:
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
    if args.full:
        print('  [--full] 停止服务...')
        if not ssh('sudo systemctl stop ' + ' '.join(SERVICES)):
            print('!! 停服失败 — 中止清空')
            return 1
        print('  [--full] 清空远端 quant/ 与 data/ (保留 /opt/xnlh/.env)...')
        if not ssh('rm -rf /opt/xnlh/quant /opt/xnlh/data && mkdir -p '
                   '/opt/xnlh/quant/trading /opt/xnlh/quant/data '
                   '/opt/xnlh/quant/universe /opt/xnlh/quant/scripts '
                   '/opt/xnlh/quant/dashboard/templates /opt/xnlh/data/logs'):
            print('!! 远端清空失败 — 中止')
            return 1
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

    if args.full:
        _cron_sh = ("(crontab -l 2>/dev/null | grep -vF 'run_daily --eval-only'; "
                    "echo '" + CRON_EVAL_ONLY + "') | crontab -")
        ok &= ssh(_cron_sh)
        print('  [--full] cron 已安装: 每周二 12:00 UTC eval-only')

    ok &= ssh('sudo systemctl restart ' + ' '.join(SERVICES))

    # 冒烟: 引擎起来后 equity 循环应在 2 分钟内刷新 (人工确认日志亦可)
    print('=== 完成 ===')
    print('RESULT:', 'SUCCESS' if ok else 'FAILED — 检查上方 !! 行')
    print('建议: tail -f /opt/xnlh/data/logs/trading.log 观察 1-2 个周期')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
