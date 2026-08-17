# -*- coding: utf-8 -*-
"""
auto_backup.py — 数据库自动备份 (2026-08-18 取代服务器 /opt/xnlh/scripts/backup.py)
==============================================================================
背景: 旧 backup.py 自 08-13 起每晚 03:00 的 ubuntu cron 重复调度静默失败
("attempt to write a readonly database"), 5 天无人察觉 — 备份失败必须主动告警。

与旧版差异:
  1. 备份后跑 PRAGMA quick_check 完整性校验, 损坏备份视同失败
  2. 每日目录写 manifest.txt (MD5 + 大小), 供日后校验/迁移
  3. 保留 30 天 (旧版 7 天)
  4. 任何失败 → Telegram 立即告警 (成功静默, 避免告警疲劳)
  5. 单一调度: root cron 04:30 CST (= 20:30 UTC, EOD 清仓后半小时, 避开交易窗口)

用法:
  python auto_backup.py                          # 服务器: XNLH_DATA_DIR 或 /opt/xnlh/data
  python auto_backup.py --data-dir d:/XNLH/data  # 本地测试
退出码: 0=全部成功, 1=有失败 (cron 可感知)
"""
import argparse
import hashlib
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

KEEP_DAYS = 30
DB_NAMES = ['trading_log.db', 'alpha_os.db', 'knowledge.db']  # knowledge 不存在时跳过


def load_env(path):
    """极简 .env 解析 (KEY=VALUE), 与引擎 dotenv 语义一致。"""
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
    """失败告警; 未配置或网络异常时只打印, 不阻断备份流程。"""
    import requests
    env = load_env(env_file)
    token = os.environ.get('TELEGRAM_BOT_TOKEN') or env.get('TELEGRAM_BOT_TOKEN', '')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID') or env.get('TELEGRAM_CHAT_ID', '')
    if not token or not chat_id:
        print('  (Telegram 未配置, 告警仅打印)')
        return False
    try:
        r = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                          json={'chat_id': chat_id, 'text': message}, timeout=10)
        return r.status_code == 200
    except Exception as e:
        print(f'  (Telegram 发送失败: {e})')
        return False


def md5_of(path, chunk=1024 * 1024):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def backup_one(src, dst):
    """SQLite backup API 快照 + quick_check 校验。返回 (ok, detail)。"""
    src_conn = sqlite3.connect(f'file:{src}?mode=ro', uri=True)
    dst_conn = sqlite3.connect(dst)
    try:
        src_conn.backup(dst_conn)
    finally:
        src_conn.close()
        dst_conn.close()
    check_conn = sqlite3.connect(dst)
    try:
        result = check_conn.execute('PRAGMA quick_check').fetchone()[0]
    finally:
        check_conn.close()
    return (result == 'ok'), f'quick_check={result}'


def prune_old(backup_root):
    """按目录名 (YYYYMMDD) 保留最近 KEEP_DAYS 天。"""
    days = sorted(d.name for d in backup_root.iterdir() if d.is_dir() and len(d.name) == 8
                  and d.name.isdigit())
    removed = []
    for name in days[:-KEEP_DAYS]:
        shutil.rmtree(backup_root / name, ignore_errors=True)
        removed.append(name)
    return removed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data-dir', default=os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'))
    ap.add_argument('--env-file', default='/opt/xnlh/.env')
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    backup_root = data_dir / 'backups'
    # UTC 日期命名: 04:30 CST = 前一日 20:30 UTC, 目录名对齐刚结束的交易日
    day_dir = backup_root / datetime.now(timezone.utc).strftime('%Y%m%d')
    day_dir.mkdir(parents=True, exist_ok=True)

    print(f'=== XNLH 自动备份 {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")} ===')
    print(f'  data_dir: {data_dir}')

    failures, manifest = [], []
    for name in DB_NAMES:
        src = data_dir / name
        if not src.exists():
            print(f'  SKIP: {name} 不存在')
            continue
        dst = day_dir / name
        try:
            ok, detail = backup_one(str(src), str(dst))
            if not ok:
                raise RuntimeError(f'完整性校验失败 ({detail})')
            size_mb = dst.stat().st_size / 1024 / 1024
            digest = md5_of(dst)
            manifest.append(f'{name}  {digest}  {size_mb:.2f} MB  {detail}')
            print(f'  OK: {name} -> {dst.name} ({size_mb:.1f} MB, {detail})')
        except Exception as e:
            failures.append(f'{name}: {e}')
            print(f'  FAIL: {name} - {e}')

    if manifest:
        (day_dir / 'manifest.txt').write_text(
            f'# XNLH backup {day_dir.name}\n' + '\n'.join(manifest) + '\n', encoding='utf-8')

    try:
        removed = prune_old(backup_root)
        if removed:
            print(f'  清理 {len(removed)} 个过期备份 (> {KEEP_DAYS} 天): {removed[0]}..')
    except Exception as e:
        print(f'  (清理失败: {e})')

    if failures:
        msg = '🚨 XNLH 备份失败:\n' + '\n'.join(failures) + '\n请检查 /opt/xnlh/data/logs/backup.log'
        print('\n' + msg)
        send_telegram(args.env_file, msg)
        sys.exit(1)
    print('备份完成。')


if __name__ == '__main__':
    main()
