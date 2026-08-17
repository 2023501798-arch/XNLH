# -*- coding: utf-8 -*-

import os, sys, sqlite3, argparse
from datetime import datetime, timezone, timedelta

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def _default_db(name):
    d = os.environ.get('XNLH_DATA_DIR', '')
    if d: return os.path.join(d, name)
    for p in ['/opt/xnlh/data', 'd:/XNLH/data']:
        if os.path.exists(os.path.join(p, name)): return os.path.join(p, name)
    return os.path.join('/opt/xnlh/data', name)


def load_env(path):
    creds = {}
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, _, v = line.partition('=')
                    creds[k.strip()] = v.strip().strip(chr(34)).strip('')
    except OSError: pass
    return creds


def send_telegram(env_file, message):
    import requests
    env = load_env(env_file)
    token = os.environ.get('TELEGRAM_BOT_TOKEN') or env.get('TELEGRAM_BOT_TOKEN', '')
    chat_id = os.environ.get('TELEGRAM_CHAT_ID') or env.get('TELEGRAM_CHAT_ID', '')
    if not token or not chat_id:
        print('  (Telegram not configured)'); return
    try:
        requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat_id, 'text': message}, timeout=10)
    except Exception as e:
        print(f'  (Telegram failed: {e})')

def fetch_binance_income(env_file, days=7):
    import ccxt
    env = load_env(env_file)
    api_key = os.environ.get('BINANCE_API_KEY') or env.get('BINANCE_API_KEY', '')
    api_secret = os.environ.get('BINANCE_API_SECRET') or env.get('BINANCE_API_SECRET', '')
    if not api_key or not api_secret:
        print('  (Binance API not configured)'); return []
    ex = ccxt.binance({'apiKey': api_key, 'secret': api_secret,
        'enableRateLimit': True, 'options': {'defaultType': 'future'}})
    since = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000)
    all_income = []
    try:
        income = ex.fapiPrivateGetIncome({'startTime': since, 'limit': 1000})
        all_income.extend(income)
        while len(income) == 1000:
            last_ts = income[-1].get('time', since)
            income = ex.fapiPrivateGetIncome({'startTime': last_ts + 1, 'limit': 1000})
            all_income.extend(income)
    except Exception as e:
        print(f'  Binance income fetch failed: {e}'); return []
    result = []
    for item in all_income:
        sym = item.get('symbol', '').replace('USDT', '').replace('-', '').replace('/', '')
        result.append({'symbol': sym, 'incomeType': item.get('incomeType', ''),
            'amount': float(item.get('income', 0)),
            'time': datetime.fromtimestamp(int(item.get('time', 0)) / 1000, tz=timezone.utc).isoformat(),
            'tradeId': str(item.get('tradeId', ''))})
    return result


def load_local_trades(db_path, days=7):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        'SELECT trade_id, symbol, direction, entry_price, exit_price, '
        'entry_time, exit_time, exit_type, pnl, fee_total, funding_paid '
        'FROM trades WHERE exit_time IS NOT NULL AND exit_time > ? ORDER BY exit_time',
        (cutoff,)
    ).fetchall()
    conn.close()
    return rows

def reconcile(income, local_trades, threshold=0.5):
    drifts = []
    by_sym = {}
    for item in income:
        sym = item['symbol']
        if sym not in by_sym:
            by_sym[sym] = {'REALIZED_PNL': 0, 'FUNDING_FEE': 0, 'COMMISSION': 0, 'count': 0}
        t = item['incomeType']
        if t in by_sym[sym]: by_sym[sym][t] += item['amount']
        by_sym[sym]['count'] += 1
    local_by_sym = {}
    for row in local_trades:
        sym = row[1]
        if sym not in local_by_sym:
            local_by_sym[sym] = {'pnl': 0, 'fee': 0, 'funding': 0, 'count': 0}
        local_by_sym[sym]['pnl'] += row[8] or 0
        local_by_sym[sym]['fee'] += row[9] or 0
        local_by_sym[sym]['funding'] += row[10] or 0
        local_by_sym[sym]['count'] += 1
    all_syms = set(by_sym.keys()) | set(local_by_sym.keys())
    for sym in sorted(all_syms):
        ex = by_sym.get(sym, {'REALIZED_PNL': 0, 'FUNDING_FEE': 0, 'COMMISSION': 0, 'count': 0})
        lc = local_by_sym.get(sym, {'pnl': 0, 'fee': 0, 'funding': 0, 'count': 0})
        pnl_drift = abs(ex['REALIZED_PNL'] - lc['pnl'])
        fee_drift = abs(ex['COMMISSION'] - lc['fee'])
        fund_drift = abs(ex['FUNDING_FEE'] - (-lc['funding']))
        if pnl_drift > threshold or fee_drift > threshold or fund_drift > threshold:
            drifts.append({'symbol': sym, 'ex_pnl': ex['REALIZED_PNL'], 'lc_pnl': lc['pnl'],
                'ex_fee': ex['COMMISSION'], 'lc_fee': lc['fee'],
                'ex_fund': ex['FUNDING_FEE'], 'lc_fund': lc['funding'],
                'pnl_drift': pnl_drift, 'fee_drift': fee_drift, 'fund_drift': fund_drift,
                'ex_count': ex['count'], 'lc_count': lc['count']})
    return len(drifts) == 0, drifts

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=7)
    ap.add_argument('--auto', action='store_true')
    ap.add_argument('--db', default=_default_db('trading_log.db'))
    ap.add_argument('--env-file', default='/opt/xnlh/.env' if os.path.isdir('/opt/xnlh') else '.env')
    ap.add_argument('--threshold', type=float, default=0.5)
    args = ap.parse_args()
    print(f'=== Income Reconciliation (last {args.days} days) ===')
    income = fetch_binance_income(args.env_file, days=args.days)
    print(f'  Binance income records: {len(income)}')
    local = load_local_trades(args.db, days=args.days)
    print(f'  Local closed trades: {len(local)}')
    if not income and not local:
        print('  No data on either side.'); return
    ok, drifts = reconcile(income, local, threshold=args.threshold)
    if ok:
        print(f'  OK: No drift (threshold={args.threshold} USDT)')
    else:
        msg = f'DRIFT ({len(drifts)} symbols):'+chr(10)
        for d in drifts:
            msg += f'  {d["symbol"]}]: pnl {d["pnl_drift"]:.2f} fee {d["fee_drift"]:.2f} fund {d["fund_drift"]:.2f}'+chr(10)
            msg += f'    ex: pnl={d["ex_pnl"]:.2f} fee={d["ex_fee"]:.2f} fund={d["ex_fund"]:.2f} n={d["ex_count"]}]'+chr(10)
            msg += f'    lc: pnl={d["lc_pnl"]:.2f} fee={d["lc_fee"]:.2f} fund={d["lc_fund"]:.2f} n={d["lc_count"]}]'+chr(10)
        print(msg)
        if args.auto:
            send_telegram(args.env_file, 'XNLH Income DRIFT'+chr(10)+msg)


if __name__ == '__main__':
    main()
