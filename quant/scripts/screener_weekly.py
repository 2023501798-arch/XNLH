# -*- coding: utf-8 -*-
"""
screener_weekly.py - Candidate Screener Weekly Report
Runs candidate_screener on a symbol list every Monday, sends Telegram summary.
"""
import os, sys, json, subprocess
from pathlib import Path
from datetime import datetime, timezone

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def load_env(path):
    creds = {}
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, _, v = line.partition('=')
                    creds[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return creds


def send_telegram(env_file, message):
    import requests
    env = load_env(env_file)
    token = os.environ.get('TELEGRAM_BOT_TOKEN') or env.get('TELEGRAM_BOT_TOKEN', '')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID') or env.get('TELEGRAM_CHAT_ID', '')
    if not token or not chat_id:
        print('  (Telegram not configured)')
        return False
    try:
        r = requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat_id, 'text': message},
            timeout=10,
        )
        return r.status_code == 200
    except Exception as e:
        print(f'  (Telegram failed: {e})')
        return False


def run_screener(symbols, db_path):
    """Run candidate_screener.py and capture output"""
    cmd = [
        sys.executable,
        str(PROJECT_ROOT / 'research' / 'candidate_screener.py'),
        '--db=' + db_path,
    ] + symbols
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return r.stdout + r.stderr
    except Exception as e:
        return f'Screener error: {e}'


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Weekly Screener Report')
    parser.add_argument('--env-file', default='/opt/xnlh/.env')
    parser.add_argument('--db', default='/opt/xnlh/data/alpha_os.db')
    parser.add_argument('--symbols', default='SNDK,SPCX,MU,NVDA,SOXL')
    parser.add_argument('--auto', action='store_true', help='Send Telegram in auto mode')
    args = parser.parse_args()

    symbols = [s.strip() for s in args.symbols.split(',') if s.strip()]
    now = datetime.now(timezone.utc)

    print(f'\n{"="*60}')
    print(f'  Weekly Screener Report - {now.strftime("%Y-%m-%d %H:%M:%S")} UTC')
    print(f'{"="*60}')

    # Run screener
    output = run_screener(symbols, args.db)
    print(output)

    # Build Telegram message
    msg_lines = [
        f'Weekly Screener Report ({now.strftime("%Y-%m-%d")})',
        '',
        output[:3000],  # Telegram message limit ~4096
    ]
    msg = '\n'.join(msg_lines)

    if args.auto:
        # P# 修复 (2026-08-22 回炉): 按 send_telegram 实际返回值打印 Sent/FAILED, 不再无条件报成功
        sent = send_telegram(args.env_file, msg)
        print('  [Telegram] ' + ('Sent weekly screener report' if sent else 'FAILED weekly screener report'))

    return 0


if __name__ == '__main__':
    sys.exit(main())
