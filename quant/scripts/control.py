#!/usr/bin/env python3
"""Emergency control of the live engine from this machine, over SSH with sqlite3 and systemctl only.

It depends on no program of ours on the server, so it still works when those are broken.

    control.py status
    control.py trip --reason "why" --confirm       block new entries once the engine adopts it
    control.py untrip --confirm                    clear a cooldown; never clears the 10% checkpoint
    control.py resume-review --reason "conclusion" --confirm    resume from the 10% checkpoint
    control.py halt --confirm                      stop the engine

Exit codes: 0 done and proven, 1 refused or failed, 2 written but not confirmed: check the engine log.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_link import LinkDown, Server  # noqa: E402

DB = os.environ.get('XNLH_REMOTE_DB', '/opt/xnlh/data/trading_log.db')
SERVICE = 'xnlh-real.service'
STOPPED = ('inactive', 'failed')
# The engine adopts requests on its 30 second equity cycle.
ACK_POLLS = 10
ACK_GAP_S = float(os.environ.get('XNLH_ACK_GAP_S', '5'))

WARNINGS = {
    'halt': '停止云端实盘引擎。开仓和出场管理立即中断，持仓和交易所止损单不动。',
    'trip': '拦截新开仓（引擎采纳后生效）。已有持仓继续按规则出场。',
    'untrip': '解除冷却（引擎采纳后生效）。解除不了 10% 回撤节点，也不保证恢复开仓。',
    'resume-review': '从 10% 回撤节点恢复。回撤基准重设为引擎采纳时的权益，旧峰值和原因写入账本。',
}


def request_sql(action, reason, now):
    """The engine reads breaker_control_request and answers with the id in breaker_control_ack."""
    request_id = f"{now.strftime('%Y-%m-%dT%H:%M:%S.%f')}Z-{action}"
    payload = json.dumps({'id': request_id, 'action': action, 'reason': reason}, ensure_ascii=False)
    quoted = payload.replace("'", "''")
    return request_id, (
        '.timeout 5000\n'
        'BEGIN IMMEDIATE;\n'
        f"INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('breaker_control_request', '{quoted}');\n"
        'COMMIT;\n')


def submit(server, action, reason, now=None):
    request_id, sql = request_sql(action, reason, now or datetime.now(timezone.utc))
    written = server.run(f'sqlite3 {DB}', stdin_text=sql)
    if written.returncode != 0:
        print(f'FAILED 写入控制请求失败: {written.stderr.strip()[:200]}')
        return 1
    print(f'WRITTEN {request_id}')
    read_ack = f"""sqlite3 {DB} "SELECT value FROM shadow_state WHERE key='breaker_control_ack'" """
    for attempt in range(ACK_POLLS):
        if attempt:
            time.sleep(ACK_GAP_S)
        try:
            ack = server.run(read_ack)
        except LinkDown as error:
            print(f'UNCONFIRMED 请求已写入，读确认时断线: {error}')
            return 2
        if ack.returncode == 0 and ack.stdout.strip() == request_id:
            print('ADOPTED 引擎已采纳。能否开仓仍取决于风控和门禁。')
            return 0
    print('UNCONFIRMED 引擎尚未采纳。没有确认生效，要查引擎日志。')
    return 2


def halt(server):
    # A failed stop must still reach is-active, so the printed state is the real one.
    result = server.run(f'sudo systemctl stop {SERVICE}; systemctl is-active {SERVICE} || true')
    state = result.stdout.strip()
    if state in STOPPED:
        print(f'STOPPED {state}')
        return 0
    print(f'FAILED 停止后状态是 {state!r}，引擎可能还在运行: {result.stderr.strip()[:200]}')
    return 1


def status(server):
    """Service state and the engine's own last words. Reads no financial table."""
    result = server.run(
        f'systemctl is-active {SERVICE}; '
        f'systemctl show {SERVICE} -p NRestarts -p ActiveEnterTimestamp; '
        'grep "\\[Heartbeat\\]" /opt/xnlh/data/logs/trading.log | tail -1; date -u')
    print(result.stdout.rstrip())
    return 0 if result.stdout.startswith('active') else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['status', *WARNINGS])
    parser.add_argument('--reason', default='')
    parser.add_argument('--confirm', action='store_true')
    args = parser.parse_args(argv)
    reason = args.reason.strip()
    if args.command in ('trip', 'resume-review') and not reason:
        print(f'REFUSED {args.command} 需要 --reason')
        return 1
    if args.command != 'status' and not args.confirm:
        print(f'REFUSED {WARNINGS[args.command]}\n确认执行请加 --confirm')
        return 1
    try:
        server = Server()
        if args.command == 'status':
            return status(server)
        if args.command == 'halt':
            return halt(server)
        return submit(server, args.command.replace('-', '_'), reason)
    except LinkDown as error:
        print(f'FAILED {error}')
        return 2 if args.command in ('trip', 'untrip', 'resume-review') else 1


if __name__ == '__main__':
    sys.exit(main())
