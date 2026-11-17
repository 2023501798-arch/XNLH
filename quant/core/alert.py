"""Telegram alerts from Python, sent by `xnlh-ops notify`, the same code the Rust programs link."""
import html
import subprocess
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_OPS = _ROOT / 'bin' / 'xnlh-ops'
# xnlh-ops allows 10 seconds for HTML and 10 for the plain text resend.
_TIMEOUT_S = 30


class TelegramAlert:
    def send(self, message: str) -> bool:
        try:
            # Send raw UTF-8 bytes so Windows default cp936/GBK encoding never crashes on emoji alerts.
            result = subprocess.run([str(_OPS), 'notify'], input=message.encode('utf-8'), cwd=_ROOT,
                                    capture_output=True, timeout=_TIMEOUT_S, check=False)
        except (OSError, subprocess.SubprocessError) as error:
            print(f'  ALERT FAIL: {type(error).__name__}')
            return False
        if result.returncode != 0:
            stdout = (result.stdout or b'').decode('utf-8', errors='replace')
            stderr = (result.stderr or b'').decode('utf-8', errors='replace')
            print(f'  ALERT FAIL: xnlh-ops notify exit {result.returncode}: {(stdout + stderr).strip()[-200:]}')
            return False
        return True

    def error(self, message):
        now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
        return self.send(f'🚨 <b>系统异常报警</b>\n内容: {html.escape(str(message))}\n时间: {now}')
