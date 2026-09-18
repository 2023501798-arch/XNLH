"""
DCA 心跳检测 — cron 定时运行

用法:
  python heartbeat.py              # 检查系统健康
  python heartbeat.py --setup      # 输出 crontab 配置

建议 crontab:
  */5 * * * * cd /opt/xnlh/dca && /opt/xnlh/.venv/bin/python heartbeat.py >> /opt/xnlh/dca/logs/heartbeat.log 2>&1
"""

import sys
import os
import json
import time
import requests
from pathlib import Path
from dotenv import load_dotenv

# 加载 .env
env_path = Path(__file__).parent / '.env'
if not env_path.exists():
    env_path = Path(__file__).parent.parent / '.env'
load_dotenv(env_path)

HEALTH_URL = 'http://127.0.0.1:5001/api/health'
TIMEOUT = 10
STATE_FILE = Path(__file__).parent / 'state' / 'heartbeat_state.json'


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {'last_ok': 0, 'fail_count': 0, 'last_alert': 0}


def save_state(state: dict):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state))


def send_telegram(text: str):
    token = os.getenv('TELEGRAM_BOT_TOKEN', '')
    chat_id = os.getenv('TELEGRAM_CHAT_ID', '')
    if not token or not chat_id:
        return
    proxy = os.getenv('HTTP_PROXY')
    proxies = {'http': proxy, 'https': proxy} if proxy else None
    try:
        requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML'},
            proxies=proxies, timeout=10,
        )
    except Exception:
        pass


def check():
    state = load_state()
    now = time.time()

    try:
        r = requests.get(HEALTH_URL, timeout=TIMEOUT)
        data = r.json()
        # P2 修复 (2026-08-22): 'paused' = 用户主动从面板停止引擎, 属正常运维状态,
        # 不应计入 fail_count 触发"系统异常"连环误报。
        if data.get('status') in ('ok', 'paused'):
            state['last_ok'] = now
            state['fail_count'] = 0
            save_state(state)
            print(f"[{data.get('status','ok').upper()}] {time.strftime('%Y-%m-%d %H:%M:%S')}")
            return
    except Exception as e:
        print(f"[FAIL] {e}")

    state['fail_count'] = state.get('fail_count', 0) + 1

    # 连续失败 3 次且距上次告警 > 15 分钟，发 Telegram
    if state['fail_count'] >= 3 and now - state.get('last_alert', 0) > 900:
        downtime = int(now - state.get('last_ok', now))
        send_telegram(
            f"⚠️ <b>DCA 系统异常</b>\n"
            f"健康检查连续失败 {state['fail_count']} 次\n"
            f"已宕机 {downtime // 60} 分钟\n"
            f"请检查: <code>sudo systemctl status dca</code>"
        )
        state['last_alert'] = now

    save_state(state)


if __name__ == '__main__':
    if '--setup' in sys.argv:
        print("*/5 * * * * cd /opt/xnlh/dca && /opt/xnlh/.venv/bin/python heartbeat.py >> /opt/xnlh/dca/logs/heartbeat.log 2>&1")
    else:
        check()
