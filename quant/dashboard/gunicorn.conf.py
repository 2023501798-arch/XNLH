"""One process owns the existing lazy public-price subscription; no preload/fork copy."""
import os
from pathlib import Path
from dotenv import load_dotenv

# Bind settings must see the same dedicated environment as the Flask factory.
# Never invoke Gunicorn/Flask auto-discovery of the trading .env.
load_dotenv(Path(__file__).resolve().parent.parent / '.env.dashboard')
load_dotenv('/opt/xnlh/.env.dashboard')
if os.environ.get('DASHBOARD_ENV_FILE'):
    load_dotenv(os.environ['DASHBOARD_ENV_FILE'])

bind = os.environ.get('DASHBOARD_HOST', '0.0.0.0') + ':' + os.environ.get('DASHBOARD_PORT', '5002')
workers = 1
worker_class = 'gthread'
threads = 4
preload_app = False
timeout = 60
graceful_timeout = 30
accesslog = '-'
errorlog = '-'
# Forwarding headers are not authoritative without an explicitly configured proxy.
forwarded_allow_ips = ''
limit_request_line = 4094
limit_request_fields = 50
limit_request_field_size = 4094


def on_starting(server):
    if server.cfg.workers != 1 or server.cfg.preload_app:
        raise RuntimeError('Dashboard requires one worker and preload_app=False')
