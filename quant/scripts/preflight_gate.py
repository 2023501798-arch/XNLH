# -*- coding: utf-8 -*-
"""
preflight_gate.py - XNLH Preflight Gate
13:30 UTC auto-run via cron.
Checks: services / balance / TradFi-Perps / market data / freshness.
Result saved to trading_log.db.shadow_state.
Engine reads preflight_passed before signal generation.
"""
import os, sys, sqlite3, subprocess, json
from datetime import datetime, timezone

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def _default_db(name):
    d = os.environ.get('XNLH_DATA_DIR', '')
    if d:
        return os.path.join(d, name)
    for p in ['/opt/xnlh/data', 'd:/XNLH/data']:
        if os.path.exists(os.path.join(p, name)):
            return os.path.join(p, name)
    return os.path.join('/opt/xnlh/data', name)


def load_env(path):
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
    import requests
    env = load_env(env_file)
    token = os.environ.get('TELEGRAM_BOT_TOKEN') or env.get('TELEGRAM_BOT_TOKEN', '')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID') or env.get('TELEGRAM_CHAT_ID', '')
    if not token or not chat_id:
        print('  (Telegram not configured)')
        return False
    try:
        r = requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat_id, 'text': message},
            timeout=10,
        )
        return r.status_code == 200
    except Exception as e:
        print(f'  (Telegram failed: {e})')
        return False


def check_services():
    checks = []
    for svc in ['xnlh-real', 'xnlh-data', 'xnlh-dashboard']:
        try:
            r = subprocess.run(
                ['systemctl', 'is-active', svc],
                capture_output=True, text=True, timeout=5,
            )
            ok = r.stdout.strip() == 'active'
            checks.append((svc, ok, r.stdout.strip()))
        except Exception as e:
            checks.append((svc, False, str(e)))
    return checks


def check_balance(env_file):
    import ccxt
    env = load_env(env_file)
    api_key = os.environ.get('BINANCE_API_KEY') or env.get('BINANCE_API_KEY', '')
    api_secret = os.environ.get('BINANCE_API_SECRET') or env.get('BINANCE_API_SECRET', '')
    if not api_key or not api_secret:
        return False, 0.0, 'API not configured'
    ex = ccxt.binance({
        'apiKey': api_key,
        'secret': api_secret,
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
    })
    try:
        bal = ex.fetch_balance()
        free = float(bal.get('free', {}).get('USDT', 0))
        return free > 0, free, f'free={free:.2f} USDT'
    except Exception as e:
        return False, 0.0, str(e)


def check_tradfi_agreement(env_file, symbol='SNDK'):
    import ccxt
    env = load_env(env_file)
    api_key = os.environ.get('BINANCE_API_KEY') or env.get('BINANCE_API_KEY', '')
    api_secret = os.environ.get('BINANCE_API_SECRET') or env.get('BINANCE_API_SECRET', '')
    if not api_key or not api_secret:
        return False, 'API not configured'
    ex = ccxt.binance({
        'apiKey': api_key,
        'secret': api_secret,
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
    })
    try:
        ccxt_sym = f'{symbol}/USDT:USDT'
        ticker = ex.fetch_ticker(ccxt_sym)
        price = float(ticker['last'])
        try:
            order = ex.create_limit_buy_order(ccxt_sym, 1, price * 0.5)
        except Exception as e:
            err_str = str(e)
            if '-4411' in err_str:
                return False, 'TradFi-Perps agreement not signed (-4411)'
            return None, f'Order rejected (non-4411): {err_str[:100]}'
        try:
            ex.cancel_order(order['id'], ccxt_sym)
        except Exception:
            pass
        return True, 'Agreement OK (test order placed + cancelled)'
    except Exception as e:
        return None, f'Check error: {str(e)[:100]}'


def check_market_data(db_path, symbols):
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return [(s, False, 'DB not found') for s in symbols]
    conn = sqlite3.connect(db_path)
    results = []
    for sym in symbols:
        try:
            r = conn.execute(
                'SELECT COUNT(*) FROM ohlcv_1h WHERE symbol=?', (sym,)
            ).fetchone()
            ok = r[0] > 100
            results.append((sym, ok, f'rows={r[0]}'))
        except Exception as e:
            results.append((sym, False, str(e)))
    conn.close()
    return results


def check_data_freshness(db_path, symbols):
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return [(s, False, 'DB not found') for s in symbols]
    # Only check freshness during US market hours (14:30-21:00 UTC = 9:30-16:00 ET)
    # Outside trading hours, data won't update - skip to avoid false alarms
    now_utc = datetime.now(timezone.utc)
    utc_hour = now_utc.hour + now_utc.minute / 60.0
    is_trading_hours = 14.5 <= utc_hour < 21.0 and now_utc.weekday() < 5
    if not is_trading_hours:
        return [(s, True, 'non-trading hours (skipped)') for s in symbols]
    conn = sqlite3.connect(db_path)
    results = []
    now_ts = datetime.now(timezone.utc).timestamp()
    for sym in symbols:
        try:
            r = conn.execute(
                'SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=?', (sym,)
            ).fetchone()
            if r[0] is None:
                results.append((sym, False, 'no data'))
                continue
            ts_str = r[0]
            # ts is TEXT, could be ISO format or epoch
            try:
                ts = float(ts_str)
                if ts > 1e12:
                    ts = ts / 1000
            except ValueError:
                from datetime import datetime as _dt
                ts = _dt.fromisoformat(ts_str.replace('Z', '+00:00')).timestamp()
            except Exception:
                results.append((sym, False, f'parse error: {ts_str[:20]}'))
                continue
            age_h = (now_ts - ts) / 3600
            ok = age_h < 2.0
            results.append((sym, ok, f'age={age_h:.1f}h'))
        except Exception as e:
            results.append((sym, False, str(e)))
    conn.close()
    return results


def save_result(db_path, passed, detail):
    tl_db = db_path.replace('alpha_os.db', 'trading_log.db')
    if not os.path.exists(tl_db) or os.path.getsize(tl_db) == 0:
        print(f'  WARNING: trading_log.db not found at {tl_db}')
        return
    conn = sqlite3.connect(tl_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        'INSERT OR REPLACE INTO shadow_state (key, value) VALUES (?, ?)',
        ('preflight_passed', json.dumps({'passed': passed, 'ts': now_iso})),
    )
    conn.execute(
        'INSERT OR REPLACE INTO shadow_state (key, value) VALUES (?, ?)',
        ('preflight_detail', json.dumps(detail, ensure_ascii=False)),
    )
    conn.commit()
    conn.close()
    print(f'  [DB] preflight_passed={passed} saved to {tl_db}')


def main():
    import argparse
    parser = argparse.ArgumentParser(description='XNLH Preflight Gate')
    parser.add_argument('--env-file', default='/opt/xnlh/.env')
    parser.add_argument('--db', default=None)
    parser.add_argument('--symbols', default='SNDK,SPCX')
    parser.add_argument('--auto', action='store_true')
    parser.add_argument('--skip-tradfi', action='store_true')
    args = parser.parse_args()

    db_path = args.db or _default_db('alpha_os.db')
    symbols = [s.strip() for s in args.symbols.split(',') if s.strip()]

    sep = '=' * 60
    print(f'\n{sep}')
    print(f'  XNLH Preflight Gate - {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")} UTC')
    print(f'{sep}')
    print(f'  DB: {db_path}')
    print(f'  Symbols: {symbols}')
    print(f'  Env: {args.env_file}')
    print()

    all_passed = True
    detail = {'ts': datetime.now(timezone.utc).isoformat(), 'checks': []}

    # 1. Services
    print('[1/5] Checking systemd services...')
    for name, ok, info in check_services():
        tag = 'OK' if ok else 'FAIL'
        print(f'  [{tag}] {name}: {info}')
        detail['checks'].append({'category': 'service', 'name': name, 'ok': ok, 'info': info})
        if not ok:
            all_passed = False
    print()

    # 2. Balance
    print('[2/5] Checking Binance balance...')
    bal_ok, bal_val, bal_info = check_balance(args.env_file)
    tag = 'OK' if bal_ok else 'FAIL'
    print(f'  [{tag}] Balance: {bal_info}')
    detail['checks'].append({'category': 'balance', 'ok': bal_ok, 'info': bal_info})
    if not bal_ok:
        all_passed = False
    print()

    # 3. TradFi-Perps
    if args.skip_tradfi:
        print('[3/5] Skipping TradFi-Perps agreement check (--skip-tradfi)')
        detail['checks'].append({'category': 'tradfi', 'ok': True, 'info': 'skipped'})
    else:
        print('[3/5] Checking TradFi-Perps agreement...')
        tfi_ok, tfi_info = check_tradfi_agreement(args.env_file)
        if tfi_ok is True:
            tag = 'OK'
        elif tfi_ok is False:
            tag = 'FAIL'
            all_passed = False
        else:
            tag = 'WARN'
        print(f'  [{tag}] TradFi: {tfi_info}')
        detail['checks'].append({'category': 'tradfi', 'ok': tfi_ok is True, 'info': tfi_info})
    print()

    # 4. Market data
    print('[4/5] Checking market data integrity...')
    for name, ok, info in check_market_data(db_path, symbols):
        tag = 'OK' if ok else 'FAIL'
        print(f'  [{tag}] {name}: {info}')
        detail['checks'].append({'category': 'market_data', 'name': name, 'ok': ok, 'info': info})
        if not ok:
            all_passed = False
    print()

    # 5. Freshness
    print('[5/5] Checking data freshness...')
    for name, ok, info in check_data_freshness(db_path, symbols):
        tag = 'OK' if ok else 'FAIL'
        print(f'  [{tag}] {name}: {info}')
        detail['checks'].append({'category': 'freshness', 'name': name, 'ok': ok, 'info': info})
        if not ok:
            all_passed = False
    print()

    print(sep)
    verdict = 'ALL PASSED' if all_passed else 'FAILED - TRADING HALTED'
    print(f'  Verdict: {verdict}')
    print(sep)

    save_result(db_path, all_passed, detail)

    if not all_passed and args.auto:
        failed = [c for c in detail['checks'] if not c.get('ok')]
        msg_lines = ['XNLH Preflight Gate FAILED', '']
        for c in failed:
            name_str = c.get('name', '')
            msg_lines.append(f'[{c["category"]}] {name_str}: {c["info"]}')
        msg_lines.append('')
        msg_lines.append('Trading will be halted until preflight passes.')
        send_telegram(args.env_file, '\n'.join(msg_lines))

    return 0 if all_passed else 1


if __name__ == '__main__':
    sys.exit(main())
