"""
XNLH Code Sync
===============
Sync code between local (D:/XNLH) and server (43.160.193.84).

Usage:
  python sync.py push    # Upload local code to server
  python sync.py pull    # Download server code to local
  python sync.py status  # Show differences
"""
import os
import sys
import subprocess
from pathlib import Path

SERVER = 'ubuntu@43.160.193.84'
LOCAL_BASE = 'D:/XNLH/quant'
REMOTE_BASE = '/opt/xnlh'

# Files to sync
SYNC_FILES = [
    'trading/engine.py',
    'trading/order_manager.py',
    'trading/risk.py',
    'trading/alert.py',
    'trading/exchange.py',
    'trading/monitor.py',
    'trading/portfolio.py',
    'trading/alpha_engine.py',
    'trading/models.py',
    'trading/execution.py',
    'quant/dashboard/app.py',
    'quant/dashboard/templates/trading.html',
    'quant/dashboard/templates/terminal_v3.html',
    'quant/dashboard/templates/hub.html',
    'scripts/backup.py',
    'scripts/ic_monitor.py',
    'run_shadow.py',
    'run_datacollect.py',
]


def push():
    """Upload local code to server."""
    print('Pushing to server...')
    for f in SYNC_FILES:
        local = os.path.join(LOCAL_BASE, f).replace('/', os.sep)
        # Map to correct remote path
        if f.startswith('trading/'):
            remote = f'{REMOTE_BASE}/trading/{os.path.basename(f)}'
        elif f.startswith('quant/'):
            remote = f'{REMOTE_BASE}/{f}'
        elif f.startswith('scripts/'):
            remote = f'{REMOTE_BASE}/{f}'
        else:
            remote = f'{REMOTE_BASE}/{f}'

        if os.path.exists(local):
            result = subprocess.run(['scp', '-P', '2222', local, f'{SERVER}:{remote}'],
                                  capture_output=True, text=True)
            if result.returncode == 0:
                print(f'  [OK] {f}')
            else:
                print(f'  [FAIL] {f}: {result.stderr}')
        else:
            print(f'  [SKIP] {f}: not found locally')


def pull():
    """Download server code to local."""
    print('Pulling from server...')
    for f in SYNC_FILES:
        local = os.path.join(LOCAL_BASE, f).replace('/', os.sep)
        if f.startswith('trading/'):
            remote = f'{REMOTE_BASE}/trading/{os.path.basename(f)}'
        elif f.startswith('quant/'):
            remote = f'{REMOTE_BASE}/{f}'
        elif f.startswith('scripts/'):
            remote = f'{REMOTE_BASE}/{f}'
        else:
            remote = f'{REMOTE_BASE}/{f}'

        os.makedirs(os.path.dirname(local), exist_ok=True)
        result = subprocess.run(['scp', '-P', '2222', f'{SERVER}:{remote}', local],
                              capture_output=True, text=True)
        if result.returncode == 0:
            print(f'  [OK] {f}')
        else:
            print(f'  [FAIL] {f}: {result.stderr}')


def status():
    """Show sync status."""
    print('Sync status:')
    for f in SYNC_FILES:
        local = os.path.join(LOCAL_BASE, f).replace('/', os.sep)
        exists = '[OK]' if os.path.exists(local) else '[--]'
        print(f'  {exists} {f}')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python sync.py [push|pull|status]')
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == 'push':
        push()
    elif cmd == 'pull':
        pull()
    elif cmd == 'status':
        status()
    else:
        print(f'Unknown command: {cmd}')
