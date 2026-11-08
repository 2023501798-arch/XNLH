"""XNLH panel: read-only view of the account, the on-chain recorder, live outcome markets, data and services.

The process holds no key and writes nothing. It refuses to start if a credential is in its environment.
"""
import gzip
import hmac
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request

_QUANT = Path(__file__).resolve().parents[1]
for _p in (str(_QUANT.parent), str(_QUANT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.dashboard import status  # noqa: E402

# Only the panel's own env file: it never carries a key. Flask's own dotenv loading stays off (app.run below).
from dotenv import load_dotenv  # noqa: E402
load_dotenv(_QUANT.parent / '.env.dashboard')
load_dotenv('/opt/xnlh/.env.dashboard')
if os.environ.get('DASHBOARD_ENV_FILE'):
    load_dotenv(os.environ['DASHBOARD_ENV_FILE'])
if not os.environ.get('XNLH_DATA_DIR') and os.path.isdir('/opt/xnlh/data'):
    os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

DATA_DIR = os.environ.get('XNLH_DATA_DIR') or str(_QUANT.parent / 'data')
CACHE_S = 10
app = Flask(__name__)
_cache = {'at': 0.0, 'body': None}
_cache_lock = threading.Lock()


@app.before_request
def check_authentication():
    user, password = os.environ.get('DASHBOARD_USER', ''), os.environ.get('DASHBOARD_PASS', '')
    if not user or not password:
        return Response('Dashboard authentication is not configured.', 503)
    if os.environ.get('DASHBOARD_LOOPBACK_ONLY', '0') == '1' and not request.is_secure \
            and request.remote_addr not in ('127.0.0.1', '::1'):
        return Response('HTTPS or a loopback tunnel is required.', 403)
    auth = request.authorization
    if (not auth or not hmac.compare_digest(str(auth.username or ''), user)
            or not hmac.compare_digest(str(auth.password or ''), password)):
        return Response('Unauthorized access. Please login.', 401, {'WWW-Authenticate': 'Basic realm="XNLH Dashboard Login"'})


@app.after_request
def compress_response(response):
    if (200 <= response.status_code < 300 and not response.direct_passthrough
            and 'gzip' in request.headers.get('Accept-Encoding', '') and len(response.get_data()) > 500):
        body = gzip.compress(response.get_data(), compresslevel=6)
        response.set_data(body)
        response.headers.update({'Content-Encoding': 'gzip', 'Content-Length': len(body), 'Vary': 'Accept-Encoding'})
    return response


def _start_equity():
    raw = os.environ.get('XNLH_PM_START_EQUITY')
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


@app.route('/')
def index():
    return render_template('terminal_v6.html')


@app.route('/api/overview')
def api_overview():
    with _cache_lock:
        if _cache['body'] is None or time.monotonic() - _cache['at'] > CACHE_S:
            body = status.overview(DATA_DIR, os.environ.get('XNLH_ACCOUNT_ADDRESS', ''), _start_equity())
            json.dumps(body, allow_nan=False)  # a NaN would break the page; fail here instead
            _cache.update(at=time.monotonic(), body=body)
        return jsonify(_cache['body'])


_FORBIDDEN_ENV = ('HL_AGENT_PRIVATE_KEY', 'HL_MASTER_SECRET', 'API_SECRET', 'BINANCE_API_SECRET', 'BINANCE_API_KEY',
                  'OKX_API_SECRET', 'TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'XNLH_TESTNET_KEY', 'XNLH_TESTNET_SECRET')
_HEX64 = re.compile(r'^(0x)?[0-9a-fA-F]{64}$')
_TG_TOKEN = re.compile(r'^\d{6,}:[A-Za-z0-9_-]{30,}$')


def validate_dashboard_environment():
    """The panel is public-facing and read-only, so any credential in its environment stops it, by name or by shape."""
    if not os.environ.get('DASHBOARD_USER') or not os.environ.get('DASHBOARD_PASS'):
        raise SystemExit('Refusing to start dashboard without explicit credentials')
    shapes = sorted(k for k, v in os.environ.items() if v and len(v) <= 128 and (_HEX64.match(v) or _TG_TOKEN.match(v)))
    if shapes:
        raise SystemExit('Refusing to start dashboard: values shaped like credentials in ' + ', '.join(shapes))
    names = sorted(k for k in _FORBIDDEN_ENV if os.environ.get(k))
    if names:
        raise SystemExit('Refusing to start dashboard: trading credentials present in environment: ' + ', '.join(names))


def create_production_app():
    try:
        validate_dashboard_environment()
    except SystemExit as error:
        # Gunicorn restarts a worker that exits; a refused boot must stop instead.
        raise RuntimeError(str(error)) from None
    return app


if __name__ == '__main__':
    validate_dashboard_environment()
    app.run(host=os.environ.get('DASHBOARD_HOST', '0.0.0.0'), port=int(os.environ.get('DASHBOARD_PORT', 5002)),
            debug=False, load_dotenv=False, threaded=True)
