import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new').replace('\\', '/')
SERVER = '43.160.193.84'
PORT = '2222'

def scp_file(local_p, remote_p):
    cmd = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', local_p, f'ubuntu@{SERVER}:{remote_p}']
    print("Running:", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    print("Result:", res.returncode, res.stdout, res.stderr)

scp_file('d:/XNLH/quant/dashboard/app.py', '/opt/xnlh/dashboard/app.py')
scp_file('d:/XNLH/quant/dashboard/templates/terminal_v5.html', '/opt/xnlh/dashboard/templates/terminal_v5.html')
scp_file('d:/XNLH/quant/trading/mimo_engine.py', '/opt/xnlh/trading/mimo_engine.py')
scp_file('d:/XNLH/data/semiconductor_data.db', '/opt/xnlh/data/semiconductor_data.db')

# Restart dashboard via ssh
ssh_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no', f'ubuntu@{SERVER}', 
           'sudo systemctl restart xnlh-dashboard && systemctl is-active xnlh-dashboard']
res_ssh = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=20)
print("SSH Restart Result:", res_ssh.stdout.strip())
