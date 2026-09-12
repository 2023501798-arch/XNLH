"""轮换重启握手守卫 (2026-08-23 审计修复)
====================================================
背景: 旧 cron 在周二 12:30 UTC 无条件 sudo systemctl restart xnlh-real —
12:00 的选股管线若失败 (data_refresh fail-closed sys.exit / 评估超时) 或
未在 30 分钟内完成, 引擎照样重启 → 装载旧池滞留两周, 全程无告警。

规则: universe.db kv 表存在当日 'last_bridge_ok' 标记 (run_daily 成功收尾
写入) 才执行重启; 否则不重启 + Telegram 告警, 引擎继续按旧池安全运行。

用法 (由 deploy.py 装入 cron, 一般无需手动):
  python quant/scripts/_server_rotation_guard.py
"""
import json
import os
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone

UNIVERSE_DB = os.environ.get('XNLH_UNIVERSE_DB',
                             '/opt/xnlh/quant/universe/universe.db')
MARKER_KEY = 'last_bridge_ok'


def _telegram(msg):
    tok = os.environ.get('TELEGRAM_BOT_TOKEN', '')
    chat = os.environ.get('TELEGRAM_CHAT_ID', '')
    if not tok or not chat:
        return
    try:
        req = urllib.request.Request(
            f'https://api.telegram.org/bot{tok}/sendMessage',
            data=json.dumps({'chat_id': chat, 'text': msg}).encode(),
            headers={'Content-Type': 'application/json'})
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass


def main():
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    db_path = os.environ.get('XNLH_UNIVERSE_DB', UNIVERSE_DB)
    row = None
    rot_row = None
    try:
        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute(
                'SELECT v FROM kv WHERE k = ?', (MARKER_KEY,)).fetchone()
            rot_row = conn.execute(
                "SELECT v FROM kv WHERE k = 'last_rotation_date'").fetchone()
        finally:
            conn.close()
    except Exception as e:
        print(f'[guard] FATAL: 读取标记失败 ({e}) — 按无标记处理, 推迟重启')
        row = None

    # 1. 当日完成轮换与桥接 (run_daily 盖章)，安全重启引擎热装载新池
    if row and str(row[0]).startswith(today):
        rc = os.system('sudo systemctl restart xnlh-real')
        ok = (rc == 0)
        print(f"[guard] {'RESTARTED' if ok else 'RESTART FAILED'} "
              f"(bridge_ok={row[0]})")
        if not ok:
            _telegram('[pool] 轮换守卫: 重启命令失败, 引擎仍运行旧池 — 需人工介入')
        return 0 if ok else 1

    # 2. 若今日处于 14D 轮换冻结期内 (非轮换周)，无需重启且无需报警 (设计闭环)
    if rot_row and rot_row[0]:
        try:
            last_rot = datetime.strptime(str(rot_row[0]), '%Y-%m-%d')
            elapsed = (datetime.strptime(today, '%Y-%m-%d') - last_rot).days
            if elapsed < 14:
                print(f"[guard] NO_ACTION: 今日处于 14D 轮换冻结期 (距上次 {rot_row[0]} 仅 {elapsed}d < 14d), "
                      f"生产池物理锁定, 引擎维持运行无需重启")
                return 0
        except Exception as _ex:
            print(f"[guard] 解析上次轮换日期异常: {_ex}")

    # 3. 轮换到期但未见成功标记，推迟重启并报警
    msg = (f'[pool] 周二轮换: 今日({today})轮换到期但无选股成功标记, '
           f'推迟重启 — 引擎继续运行旧池 (请核对 universe.log)')
    print(f'[guard] {msg}')
    _telegram('⚠️ ' + msg)
    return 1


if __name__ == '__main__':
    sys.exit(main())
