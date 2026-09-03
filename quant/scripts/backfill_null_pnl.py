"""订正 exit_type='reconciliation' 且 pnl=NULL 的历史空账 (2026-09-03)。

根因: 启动对账旧版 UPDATE 只写 exit_price/exit_time/exit_type, 从不计算 pnl。
本脚本按 SAMSUNG 幽灵账修复同款防护从交易所取真实平仓成交 (since=入场时间
+ 过滤入场 fill + ±2s 聚合拆单 + 加权均价), 方向感知计算净额 pnl (双边费,
入场腿 0.05% 估算兜底), 回填 trades 行。

用法 (服务器上, 与引擎同 venv):
    sudo /opt/xnlh/venv/bin/python /tmp/backfill_null_pnl.py   # 或对应 python
"""
import os
import shutil
import sqlite3
from datetime import datetime, timezone

try:
    from dotenv import load_dotenv
    load_dotenv('/opt/xnlh/.env')
except Exception:
    pass

import ccxt

DB = '/opt/xnlh/data/trading_log.db'
BACKUP = DB + '.pre_nullfix_20260903'


def to_ms(s):
    try:
        dt = datetime.fromisoformat(str(s).replace(' ', 'T'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except Exception:
        return 0


def main():
    if not os.path.exists(BACKUP):
        shutil.copy(DB, BACKUP)
        print(f"[backup] {BACKUP}")

    ex = ccxt.binance({
        'apiKey': os.getenv('BINANCE_API_KEY'),
        'secret': os.getenv('BINANCE_API_SECRET'),
        'options': {'defaultType': 'future'},
        'enableRateLimit': True,
    })

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT trade_id, symbol, direction, entry_price, entry_time, exit_price, exit_time "
        "FROM trades WHERE pnl IS NULL AND exit_type='reconciliation' ORDER BY entry_time"
    ).fetchall()
    print(f"[scan] NULL-pnl reconciliation rows: {len(rows)}")

    for r in rows:
        print(f"\nBEFORE {r['trade_id']} {r['symbol']} {r['direction']} "
              f"entry={r['entry_price']} exit={r['exit_price']} @{r['exit_time']}")
        entry_ms = to_ms(r['entry_time'])
        market = f"{r['symbol']}/USDT:USDT"
        kw = {'limit': 50}
        if entry_ms:
            kw['since'] = entry_ms - 2000
        try:
            trades = ex.fetch_my_trades(market, **kw)
        except Exception as e:
            print(f"  SKIP {r['trade_id']}: fetch failed: {e}")
            continue
        trades = sorted(trades, key=lambda t: t.get('timestamp', 0) or 0, reverse=True)
        if entry_ms:
            trades = [t for t in trades if (t.get('timestamp', 0) or 0) >= entry_ms]
        if not trades:
            print(f"  SKIP {r['trade_id']}: no closing fills after entry — leave as-is")
            continue

        exit_ts = trades[0].get('timestamp', 0) or 0
        split = [t for t in trades if abs((t.get('timestamp', 0) or 0) - exit_ts) <= 2000]
        qty = sum(t.get('amount') or 0 for t in split)
        px = (sum((t.get('price') or 0) * (t.get('amount') or 0) for t in split) / qty
              if qty > 0 else (trades[0].get('price') or 0))
        fee = sum((t.get('fee') or {}).get('cost', 0) or 0 for t in split)
        exit_iso = datetime.fromtimestamp(exit_ts / 1000, tz=timezone.utc).isoformat() if exit_ts else r['exit_time']

        entry_price = r['entry_price'] or 0
        sign = 1 if str(r['direction']).upper() == 'LONG' else -1
        if entry_price > 0 and qty > 0:
            fee_est = entry_price * qty * 0.0005 + fee
            pnl = sign * (px - entry_price) * qty - fee_est
            pnl_pct = pnl / (entry_price * qty)
        else:
            print(f"  SKIP {r['trade_id']}: entry_price/qty unavailable — leave as-is")
            continue

        conn.execute(
            "UPDATE trades SET exit_price=?, exit_time=?, pnl=?, pnl_pct=? WHERE trade_id=?",
            (px, exit_iso, pnl, pnl_pct, r['trade_id'])
        )
        print(f"  AFTER  exit={px:.4f} @{exit_iso} qty={qty:.4f} fee={fee:.4f} "
              f"pnl={pnl:+.4f} ({pnl_pct:+.5f})")

    conn.commit()
    n = conn.execute(
        "SELECT COUNT(*) FROM trades WHERE pnl IS NULL AND exit_type='reconciliation'"
    ).fetchone()[0]
    print(f"\n[done] remaining NULL-pnl reconciliation rows: {n}")
    conn.close()


if __name__ == '__main__':
    main()
