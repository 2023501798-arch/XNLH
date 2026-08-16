#!/usr/bin/env python3
"""
generate_living_state.py — 自动生成 LIVING_STATE.md
=====================================================
SSH 到服务器抓取实时系统状态 (权益/持仓/交易/服务/RegimeGate),
读取本地 Agent 信息和最近决策记录, 生成 quant/LIVING_STATE.md。

用法: python scripts/generate_living_state.py
"""
import os
import sqlite3
import subprocess
from datetime import datetime, timezone

# ── 配置 ──────────────────────────────────────────────────────────────────────
SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER_IP = '43.160.193.84'
TRADING_DB = '/opt/xnlh/data/trading_log.db'
INITIAL_CAPITAL = 1000.0  # dual_mode_1h v2.0 初始资金 (旧 547.4 为 OI 时代残留)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(BASE_DIR, 'LIVING_STATE.md')
AGENT_DB = os.path.join(BASE_DIR, '..', 'data', 'agent_system.db')
DECISIONS_PATH = os.path.join(BASE_DIR, 'docs', 'DECISIONS.md')


# ── SSH 辅助函数 ──────────────────────────────────────────────────────────────
def _ssh_sql(query: str) -> str:
    # Use double quotes for shell wrapper — SQL queries use single quotes for string literals
    cmd = [
        'ssh', '-i', SSH_KEY, '-o', 'ConnectTimeout=8', '-o', 'StrictHostKeyChecking=no',
        f'ubuntu@{SERVER_IP}',
        f'sqlite3 {TRADING_DB} "{query}"'
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return result.stdout.strip() if result.returncode == 0 else ''
    except Exception:
        return ''


def _ssh_cmd(cmd_str: str) -> str:
    cmd = [
        'ssh', '-i', SSH_KEY, '-o', 'ConnectTimeout=8', '-o', 'StrictHostKeyChecking=no',
        f'ubuntu@{SERVER_IP}', cmd_str
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return result.stdout.strip() if result.returncode == 0 else ''
    except Exception:
        return ''


# ── 数据抓取 ──────────────────────────────────────────────────────────────────
def fetch_equity() -> dict:
    raw = _ssh_sql('SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1;')
    if not raw:
        return {'equity': None, 'capital': INITIAL_CAPITAL}
    try:
        return {'equity': float(raw), 'capital': INITIAL_CAPITAL}
    except (ValueError, IndexError):
        return {'equity': None, 'capital': INITIAL_CAPITAL}


def fetch_trade_stats() -> dict:
    raw = _ssh_sql(
        "SELECT COUNT(*), SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN pnl<=0 THEN 1 ELSE 0 END), COALESCE(SUM(pnl),0) "
        "FROM trades WHERE exit_price IS NOT NULL AND pnl IS NOT NULL "
        "AND trade_id NOT LIKE 'RECON_%' "
        "AND symbol IN ('HYPE','ZEC','ETH');"
    )
    parts = raw.split('|') if raw else []
    if len(parts) == 4:
        try:
            total = int(parts[0])
            wins = int(parts[1])
            losses = int(parts[2])
            pnl = round(float(parts[3]), 2)
            return {
                'closed_trades': total, 'wins': wins, 'losses': losses,
                'realized_pnl': pnl,
                'win_rate': round(wins / max(total, 1) * 100, 1)
            }
        except (ValueError, IndexError):
            pass
    return {'closed_trades': 0, 'wins': 0, 'losses': 0, 'realized_pnl': 0, 'win_rate': 0}


def fetch_positions() -> list:
    raw = _ssh_sql('SELECT symbol,side,quantity,entry_price FROM shadow_positions WHERE quantity > 0;')
    positions = []
    if raw:
        for line in raw.strip().split('\n'):
            cols = line.split('|')
            if len(cols) >= 4:
                positions.append({
                    'symbol': cols[0], 'side': cols[1],
                    'size': cols[2], 'entry_price': cols[3]
                })
    return positions


def fetch_recent_trades(limit=5) -> list:
    raw = _ssh_sql(
        f"SELECT symbol,direction,entry_price,exit_price,exit_type,pnl_pct,ts "
        f"FROM trades WHERE exit_price IS NOT NULL AND trade_id NOT LIKE 'RECON_%' "
        f"ORDER BY rowid DESC LIMIT {limit};"
    )
    trades = []
    if raw:
        for line in raw.strip().split('\n'):
            cols = line.split('|')
            if len(cols) >= 7:
                trades.append({
                    'symbol': cols[0], 'direction': cols[1],
                    'entry_price': cols[2], 'exit_price': cols[3],
                    'exit_type': cols[4], 'pnl_pct': cols[5],
                    'ts': cols[6][:16] if cols[6] else '-'
                })
    return trades


def fetch_services() -> str:
    raw = _ssh_cmd('systemctl is-active xnlh-real xnlh-data xnlh-dashboard 2>/dev/null; echo "---"; systemctl is-active xnlh-oi-monitor.timer 2>/dev/null')
    return raw if raw else 'unavailable'


def fetch_regime_gate() -> str:
    raw = _ssh_sql('SELECT symbol,state,activity,ic_7d,ic_smooth FROM regime_gate_state;')
    return raw if raw else '(no data)'


def fetch_disk_usage() -> str:
    raw = _ssh_cmd('df -h / | tail -1')
    return raw if raw else 'unavailable'


# ── 本地数据 ──────────────────────────────────────────────────────────────────
def fetch_active_agent() -> str:
    if not os.path.exists(AGENT_DB):
        return '(agent_system.db not found)'
    try:
        conn = sqlite3.connect(AGENT_DB, timeout=5)
        r = conn.execute(
            "SELECT agent_id, role_name, generation FROM agents WHERE status='ACTIVE' ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        conn.close()
        if r:
            return f"{r[1]} ({r[0]}) Gen{r[2]}"
        return '(no active agent)'
    except Exception:
        return '(query failed)'


def fetch_recent_decisions(n=3) -> list:
    if not os.path.exists(DECISIONS_PATH):
        return []
    with open(DECISIONS_PATH, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    decisions = []
    current = []
    for line in lines:
        if line.strip().startswith('### ') and current:
            decisions.append(''.join(current).strip())
            current = [line]
        else:
            current.append(line)
    if current:
        decisions.append(''.join(current).strip())
    return decisions[-n:] if decisions else []


# ── 生成 Markdown ─────────────────────────────────────────────────────────────
def generate():
    now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    print(f'[generate_living_state] Fetching system state at {now_str}...')

    equity = fetch_equity()
    stats = fetch_trade_stats()
    positions = fetch_positions()
    recent_trades = fetch_recent_trades()
    services = fetch_services()
    regime_gate = fetch_regime_gate()
    disk = fetch_disk_usage()
    agent = fetch_active_agent()
    decisions = fetch_recent_decisions()

    eq = equity['equity']
    cap = equity['capital']
    if eq is not None:
        pnl = eq - cap
        pnl_pct = (pnl / cap * 100) if cap > 0 else 0
        drawdown = ((max(cap, eq) - eq) / max(cap, eq) * 100) if eq > 0 else 0
    else:
        pnl = pnl_pct = drawdown = 0

    lines = []
    lines.append('<!-- AUTO-GENERATED by scripts/generate_living_state.py -->')
    lines.append(f'<!-- 最后生成: {now_str} -->')
    lines.append('')
    lines.append('# LIVING_STATE.md — 系统实时状态')
    lines.append('')
    lines.append(f'> 自动生成 | {now_str}')
    lines.append('')

    # 系统摘要
    lines.append('## 系统摘要')
    lines.append('')
    if eq is not None:
        lines.append(f'| 指标 | 值 |')
        lines.append(f'|------|-----|')
        lines.append(f'| 当前权益 | {eq:.2f} USDT |')
        lines.append(f'| 起始资金 | {cap:.2f} USDT |')
        lines.append(f'| 累计 PnL | {pnl:+.2f} USDT ({pnl_pct:+.1f}%) |')
        lines.append(f'| 回撤 | {drawdown:.2f}% |')
        lines.append(f'| 已平仓交易 | {stats["closed_trades"]} 笔 ({stats["wins"]}胜/{stats["losses"]}负, 胜率 {stats["win_rate"]}%) |')
        lines.append(f'| 已实现 PnL | {stats["realized_pnl"]} USDT |')
        lines.append(f'| Active Agent | {agent} |')
    else:
        lines.append('> ⚠️ 服务器不可达, 无法获取实时数据。请手动 SSH 检查。')
    lines.append('')

    # 服务状态
    lines.append('## 服务状态')
    lines.append('')
    lines.append('```')
    lines.append(services)
    lines.append('```')
    lines.append('')

    # 磁盘
    lines.append('## 磁盘使用')
    lines.append('```')
    lines.append(disk)
    lines.append('```')
    lines.append('')

    # 当前持仓
    lines.append('## 当前持仓')
    lines.append('')
    if positions:
        lines.append('| Symbol | Side | Size | Entry Price |')
        lines.append('|--------|------|------|-------------|')
        for p in positions:
            lines.append(f"| {p['symbol']} | {p['side']} | {p['size']} | {p['entry_price']} |")
    else:
        lines.append('无持仓')
    lines.append('')

    # RegimeGate
    lines.append('## RegimeGate 状态')
    lines.append('```')
    lines.append(regime_gate)
    lines.append('```')
    lines.append('')

    # 最近交易
    lines.append('## 最近5笔交易')
    lines.append('')
    if recent_trades:
        lines.append('| Symbol | Dir | Entry | Exit | Type | PnL% | Time |')
        lines.append('|--------|-----|-------|------|------|------|------|')
        for t in recent_trades:
            lines.append(f"| {t['symbol']} | {t['direction']} | {t['entry_price']} | {t['exit_price']} | {t['exit_type']} | {t['pnl_pct']} | {t['ts']} |")
    else:
        lines.append('无最近交易')
    lines.append('')

    # 最近决策
    lines.append('## 最近决策记录 (DECISIONS.md)')
    lines.append('')
    if decisions:
        for d in decisions:
            lines.append(d)
            lines.append('')
    else:
        lines.append('(无决策记录)')
    lines.append('')

    # 写文件
    content = '\n'.join(lines)
    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f'[generate_living_state] Written to {OUTPUT_PATH}')
    return content


if __name__ == '__main__':
    generate()
