# -*- coding: utf-8 -*-
"""
OOS 对照器 — 实盘 vs 回测反事实 + 30 笔门禁
=============================================
用途: 注资后持续运行, 回答 OI 教训的核心问题 — "实盘是否还在按回测的假设工作"。

机制:
  1. 从 trading_log.db 读全部已平仓实盘交易
  2. 每笔交易定位其信号 bar, 用 K线构造"回测反事实" (信号 bar open 入场, 3H 持有口径
     — P# 修复 (2026-08-22 回炉): 库内 ts=bar 开盘时刻, 实盘 entry_time≈入场 bar 开盘, 原"下一根 open"系统性晚一根)
     — 与回测引擎同一时序契约
  3. 逐笔对比 live pnl vs 反事实, 输出追踪偏差
  4. 满 30 笔后评估预注册门禁 (判据在跑出结果之前定义, 见 DECISIONS.md)

门禁判据 (预注册, 2026-08-16):
  - GO  : live 方向性均值 > 0 且 空头子集均值 > -0.5% (alpha 所在先死 → 预警位)
  - STOP: live 方向性均值 < 0 (30 笔) → 停机重审, 不许加过滤器事后找理由

用法:
  python oos_parity.py [--db d:/XNLH/data/trading_log.db] [--market d:/XNLH/data/alpha_os.db]
  python oos_parity.py --auto   # 服务器 cron 模式: <30 笔静默退出, 满 30 笔自动跑+Telegram 推送判定
                                # (判定不变只推一次, 去重标记存 shadow_state.oos_gate_last_alert)
"""
import os
import sys
import sqlite3
import argparse
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# P# 修复 (2026-08-22 回炉): shadow_state 访问收口 trading/state.py (get/set_value), 禁止再直写
from trading.state import get_value, set_value

GATE_N = 30
GATE_ALERT_KEY = 'oos_gate_last_alert'


def load_trades(db):
    con = sqlite3.connect(db)
    df = pd.read_sql(
        "SELECT trade_id, symbol, direction, entry_price, exit_price, entry_time, "
        "exit_time, exit_type, pnl, pnl_pct FROM trades "
        "WHERE exit_time IS NOT NULL AND pnl IS NOT NULL "
        "AND exit_type NOT IN ('reconciliation', 'pending_reconciliation') "
        "ORDER BY entry_time", con)
    con.close()
    return df


def load_klines(market_db, symbols):
    con = sqlite3.connect(market_db)
    frames = {}
    for sym in symbols:
        df = pd.read_sql('SELECT ts, open, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts',
                         con, params=[sym])
        if not df.empty:
            df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
            frames[sym] = df.reset_index(drop=True)
    con.close()
    return frames


def counterfactual(klines, entry_time, direction, hold=3):
    """回测反事实: 入场 bar = entry_time 所在 bar (库内 ts=bar 开盘时刻, 实盘 entry_time≈该 bar 开盘),
    该 bar open 入场, hold 根 close 出场。"""
    d = 1 if str(direction).upper() == 'LONG' else -1
    et = pd.to_datetime(entry_time, format='mixed', utc=True)
    idx = klines['ts'].searchsorted(et, side='right') - 1   # entry_time 所在/最近的前一根 bar (ts=开盘时刻)
    if idx < 0:                                              # P# 防御 (2026-08-22 回炉): entry_time 早于全部 K线时无入场 bar 可用
        return None
    e_idx = idx                                              # P# 修复 (2026-08-22 回炉): 反事实自信号 bar 本身 open 入场, 原 idx+1 系统性晚一根
    x_idx = min(e_idx + hold - 1, len(klines) - 1)
    if e_idx >= len(klines) or x_idx < e_idx:                # P# 修复 (2026-08-22 回炉): 守卫随 e_idx=idx 同步
        return None
    entry = klines.loc[e_idx, 'open']
    exit_ = klines.loc[x_idx, 'close']
    if entry <= 0:
        return None
    return d * (exit_ / entry - 1)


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
        print('  (Telegram 未配置, 判定仅打印)')
        return
    try:
        requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                      json={'chat_id': chat_id, 'text': message}, timeout=10)
    except Exception as e:
        print(f'  (Telegram 发送失败: {e})')


def gate_dedup(db, signature):
    """判定签名去重: 与上次推送相同则返回 False, 不同则记录并返回 True。
    签名只取判定本身 (GO/SHORTS_WARN/STOP), 不掺样本数 — 判定未变而样本数变化时不重复推送。
    P# 修复 (2026-08-22 回炉): 同步说明 signature 语义。"""
    # P# 修复 (2026-08-22 回炉): 直写 shadow_state 改经 trading/state.py 类型化访问器 (键常量 GATE_ALERT_KEY 不变);
    # db 取 basename 交由 get_db_path 按标准布局解析 (与引擎写入同一 trading_log.db)
    db_name = os.path.basename(db)
    last = get_value(db_name, GATE_ALERT_KEY)
    if last == signature:
        return False
    set_value(db_name, GATE_ALERT_KEY, signature)
    return True


def _default_db(name):
    d = os.environ.get('XNLH_DATA_DIR', '')
    if d:
        return os.path.join(d, name)
    for p in ['/opt/xnlh/data', 'd:/XNLH/data']:
        if os.path.exists(os.path.join(p, name)):
            return os.path.join(p, name)
    return os.path.join('/opt/xnlh/data', name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=_default_db('trading_log.db'))
    ap.add_argument('--market', default=_default_db('alpha_os.db'))
    ap.add_argument('--auto', action='store_true', help='cron mode: 30 trades auto gate+Telegram')
    ap.add_argument('--env-file', default='/opt/xnlh/.env' if os.path.isdir('/opt/xnlh') else '.env')
    args = ap.parse_args()

    trades = load_trades(args.db)
    if trades.empty:
        print('无已平仓实盘交易 — 引擎待命或刚注资。OOS 对照将在首笔平仓后可用。')
        return
    klines = load_klines(args.market, trades.symbol.unique().tolist())

    rows = []
    for _, t in trades.iterrows():
        kl = klines.get(t.symbol)
        cf = counterfactual(kl, t.entry_time, t.direction) if kl is not None else None
        rows.append({'symbol': t.symbol, 'dir': t.direction,
                     'exit_type': t.exit_type, 'live': t.pnl_pct / 100.0,
                     'cf': cf, 'diff': (t.pnl_pct / 100.0 - cf) if cf is not None else None})
    cmp = pd.DataFrame(rows)

    print('=' * 78)
    print(f'  OOS 对照 | 已平仓 {len(cmp)} 笔 | 门禁阈值 N={GATE_N}')
    print('=' * 78)
    have_cf = cmp.dropna(subset=['cf'])
    print(f"  live 方向性均值  {cmp['live'].mean():+.3%}   胜率 {(cmp['live'] > 0).mean():.0%}")
    if len(have_cf):
        print(f"  反事实均值       {have_cf['cf'].mean():+.3%}   (n={len(have_cf)} 可对照)")
        print(f"  追踪偏差均值     {have_cf['diff'].mean():+.3%}  "
              f"(live−cf, 含费用/滑点/出场差异)")
    shorts = cmp[cmp.dir.str.upper() == 'SHORT']
    if len(shorts):
        print(f"  空头子集 (alpha 所在): n={len(shorts)} 均值 {shorts['live'].mean():+.3%} "
              f"胜率 {(shorts['live'] > 0).mean():.0%}")

    print('-' * 78)
    verdict, verdict_line = None, ''
    if len(cmp) < GATE_N:
        print(f'  ⏳ 样本 {len(cmp)}/{GATE_N} — 门禁未激活, 继续积累 (期间不动参数)')
        print(f'     预注册判据: GO = 均值>0 且 空头>-0.5% | STOP = 均值<0 (满 30 笔)')
    else:
        m, sm = cmp['live'].mean(), (shorts['live'].mean() if len(shorts) else 0)
        if m < 0:
            verdict = 'STOP'
            verdict_line = f'🛑 STOP — live 方向性均值 {m:+.3%} < 0: 停机重审 (预注册判据, 禁止事后加过滤器)'
        elif len(shorts) >= 10 and sm < -0.005:
            verdict = 'SHORTS_WARN'
            verdict_line = f'⚠ 空头子集失效 (alpha 先死, n={len(shorts)} 均值 {sm:+.3%}) — 减半仓位观察, 复核后决定'
        else:
            verdict = 'GO'
            verdict_line = f'✅ GO — 均值 {m:+.3%} > 0, 空头 {sm:+.3%}: 继续运行'
        print(f'  {verdict_line}')
    print('=' * 78)

    if args.auto and verdict is not None:
        signature = verdict   # P# 修复 (2026-08-22 回炉): 签名不掺样本数 — 同一判定下 n 增长不再触发重复推送
        if gate_dedup(args.db, signature):
            msg = (f'🎯 XNLH 30笔门禁判定 ({len(cmp)} 笔已平仓)\n{verdict_line}\n'
                   f'live 均值 {cmp["live"].mean():+.3%} | 胜率 {(cmp["live"] > 0).mean():.0%} | '
                   f'完整报表: 服务器 /opt/xnlh/data/logs/oos_gate.log')
            print('\n[auto] 推送 Telegram 判定...')
            send_telegram(args.env_file, msg)
        else:
            print(f'\n[auto] 判定 {verdict} 与上次相同, 不重复推送')


if __name__ == '__main__':
    main()
