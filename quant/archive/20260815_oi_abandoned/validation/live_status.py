"""Live system status snapshot."""
import sqlite3, subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
DB = '/opt/xnlh/data/trading_log.db'
LOG = '/opt/xnlh/data/logs/trading.log'

def ssh_sql(query):
    cmd = f'ssh -i {SSH_KEY} ubuntu@{SERVER} "sqlite3 {DB} \'{query}\'"'
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, shell=True)
    return r.stdout.strip() if r.returncode == 0 else f'ERROR: {r.stderr}'

def ssh_cmd(cmd_str):
    cmd = f'ssh -i {SSH_KEY} ubuntu@{SERVER} "{cmd_str}"'
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, shell=True)
    return r.stdout.strip() if r.returncode == 0 else f'ERROR: {r.stderr}'

print('=== Services ===')
print(ssh_cmd('systemctl is-active xnlh-real xnlh-data xnlh-dashboard'))

print('\n=== Equity ===')
print(ssh_sql('SELECT ts, equity FROM equity ORDER BY rowid DESC LIMIT 3;'))

print('\n=== Trade Stats (excl RECON) ===')
print(ssh_sql("SELECT COUNT(*), SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END), SUM(CASE WHEN pnl<=0 THEN 1 ELSE 0 END), ROUND(SUM(pnl),2) FROM trades WHERE exit_price IS NOT NULL AND pnl IS NOT NULL AND trade_id NOT LIKE 'RECON_%';"))

print('\n=== Recent Closed Trades ===')
print(ssh_sql("SELECT trade_id, symbol, direction, entry_price, exit_price, ROUND(pnl,2), exit_type, substr(entry_time,1,16), substr(exit_time,1,16) FROM trades WHERE exit_price IS NOT NULL AND trade_id NOT LIKE 'RECON_%' ORDER BY exit_time DESC LIMIT 10;"))

print('\n=== Open Positions ===')
print(ssh_sql('SELECT symbol, side, size, entry_price FROM shadow_positions;'))

print('\n=== Signal Locks ===')
print(ssh_sql("SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%';"))

print('\n=== Recent Logs (last 30) ===')
print(ssh_cmd(f'tail -30 {LOG}'))
