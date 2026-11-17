"""Reach the production server through whichever local proxy answers. Standard library only."""
import os
import shutil
import subprocess
import time
from pathlib import Path

HOST = os.environ.get('XNLH_SSH_HOST', 'admin@8.219.7.110')
KEY = os.environ.get('XNLH_SSH_KEY', os.path.expanduser('~/.ssh/xnlh-new'))
PROXY_PORTS = (10808, 7897)
LINK_FAILED = 255
ATTEMPTS = 4


class LinkDown(Exception):
    pass


def _find_connect_exe():
    """Locate Git's SOCKS connect.exe on Windows so OpenSSH ProxyCommand works without WSL nc."""
    explicit = os.environ.get('XNLH_SSH_CONNECT')
    if explicit and os.path.isfile(explicit):
        return Path(explicit)
    for name in ('connect', 'connect.exe'):
        found = shutil.which(name)
        if found:
            return Path(found)
    git_bin = shutil.which('git')
    if git_bin:
        resolved = Path(git_bin).resolve()
        if len(resolved.parents) > 1:
            git_root = resolved.parents[1]
            for sub in (('mingw64', 'bin', 'connect.exe'), ('usr', 'bin', 'connect.exe')):
                cand = git_root.joinpath(*sub)
                if cand.is_file():
                    return cand
    for raw in (
        r'C:\Program Files\Git\mingw64\bin\connect.exe',
        r'C:\Program Files (x86)\Git\mingw64\bin\connect.exe',
    ):
        cand = Path(raw)
        if cand.is_file():
            return cand
    raise LinkDown('connect.exe not found for Windows SSH proxy (set XNLH_SSH_CONNECT or install Git)')


def _proxy_command(port):
    if os.name != 'nt':
        return f'nc -X 5 -x 127.0.0.1:{port} %h %p'
    # Forward slashes inside double quotes prevent Windows OpenSSH ProxyCommand backslash/space parsing errors.
    connect_bin = _find_connect_exe()
    return f'"{connect_bin.as_posix()}" -S 127.0.0.1:{port} %h %p'


def _decode_completed(res):
    stdout = res.stdout.decode('utf-8', errors='replace') if isinstance(res.stdout, bytes) else (res.stdout or '')
    stderr = res.stderr.decode('utf-8', errors='replace') if isinstance(res.stderr, bytes) else (res.stderr or '')
    return subprocess.CompletedProcess(res.args, res.returncode, stdout, stderr)


class Server:
    def __init__(self):
        self.proxy = None
        self._connect()

    def _connect(self):
        for port in PROXY_PORTS:
            proxy = _proxy_command(port)
            try:
                if self._ssh(proxy, 'echo pong', 30).stdout.strip() == 'pong':
                    self.proxy = proxy
                    return
            except subprocess.TimeoutExpired:
                continue
        raise LinkDown('server unreachable through both proxy ports')

    @staticmethod
    def _ssh(proxy, command, timeout, stdin_text=None):
        # Send raw UTF-8 LF bytes instead of text=True: Windows text mode rewrites \n to \r\n
        # (breaking remote Linux `tar -T -`) and defaults to cp936/GBK (crashing on emojis).
        input_bytes = stdin_text.encode('utf-8') if stdin_text is not None else None
        res = subprocess.run(
            ['ssh', '-o', f'ProxyCommand={proxy}', '-i', KEY, '-o', 'BatchMode=yes',
             '-o', 'ConnectTimeout=15', '-p', '2222', HOST, command],
            input=input_bytes, stdin=subprocess.DEVNULL if input_bytes is None else None,
            capture_output=True, timeout=timeout, check=False)
        return _decode_completed(res)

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
        res = subprocess.run(
            ['scp', '-O', '-C', '-o', f'ProxyCommand={self.proxy}', '-i', KEY, '-o', 'BatchMode=yes',
             '-o', 'ConnectTimeout=15', '-P', '2222', f'{HOST}:{remote}', str(local)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=600, check=False)
        result = _decode_completed(res)
        if result.returncode != 0:
            raise LinkDown(f'copy failed: {result.stderr.strip()[:200]}')
