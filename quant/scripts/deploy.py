"""
Deploy — 本地→云端 一键部署 (Phase 4, 固化 SYSTEM_MANUAL §11 流程)
==================================================================
用法:
  python scripts/deploy.py --dry-run          # 只打印计划
  python scripts/deploy.py                    # 上传→服务器DB迁移(含备份)→MD5校验→清缓存→重启
  python scripts/deploy.py --skip-migrate     # 服务器时间戳已迁移过则跳过该步
  python scripts/deploy.py --full --dry-run   # 清空重建预览 (2026-08-22 立项)
  python scripts/deploy.py --full             # ⚠ 停服→备份下行(trading_log+alpha_os)→清空远端
                                              #   quant/+data(保留 .env)→全量上传(引擎批+universe批
                                              #   +pool_bridge+模板+alpha_os/stock_perp/universe 三库)
                                              #   →MD5→新鲜度门槛(池内
                                              #   标的≤24h,不满足中止)→装cron(周二12:00UTC)→重启
                                              # 不上传本地 trading_log.db — 引擎自建全新账本,
                                              # 旧账本已先行 scp 下行备份到 backup/server-<ts>/

前提: ~/.ssh/xnlh-new 私钥; 目标 admin@8.219.7.110, 端口 2222
⚠ 时序: 重启会中断轮询数秒, 避开 14:00-16:00 UTC 入场窗执行。
"""
import argparse
import base64
import hashlib
import shlex
import subprocess
import sys
import os
from datetime import datetime, timezone

HOST = 'admin@8.219.7.110'
KEY = os.path.expanduser('~/.ssh/xnlh-new')
PORT = 2222
REMOTE_ROOT = '/opt/xnlh'
SSH_OPTS = f'-i "{KEY}" -o BatchMode=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=6 -p {PORT}'
# 2026-09-21: -O 强制旧版 SCP 协议 —— OpenSSH 9.x 默认 SFTP, 经 nc 代理链路
# 必断 ("Connection closed by UNKNOWN port 65535")。deploy_rust_binary.py 早已带 -O。
SCP_OPTS = f'-O -i "{KEY}" -o BatchMode=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=6 -P {PORT}'

# 2026-09-21: 代理端口随客户端重启在 7897/10808 之间变, 且实测出现过 10808 整段失效
# (ssh/scp 全断) 而 ssh_config 恰好指向它的场景 —— 手动部署全链路挂起。进 main 前实测
# 探测, 命中即把 ProxyCommand 注入 SSH/SCP 选项, 不再盲信 ssh_config。
_PROXY_CANDIDATES = [
    os.environ.get('XNLH_SSH_PROXY'),
    'nc -X 5 -x 127.0.0.1:7897 %h %p',
    'nc -X 5 -x 127.0.0.1:10808 %h %p',
]


def pick_proxy():
    global SSH_OPTS, SCP_OPTS
    for cand in _PROXY_CANDIDATES:
        if not cand:
            continue
        r = subprocess.run(
            f'ssh {SSH_OPTS} -o ProxyCommand="{cand}" -o ConnectTimeout=8 {HOST} "echo pong"',
            shell=True, capture_output=True, text=True)
        if r.returncode == 0 and 'pong' in (r.stdout or ''):
            SSH_OPTS += f' -o ProxyCommand="{cand}"'
            SCP_OPTS += f' -o ProxyCommand="{cand}"'
            print(f'  [proxy] SSH 代理探测命中: {cand}')
            return True
    print('!! SSH 代理候选 (7897/10808) 全部探测失败 — 中止')
    return False

# (本地路径, 远程目录) — 实盘引擎相关文件
# P0 (2026-08-24): trading/ 不再手工登记 — 手工清单曾漏 drawdown_monitor.py,
# 本地已修服务器永远旧版, 启动 AttributeError 被通用 except 吞掉还连带跳过杠杆设置。
# 改为运行时自动收编全部 quant/trading/*.py 与 quant/config/*.py, 新模块零登记零遗漏。
import glob as _glob
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _source_files(folder):
    return sorted(os.path.relpath(p, _ROOT).replace(os.sep, '/')
                  for p in _glob.glob(os.path.join(_ROOT, 'quant', folder, '*.py')))

_TRADING_GLOB = _source_files('trading')
_FACTORS_GLOB = _source_files('trading/factors')
_CONFIG_GLOB = _source_files('config')
_HL_GLOB = [p for p in _source_files('hl') if not p.endswith('/rotation_driver.py')]
# 2026-09-19: hl/ 的自动收编排除 rotation_driver.py — 该文件自述"离线候选池实验工具,
#   未接入生产调度"(T-49 已标记), 且它 import 的 quant/universe/hyperliquid_selector.py
#   是第一代选股器 (成交额+波动率双榜), 已被 asset_score_v2 取代、不在 universe 部署白名单。
#   被 glob 一并带上云端后形成悬空 import。此处排除, 云端副本已归档。
FILES = [(p, 'quant/trading/') for p in _TRADING_GLOB] + [(p, 'quant/trading/factors/') for p in _FACTORS_GLOB] + [(p, 'quant/config/') for p in _CONFIG_GLOB] + [(p, 'quant/hl/') for p in _HL_GLOB] + [
    ('contracts/manifest.json', 'contracts/'),
    ('contracts/instrument-execution.rules.json', 'contracts/'),
    ('contracts/instrument-universe.rules.json', 'contracts/'),
    ('contracts/instrument-universe.cases.json', 'contracts/'),
    ('contracts/strategy-profiles.rules.json', 'contracts/'),
    ('contracts/strategy-profiles.cases.json', 'contracts/'),
    ('contracts/asset-identity.rules.json', 'contracts/'),
    ('contracts/asset-identity.cases.json', 'contracts/'),
    ('contracts/market-calendar.rules.json', 'contracts/'),
    ('contracts/market-calendar.sessions.json', 'contracts/'),
    # T-OPS-18 (2026-10-06): run_real.py 已退役 — Python 实盘引擎入口, 生产由 Rust
    # xnlh-real 承担, 全仓 import 引用 = 0。已归档至 archive/legacy/run_real.py,
    # 不再随部署上云。防复活断言见 code_check.py。
    ('quant/data/market_store.py',       'quant/data/'),
    ('quant/data/hl_meta.json',          'quant/data/'),
    # 2026-09-21: 面板 (app.py:1100 `from data.market_calendar import MarketCalendar`) 与
    # audit_hl_liquidity.py 的真实依赖 —— 此前从未入清单, 云端副本长期无人维护 (漂移风险)
    ('quant/data/market_calendar.py',    'quant/data/'),
    ('quant/scripts/check_breadth.py',   'quant/scripts/'),
    ('quant/scripts/init_trading_db.py',  'quant/scripts/'),
    ('quant/scripts/backfill_hl_history.py', 'quant/scripts/'),
    ('quant/scripts/market_collector.py',       'quant/scripts/'),
    ('quant/dashboard/app.py',           'quant/dashboard/'),
    ('quant/dashboard/runtime_status.py', 'quant/dashboard/'),
    ('quant/dashboard/gunicorn.conf.py', 'quant/dashboard/'),
    # 2026-08-24: 面板模板进增量清单 — 此前只在 --full 的 FULL_EXTRA 里,
    # 增量部署改模板永不生效 (与 drawdown_monitor 漏文件同类静默部分部署)
    ('quant/dashboard/templates/terminal_v6.html', 'quant/dashboard/templates/'),
    # 2026-08-29: 面板解耦拆出的静态文件 (css/js), Flask 默认 static 目录伺服
    ('quant/dashboard/static/css/panel.css', 'quant/dashboard/static/css/'),
    ('quant/dashboard/static/js/panel.js',  'quant/dashboard/static/js/'),
    # 2026-09-15 (T-57): PWA 元数据纳入清单 — 此前从未部署, 云端副本长期漂移 (静默部分部署)
    ('quant/dashboard/static/manifest.json', 'quant/dashboard/static/'),
    ('quant/dashboard/static/img/wallpaper.jpg', 'quant/dashboard/static/img/'),
    # 2026-09-24 瘦身: wallpaper.mp4 (4.4MB) 云端已就绪，永久排除出发布打包
    ('quant/universe/config.py',         'quant/universe/'),
    ('quant/universe/asset_score_v2.py', 'quant/universe/'),
    ('quant/universe/rolling_backtest.py', 'quant/universe/'),
    ('quant/universe/rolling_engine.py', 'quant/universe/'),
    ('quant/universe/catalog_pipeline.py', 'quant/universe/'),
    ('quant/universe/run_daily.py',      'quant/universe/'),
    ('quant/universe/data_refresh.py',   'quant/universe/'),
    ('quant/universe/db.py',             'quant/universe/'),
    ('quant/universe/context_features.py', 'quant/universe/'),
    ('quant/universe/quality_scorer.py', 'quant/universe/'),
    ('quant/universe/registry.py',       'quant/universe/'),
    ('quant/universe/momentum_selector.py', 'quant/universe/'),  # registry 的现役导入依赖
    ('quant/universe/models.py',         'quant/universe/'),
    ('quant/universe/report.py',         'quant/universe/'),
    # 选股 rolling_engine 最小同源依赖 (排除纯回测研究脚本，彻底解除 core/ 上传)
    ('quant/backtest/__init__.py',       'quant/backtest/'),
    ('quant/backtest/engine.py',         'quant/backtest/'),
    ('quant/backtest/presets.py',        'quant/backtest/'),
    ('quant/backtest/strategy_profiles_generated.py', 'quant/backtest/'),
    ('quant/requirements.txt',           'quant/'),
]
FILES = sorted(set(FILES))
if any(path.endswith(('.db', '.env')) for path, _ in FILES):
    raise RuntimeError('Release manifest must not contain databases or credentials')

SERVICES = ['xnlh-real', 'xnlh-dashboard']

# --full 追加: universe 生产管线 + 桥接 + 面板模板 + 门禁 (2026-08-22 立项)
FULL_EXTRA_FILES = [
    ('quant/trading/pool_bridge.py',       'quant/trading/'),
    # backtest 包 (2026-08-23 部署实测补): universe 的 config→backtest.presets、
    # rolling_engine→SLTPEngine 依赖它, 此前清单从未包含 — universe 在服务器从未可运行
    ('quant/backtest/__init__.py',         'quant/backtest/'),
    ('quant/backtest/engine.py',           'quant/backtest/'),
    ('quant/backtest/presets.py',          'quant/backtest/'),
    ('quant/backtest/portfolio_engine.py', 'quant/backtest/'),
    ('quant/universe/catalog_pipeline.py', 'quant/universe/'),
    ('quant/universe/run_daily.py',        'quant/universe/'),
    ('quant/universe/data_refresh.py',     'quant/universe/'),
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
    ('quant/universe/report.py',         'quant/universe/'),
    ('quant/universe/universe.db',       'quant/universe/'),
    ('quant/dashboard/templates/terminal_v6.html', 'quant/dashboard/templates/'),
    ('quant/scripts/code_check.py',        'quant/scripts/'),
]
# --full 数据上传 (本地为权威源; 迁移日包含当前权威账本 trading_log.db)
FULL_DATA_UPLOADS = [
    # 2026-09-21: 本地库路径随数据迁移修正 (旧 quant/data/ 已无这些库);
    # stock_perp.db 已于分库时退役, 条目移除。
    ('data/trading_log.db',               'data/'),
    ('data/alpha_os.db',                  'data/'),
    ('quant/universe/universe.db',        'quant/universe/'),
]
# 2026-08-23 审计修复 (P1): ①env 前缀写法 'VAR=x cd ... && python' 只作用于
#   cd, 后面的 python 拿不到变量 — 改为 cd 后再前缀; ②去掉 --eval-only:
#   旧 cron 跳过 step1_scan, exchangeInfo 精度四件套与新上市标的永不更新,
# 2026-09-19 [DEC-20260919-03]: 选股链路 (数据管线+状态机+写池) 归属 Python
#   run_daily 全量调用; Rust rotate 撤出生产 cron (二进制保留, 仅供人工对照)。
#   ⚠ 勿改回 xnlh-ops rotate —— 其选池为纯排名制, 与 Python 绝对门槛制不等价,
#   会让负期望标的长期滞留生产池 (决策背景见 DECISIONS.md)。
CRON_SELECTION = ('15 12 * * 2 cd /opt/xnlh && '
                  '.venv/bin/python -m quant.universe.run_daily '
                  '>> /opt/xnlh/data/logs/universe.log 2>&1')
# 2026-09-18 (收敛): 实盘巡检心跳全面迁移至纯 Rust xnlh-ops heartbeat
# (heartbeat_real.py / _server_rotation_guard.py / _server_freshness_gate.py 均已退役删除:
#  心跳由 xnlh-ops heartbeat 承担; 池轮换由引擎整点热更新, 无需重启式守卫;
#  新鲜度断言并入 data_refresh / xnlh-ops doctor)
CRON_HEARTBEAT = ('*/5 * * * * cd /opt/xnlh && '
                  'XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/bin/xnlh-ops heartbeat '
                  '>> /opt/xnlh/data/logs/heartbeat.log 2>&1')
# 2026-09-18 (收敛): 每日盘前面包度门禁与全市场拉新全面迁移至纯 Rust xnlh-ops breadth
# 2026-09-22 错峰落地: 12:15 → 07:15 UTC (韩股 06:00 收盘后一小时, 采样点干净;
#   与周二 CRON_SELECTION 12:15 彻底错开, 解除同分钟双全宇宙刷新; 离美股时段 5h+ 缓冲)。
#   ⚠ 勿挪回 12:15 —— 会与周二 run_daily 同分钟争 alpha_os.db 写锁。
CRON_BREADTH_DAILY = ('15 7 * * * cd /opt/xnlh && '
                      'XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/bin/xnlh-ops breadth --refresh --write '
                      '>> /opt/xnlh/data/logs/breadth_gate.log 2>&1')
# 2026-09-21 审计补齐: 以下运维 cron 行此前仅存在于云端 crontab (人工安装),
# --full 重建会丢 — 现纳入本清单, 与云端逐字对齐 (来源: 云端 crontab -l 实测)。
CRON_DOCTOR = ('30 * * * * cd /opt/xnlh && '
               './bin/xnlh-ops doctor '
               '>> /opt/xnlh/data/logs/doctor.log 2>&1')
CRON_FILLS = ('0 13 * * * cd /opt/xnlh && '
              './bin/xnlh-ops fills --since-days 2 '
              '>> /opt/xnlh/data/logs/fills.log 2>&1')
CRON_REPORT = ('0 21 * * * cd /opt/xnlh && '
               './bin/xnlh-ops report --push '
               '>> /opt/xnlh/data/logs/report.log 2>&1')
CRON_SIGNALS = ('10 21 * * * cd /opt/xnlh && '
                'XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/bin/xnlh-ops signals --push '
                '>> /opt/xnlh/data/logs/signals.log 2>&1')
CRON_PREFLIGHT_AM = ('45 0 * * * cd /opt/xnlh && '
                     'XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops preflight --push '
                     '>> /opt/xnlh/data/logs/preflight.log 2>&1')
CRON_PREFLIGHT_PM = ('45 12 * * * cd /opt/xnlh && '
                     'XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops preflight --push '
                     '>> /opt/xnlh/data/logs/preflight.log 2>&1')
# 注: 两条 sqlite3 .backup 备份 cron (03:00/03:10) 含 $(date +\%a) 命令替换,
# 经 ssh 双引号透传有被本机 shell 提前展开的风险, 维持人工安装 (云端已在位)。
CRON_MANAGED = [CRON_SELECTION, CRON_BREADTH_DAILY, CRON_HEARTBEAT,
                CRON_DOCTOR, CRON_FILLS, CRON_REPORT, CRON_SIGNALS,
                CRON_PREFLIGHT_AM, CRON_PREFLIGHT_PM]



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
    return sh(f'ssh {SSH_OPTS} {HOST} "{cmd_remote}"')


# Existing units allow 90s to stop and 90s to start. Leave another 30s for
# readiness and 30s for transport; a 90s client deadline races systemd itself.
SERVICE_ACTION_TIMEOUT_S = 240


def service_action(action, services):
    if action not in ('stop', 'start', 'restart') or not services:
        raise ValueError('A service action and nonempty service list are required')
    remote = shlex.join(['sudo', 'systemctl', action, *services])
    command = ['ssh', *shlex.split(SSH_OPTS), HOST, remote]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=SERVICE_ACTION_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        print('!! 服务SSH等待超时；远端结果未确认，请只读核查服务与日志，不自动重试或回滚')
        return False
    if result.returncode != 0:
        print('!! 服务操作失败:', (result.stderr or result.stdout)[:300])
        return False
    return True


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
    ap.add_argument('--no-restart-real', action='store_true',
                    help='不重启 xnlh-real 实盘服务 (割接过渡窗口专用)')
    ap.add_argument('--no-restart', action='store_true',
                    help='不重启任何服务')
    ap.add_argument('--install-cron', action='store_true',
                    help='在远端安装/更新 crontab 调度任务 (含面包度每日 07:15 UTC 更新)')
    args = ap.parse_args()
    if args.full:
        ap.error('--full is retired: destructive database replacement is not a code release; use a separately reviewed recovery procedure')
    # Code releases never migrate or rewrite data implicitly.
    args.skip_migrate = True
    # 2026-09-21: 代理实测探测 —— ssh_config 的 Host 段曾指向整段失效的 10808,
    # 手工部署 ssh/scp 全断且报错不指向根因; 探测命中后注入 ProxyCommand (见 pick_proxy)。
    if not args.dry_run and not pick_proxy():
        return 2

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
    if args.full:
        print('  [--full] 停服 → 备份下行 trading_log.db+alpha_os.db → 清空(保留 .env) → 全量上传')
        print('  [--full] → MD5 → 新鲜度门槛(≤24h) → cron → 重启')
    print('  verify: MD5 x' + str(len(plan)))

    if args.dry_run:
        print('(dry-run, 未执行)')
        return 0

    ok = True
    if args.full:
        print('  [--full] 停止服务...')
        if not service_action('stop', SERVICES):
            print('!! 停服失败 — 中止清空')
            return 1
        # 打回项修复 (2026-08-23 验收): 清空前必须先备份下行服务器权威账本/K线库 —
        # rm -rf /opt/xnlh/data 不可逆, trading_log.db(实盘账本)不上传也不备份=历史永久丢失
        bdir = os.path.join(root, 'backup', 'server-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'))
        os.makedirs(bdir, exist_ok=True)
        print(f'  [--full] 备份下行服务器账本与K线库 -> {os.path.relpath(bdir, root)}/ ...')
        got = 0
        for rfile in ('data/trading_log.db', 'data/alpha_os.db'):
            # 幂等重跑: 中断在清空后的重试, 远端文件可能已删 — 已有本地备份则以备份为准
            chk = subprocess.run(f'ssh {SSH_OPTS} {HOST} "test -f {REMOTE_ROOT}/{rfile}"',
                                 shell=True, capture_output=True)
            if chk.returncode != 0:
                print(f'  [--full] {rfile} 远端不存在 (可能已被上一轮清空), 跳过')
                continue
            lfile = os.path.join(bdir, os.path.basename(rfile))
            if not sh(f'scp {SCP_OPTS} {HOST}:{REMOTE_ROOT}/{rfile} "{lfile}"'):
                print(f'!! 备份下行失败: {rfile} — 中止清空 (fail-closed)')
                return 1
            if os.path.getsize(lfile) < 1024:
                print(f'!! 备份文件异常偏小 ({os.path.getsize(lfile)}B): {lfile} — 中止')
                return 1
            got += 1
        if got == 0:
            import glob as _glob
            prior = _glob.glob(os.path.join(root, 'backup', 'server-*', 'trading_log.db'))
            if not prior:
                print('!! 远端无可备份文件且本地无历史备份 — 拒绝在无账本备份下清空')
                return 1
            print(f'  [--full] 以既有备份为准: {prior[0]}')
        else:
            print('  [--full] 备份完成:', ', '.join(sorted(os.listdir(bdir))))
        print('  [--full] 清空远端 quant/ 与 data/ (保留 /opt/xnlh/.env)...')
        # 2026-08-23: universe/ 下有 root 属主残留 (曾以 root 运行), ubuntu 身份 rm 失败
        # 留下中间态 — 必须 sudo 清空; mkdir 后 chown 归还 ubuntu, 否则 scp 上传写不进
        if not ssh('sudo rm -rf /opt/xnlh/quant /opt/xnlh/data && sudo mkdir -p '
                   '/opt/xnlh/quant/trading /opt/xnlh/quant/hl /opt/xnlh/quant/data '
                   '/opt/xnlh/quant/universe /opt/xnlh/quant/scripts '
                   '/opt/xnlh/quant/dashboard/templates /opt/xnlh/data/logs '
                   '&& sudo chown -R admin:admin /opt/xnlh/quant /opt/xnlh/data'):
            print('!! 远端清空失败 — 中止')
            return 1
    if args.full:
        # 2026-08-23 部署实测教训: 精选清单对"清空重建"不完备 — 曾漏掉 backtest/ 整包
        # 和 trading/ 大半文件 (alpha_engine 等), universe 在服务器从未可运行。
        # --full 改为整树 tar 镜像; FILES/FULL_EXTRA 仅作 MD5 验证子集 + 增量模式用。
        print('  [--full] 打包活跃代码树 (排除 __pycache__/*.db/*.md)...')
        tarball = os.path.join(root, '_quant_tree.tgz')
        tar_cmd = (f'cd "{root}{os.sep}quant" && tar czf "{tarball}" '
                   "--exclude='__pycache__' --exclude='*.db' --exclude='*.md' "
                   'run_dual_shadow.py trading universe backtest '
                   'config data scripts dashboard')
        if subprocess.run(tar_cmd, shell=True).returncode != 0 or not os.path.exists(tarball):
            print('!! 代码树打包失败 — 中止')
            return 1
        print(f'  [--full] 上传代码树 tarball ({os.path.getsize(tarball)//1024} KB, 压缩传输)...')
        if not sh(f'scp -C {SCP_OPTS} "{tarball}" {HOST}:/tmp/xnlh_quant.tgz'):
            print('!! 代码树上传失败 — 中止 (fail-closed)')
            return 1
        if not ssh(f'mkdir -p {REMOTE_ROOT}/quant && tar xzf /tmp/xnlh_quant.tgz -C {REMOTE_ROOT}/quant '
                   f'&& chown -R admin:admin {REMOTE_ROOT}/quant'):
            print('!! 远端解包失败 — 中止 (fail-closed)')
            return 1
        # 导入冒烟: 引擎/选股/回测全链在新树上必须可导入 (python 3.11, cwd=quant)
        _smoke_src = ('import trading.engine, universe.run_daily, '
                      'universe.data_refresh, backtest.engine; '
                      "print('SMOKE OK')")
        _smoke_b64 = base64.b64encode(_smoke_src.encode()).decode()
        if not ssh(f'cd {REMOTE_ROOT}/quant && echo {_smoke_b64} '
                   f'| base64 -d | ../.venv/bin/python -'):
            print('!! 导入冒烟失败 (缺依赖/语法不兼容) — 中止: 不重启服务 (fail-closed)')
            return 1
            print('!! 导入冒烟失败 (缺依赖/语法不兼容) — 中止: 不重启服务 (fail-closed)')
            return 1
        # 数据库单独上传 (tar 已排除 *.db)
        for lp, local, remote_dir in plan:
            if local.endswith('.db'):
                ok &= sh(f'scp -C {SCP_OPTS} "{lp}" {HOST}:{REMOTE_ROOT}/{remote_dir}')
    else:
        # 增量模式: 打包为单一压缩补丁包上传并远端解包，避免高频 70+ 次逐个 scp 触发 sshd 握手流控断连
        import tarfile, tempfile
        tar_fd, tar_path = tempfile.mkstemp(suffix='.tar.gz', prefix='xnlh_inc_')
        os.close(tar_fd)
        try:
            with tarfile.open(tar_path, 'w:gz') as tar:
                for lp, local, remote_dir in plan:
                    tar.add(lp, arcname=local)
            print(f'  [增量打包] 打包 {len(plan)} 个文件 -> {tar_path} ({os.path.getsize(tar_path)//1024} KB)')
            if not sh(f'scp -C {SCP_OPTS} "{tar_path}" {HOST}:/tmp/xnlh_inc.tgz'):
                print('!! 增量补丁包上传失败 — 中止 (fail-closed)')
                return 1
            if not ssh(f'tar xzf /tmp/xnlh_inc.tgz -C {REMOTE_ROOT} && rm -f /tmp/xnlh_inc.tgz'):
                print('!! 远端解包增量补丁失败 — 中止 (fail-closed)')
                return 1
        finally:
            if os.path.exists(tar_path):
                os.remove(tar_path)

    if not args.skip_migrate:
        mig_local = os.path.join(root, 'quant', 'scripts', '_server_migrate.py')
        ok &= sh(f'scp {SCP_OPTS} "{mig_local}" {HOST}:{REMOTE_ROOT}/quant/data/')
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
    remote_map = {}
    remote_paths = [f'{REMOTE_ROOT}/{remote_dir}{os.path.basename(local)}' for _, local, remote_dir in plan]
    chunk_size = 50
    for i in range(0, len(remote_paths), chunk_size):
        chunk = remote_paths[i:i + chunk_size]
        cmd = f"md5sum {' '.join(chunk)} 2>/dev/null || true"
        r = subprocess.run(f'ssh {SSH_OPTS} {HOST} "{cmd}"',
                           shell=True, capture_output=True, text=True)
        if r.stdout:
            for line in r.stdout.splitlines():
                parts = line.strip().split()
                if len(parts) >= 2:
                    remote_map[parts[1]] = parts[0]

    for lp, local, remote_dir in plan:
        lm = md5sum(lp)
        remote_path = f'{REMOTE_ROOT}/{remote_dir}{os.path.basename(local)}'
        remote_hash = remote_map.get(remote_path)
        if not remote_hash:
            # 单独重试
            r = subprocess.run(
                f'ssh {SSH_OPTS} {HOST} "md5sum {remote_path}"',
                shell=True, capture_output=True, text=True)
            remote_hash = (r.stdout.split() or ['?'])[0]
        match = 'OK' if remote_hash == lm else 'MISMATCH'
        print(f'  [{match}] {local}')
        if match != 'OK':
            print(f'!! MD5 MISMATCH for {local}: 本地={lm} 远端={remote_hash} — 中止: 不重启服务 (fail-closed)')
            return 1

    ok &= ssh(f'rm -rf {REMOTE_ROOT}/quant/trading/__pycache__ {REMOTE_ROOT}/quant/data/__pycache__')

    if args.full:
        # T-66 (2026-09-15): 删除 master_fetch 步骤 —— 该脚本 100% 指向币安 fapi
        # (`fapi.binance.com/fapi/v1/klines` + 写入已于 09-14 分库冻结为只读归档的
        # `binance_tradifi.db`)。每次 --full 都拉数百个币安标的 × 3 个周期, 对现役
        # HL 生产链路零贡献, 却是部署耗时的大头 (用户实测 "部署 20 分钟没完")。
        # 保留: 选股行情拉新 (数据源已切 HL `hl_meta.json`, 且 data_refresh 内部
        # 已由串行改并发 → 全宇宙从 5~10 分钟降至 ~1 分钟)。
        print('  [--full] 服务器选股行情拉新 + 新鲜度断言 (HL 主源)...')
        if not ssh(f'cd {REMOTE_ROOT} && .venv/bin/python -m quant.universe.data_refresh'):
            print('!! 行情拉新/断言失败 — 中止: 不重启服务 (fail-closed)')
            return 1
        print('  [--full] 新鲜度门槛: 交易池标的 1H 数据必须 ≤24h ...')
        # T-74 收敛: 独立 _server_freshness_gate.py 已删除 —— data_refresh.main() 内置
        # assert_fresh(max_age_hours=36), 拉新失败或数据过硬即非零退出 (fail-closed);
        # 日常巡检由 xnlh-ops doctor 第 5 项承担。
        if not ssh(f'cd {REMOTE_ROOT} && .venv/bin/python -m quant.universe.data_refresh'):
            print('!! 行情拉新/新鲜度断言失败 — 中止: 不重启服务 (fail-closed)')
            return 1

    if args.full:
        # 幂等安装 cron: 先剔除本清单曾管理的全部行 (xnlh-ops 全部子命令 +
        # run_daily 全部变体) 及旧时代僵尸行, 再回写 CRON_MANAGED 全量。
        # 不可按单条固定串剔除 —— 旧写法只删 'run_daily --eval-only' 却回写
        # 'xnlh-ops rotate', 会在 --full 时把 Python 选股 cron 静默换成
        # Rust rotate (违反 DEC-20260919-03), 且重建环境丢失 signals/preflight 等行。
        _purge = ("| grep -vF 'xnlh-ops' "
                  "| grep -vF 'run_daily' "
                  "| grep -vF 'systemctl restart xnlh-real' "
                  "| grep -vF 'preflight_gate' "
                  "| grep -vF 'heartbeat_real' "
                  "| grep -vF '_server_rotation_guard' "
                  "| grep -vF '_server_freshness_gate' "
                  "| grep -vF 'check_breadth.py' ")
        _echo = '; '.join("echo '" + c + "'" for c in CRON_MANAGED)
        _cron_sh = ("(crontab -l 2>/dev/null " + _purge + "; " + _echo + ") | crontab -")
        ok &= ssh(_cron_sh)
        print(f'  [--full] cron 已安装 ({len(CRON_MANAGED)} 行: 选股/面包度/心跳/doctor/fills/report/signals/preflight×2)')

    if args.install_cron:
        print('  [cron] 检查并更新远端 crontab 任务...')
        _cron_update_sh = (
            "(crontab -l 2>/dev/null | grep -vF 'check_breadth.py' | grep -vF 'breadth'; "
            "echo '" + CRON_BREADTH_DAILY + "') | crontab -"
        )
        if ssh(_cron_update_sh):
            print('  [cron] crontab 更新完成: 已配置每日 07:15 UTC 面包度拉新与落库')
        else:
            print('!! 更新 crontab 失败')
            ok = False

    services_to_restart = list(SERVICES)
    if args.no_restart:
        services_to_restart = []
        print('  [--no-restart] 跳过全部服务重启')
    elif args.no_restart_real:
        if 'xnlh-real' in services_to_restart:
            services_to_restart.remove('xnlh-real')
        print('  [--no-restart-real] 仅重启除 xnlh-real 外的服务: ' + ', '.join(services_to_restart))

    if services_to_restart:
        ok &= service_action('restart', services_to_restart)

    # 冒烟: 引擎起来后 equity 循环应在 2 分钟内刷新 (人工确认日志亦可)
    print('=== 完成 ===')
    print('RESULT:', 'SUCCESS' if ok else 'FAILED — 检查上方 !! 行')
    print('建议: tail -f /opt/xnlh/data/logs/trading.log 观察 1-2 个周期')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
