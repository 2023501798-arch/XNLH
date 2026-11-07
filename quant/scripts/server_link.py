"""Reach the production server through whichever local proxy answers. Standard library only."""
import os
import subprocess
import time

HOST = os.environ.get('XNLH_SSH_HOST', 'admin@8.219.7.110')
KEY = os.environ.get('XNLH_SSH_KEY', os.path.expanduser('~/.ssh/xnlh-new'))
PROXY_PORTS = (10808, 7897)
LINK_FAILED = 255
ATTEMPTS = 4


class LinkDown(Exception):
    pass


class Server:
    def __init__(self):
        self.proxy = None
        self._connect()

    def _connect(self):
        for port in PROXY_PORTS:
            proxy = f'nc -X 5 -x 127.0.0.1:{port} %h %p'
            try:
                if self._ssh(proxy, 'echo pong', 30).stdout.strip() == 'pong':
                    self.proxy = proxy
                    return
            except subprocess.TimeoutExpired:
                continue
        raise LinkDown('server unreachable through both proxy ports')

    @staticmethod
    def _ssh(proxy, command, timeout, stdin_text=None):
        return subprocess.run(
            ['ssh', '-o', f'ProxyCommand={proxy}', '-i', KEY, '-o', 'BatchMode=yes',
             '-o', 'ConnectTimeout=15', '-p', '2222', HOST, command],
            input=stdin_text, stdin=subprocess.DEVNULL if stdin_text is None else None,
            capture_output=True, text=True, timeout=timeout, check=False)

    def run(self, command, timeout=90, stdin_text=None):
        """Run a command, retrying only when the link itself failed. Commands must be safe to repeat."""
        for attempt in range(ATTEMPTS):
            try:
                result = self._ssh(self.proxy, command, timeout, stdin_text)
                if result.returncode != LINK_FAILED:
                    return result
            except subprocess.TimeoutExpired:
                pass
            if attempt + 1 < ATTEMPTS:
                time.sleep(3)
                try:
                    self._connect()
                except LinkDown:
                    pass
        raise LinkDown(f'link failed {ATTEMPTS} times')

    def fetch(self, remote, local):
        result = subprocess.run(
            ['scp', '-O', '-C', '-o', f'ProxyCommand={self.proxy}', '-i', KEY, '-o', 'BatchMode=yes',
             '-o', 'ConnectTimeout=15', '-P', '2222', f'{HOST}:{remote}', str(local)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600, check=False)
        if result.returncode != 0:
            raise LinkDown(f'copy failed: {result.stderr.strip()[:200]}')
