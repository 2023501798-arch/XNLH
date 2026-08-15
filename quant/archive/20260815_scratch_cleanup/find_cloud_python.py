import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

cmd = "which python3; ls -d /opt/xnlh/venv/bin/python /opt/venv/bin/python ~/venv/bin/python ~/.venv/bin/python 2>/dev/null; /opt/xnlh/venv/bin/python -c 'import ccxt; print(\"Found ccxt in /opt/xnlh/venv!\")' 2>/dev/null || /opt/venv/bin/python -c 'import ccxt; print(\"Found ccxt in /opt/venv!\")' 2>/dev/null || pip list 2>/dev/null | grep ccxt"

res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', cmd
], capture_output=True, text=True, timeout=20)
print('STDOUT:', res.stdout)
print('STDERR:', res.stderr)
