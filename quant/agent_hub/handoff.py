"""
Handoff Document Generator
==========================
Generates automated handover documents (岗位交接手册) when an agent retires due to context aging.
Automatically fetches live system state (equity, positions, trade stats) from the trading DB
and embeds it in the handoff document for seamless context transfer.
"""
import os
import re
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from agent_hub.registry import AgentRegistry, TaskRegistry

# ── 系统实时状态抓取 ──────────────────────────────────────────────

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER_IP = '43.160.193.84'
TRADING_DB = '/opt/xnlh/data/trading_log.db'
INITIAL_CAPITAL = 547.4


def _ssh_sql(query: str) -> str:
    """通过 SSH 在服务器上执行单条 SQLite 查询，返回 stdout 文本。失败时返回空字符串。"""
    cmd = [
        'ssh', '-i', SSH_KEY, '-o', 'ConnectTimeout=5', '-o', 'StrictHostKeyChecking=no',
        f'ubuntu@{SERVER_IP}',
        f'sqlite3 {TRADING_DB} \'{query}\''
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return result.stdout.strip() if result.returncode == 0 else ''
    except Exception:
        return ''


def _ssh_cmd(cmd_str: str) -> str:
    """通过 SSH 执行任意 shell 命令。"""
    cmd = [
        'ssh', '-i', SSH_KEY, '-o', 'ConnectTimeout=5', '-o', 'StrictHostKeyChecking=no',
        f'ubuntu@{SERVER_IP}', cmd_str
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return result.stdout.strip() if result.returncode == 0 else ''
    except Exception:
        return ''


def fetch_live_system_state() -> dict:
    """
    抓取实盘系统的实时状态快照，用于嵌入交接文档。
    如果服务器不可达，返回带 unavailable 标记的 dict。
    """
    state = {'available': False}

    # 当前权益
    equity_str = _ssh_sql('SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1;')
    if not equity_str:
        return state
    try:
        state['equity'] = float(equity_str)
    except ValueError:
        return state

    # 已平仓交易统计
    stats_raw = _ssh_sql(
        "SELECT COUNT(*), SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN pnl<=0 THEN 1 ELSE 0 END), COALESCE(SUM(pnl),0) "
        "FROM trades WHERE exit_price IS NOT NULL AND pnl IS NOT NULL "
        "AND trade_id NOT LIKE 'RECON_%';"
    )
    parts = stats_raw.split('|') if stats_raw else []
    if len(parts) == 4:
        try:
            state['closed_trades'] = int(parts[0])
            state['wins'] = int(parts[1])
            state['losses'] = int(parts[2])
            state['realized_pnl'] = round(float(parts[3]), 2)
            state['win_rate'] = round(state['wins'] / max(state['closed_trades'], 1) * 100, 1)
        except (ValueError, IndexError):
            pass

    # 当前持仓
    positions_raw = _ssh_sql('SELECT symbol,side,size,entry_price FROM shadow_positions;')
    positions = []
    if positions_raw:
        for line in positions_raw.strip().split('\n'):
            cols = line.split('|')
            if len(cols) >= 4:
                positions.append({
                    'symbol': cols[0],
                    'side': cols[1],
                    'size': cols[2],
                    'entry_price': cols[3],
                })
    state['positions'] = positions

    # 服务状态
    services_raw = _ssh_cmd('systemctl is-active xnlh-real xnlh-data xnlh-dashboard')
    state['services'] = services_raw if services_raw else 'unavailable'

    # 回撤计算
    peak = max(INITIAL_CAPITAL, state.get('equity', INITIAL_CAPITAL))
    state['drawdown_pct'] = round((peak - state['equity']) / peak * 100, 2) if 'equity' in state else 0
    state['initial_capital'] = INITIAL_CAPITAL
    state['fetched_at'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    state['available'] = True
    return state


def _format_live_state_section(state: dict) -> list[str]:
    """将实时状态 dict 格式化为 Markdown 行列表。"""
    lines = []
    if not state.get('available'):
        lines.append("> ⚠️ 服务器不可达，无法获取实时状态快照。请手动 SSH 检查。")
        lines.append('')
        return lines

    lines.append(f"- **抓取时间**: {state.get('fetched_at', 'N/A')}")
    lines.append(f"- **当前权益**: {state.get('equity', 'N/A')} USDT")
    lines.append(f"- **起始资金**: {state.get('initial_capital', 547.4)} USDT")
    lines.append(f"- **回撤**: {state.get('drawdown_pct', 'N/A')}%")
    lines.append(
        f"- **已平仓交易**: {state.get('closed_trades', 'N/A')} 笔 "
        f"({state.get('wins', 'N/A')} 胜 / {state.get('losses', 'N/A')} 负, "
        f"胜率 {state.get('win_rate', 'N/A')}%)"
    )
    lines.append(f"- **已实现 PnL**: {state.get('realized_pnl', 'N/A')} USDT")

    positions = state.get('positions', [])
    if positions:
        pos_strs = [f"{p['symbol']} {p['side'].upper()} {p['size']}@{p['entry_price']}" for p in positions]
        lines.append(f"- **当前持仓**: {', '.join(pos_strs)}")
    else:
        lines.append("- **当前持仓**: 无")

    lines.append(f"- **服务状态**: `{state.get('services', 'N/A')}`")
    lines.append('')
    return lines


class HandoffGenerator:
    """交接文档生成器"""

    def __init__(self, db_path=None, docs_dir=None):
        self.agent_reg = AgentRegistry(db_path)
        self.task_reg = TaskRegistry(db_path)
        if docs_dir is None:
            base = os.path.dirname(os.path.abspath(__file__))
            docs_dir = os.path.join(base, '..', 'docs', 'handoffs')
        self.docs_dir = os.path.abspath(docs_dir)
        os.makedirs(self.docs_dir, exist_ok=True)

    def generate_handoff_document(self, old_agent: dict, next_generation: int,
                                  custom_notes: str = "") -> str:
        """
        根据老 Agent 的任务与进度自动生成 Markdown 格式的岗位交接文档。
        自动抓取实盘系统实时状态 (权益、持仓、交易统计) 嵌入文档。
        返回生成的文档绝对路径。
        """
        role_id = old_agent['role_id']
        role_name = old_agent['role_name']
        old_agent_id = old_agent['agent_id']
        curr_gen = old_agent['generation']

        # 获取该 Agent 负责的所有任务
        tasks = self.task_reg.get_tasks_by_agent(old_agent_id)

        now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
        doc_name = f"{role_id}_Gen{curr_gen}_to_Gen{next_generation}.md"
        doc_path = os.path.join(self.docs_dir, doc_name)

        active_tasks = [t for t in tasks if t['status'] in ('PENDING', 'IN_PROGRESS', 'PAUSED')]
        completed_tasks = [t for t in tasks if t['status'] == 'COMPLETED']

        # 抓取实时系统状态
        live_state = fetch_live_system_state()

        content = []
        content.append(f"# 📋 {role_name} ({role_id}) 岗位交接与延续手册 (Gen {curr_gen} → Gen {next_generation})\n")
        content.append(f"- **前任 Agent ID**: `{old_agent_id}`")
        content.append(f"- **退休代数**: Gen {curr_gen}")
        content.append(f"- **接棒代数**: Gen {next_generation}")
        content.append(f"- **退休原因**: 上下文压缩/轮数次数超限（{old_agent['compression_count']} 次 >= {old_agent['max_compression_threshold']} 次上限）")
        content.append(f"- **交接生成时间**: {now_str}")
        content.append("\n---\n")

        # ── 实时系统状态快照 ──
        content.append("## 0. 📊 实时系统状态快照 (Auto-Fetched)")
        content.append("")
        content.extend(_format_live_state_section(live_state))
        content.append("---\n")

        content.append("## 1. 📌 活跃进行中任务 (Active Tasks)")
        if active_tasks:
            for t in active_tasks:
                deliverables = json.loads(t['deliverables']) if t['deliverables'] else []
                content.append(f"### 🔹 [{t['priority']}] {t['title']} (`{t['task_id']}`)")
                content.append(f"- **任务状态**: `{t['status']}`")
                content.append(f"- **最新进展**: {t['progress_summary'] or '无详细记录'}")
                if deliverables:
                    content.append(f"- **现有交付物**: {', '.join(f'`{d}`' for d in deliverables)}")
                content.append(f"- **最后更新时间**: {t['updated_at']}")
                content.append("")
        else:
            content.append("当前无未完成活动任务。\n")

        content.append("## 2. ✅ 已完成任务历史 (Completed Milestones)")
        if completed_tasks:
            for t in completed_tasks:
                content.append(f"- `{t['task_id']}`: **{t['title']}** (完成时间: {t['updated_at']})")
            content.append("")
        else:
            content.append("暂无已完成里程碑。\n")

        content.append("## 3. 🧠 岗位经验与注意事项 (Gotchas & Context)")
        if custom_notes:
            content.append(custom_notes)
        else:
            content.append("- 新任 Agent 无需读取前任数百轮长对话日志，本交接手册包含完整现场与接棒依据。")
            content.append("- 核心数据库与系统状态统一维持在 `data/` 目录下。")
            content.append("- 请接棒 Agent 遵循系统规则，优先推进上述活跃任务。")
            content.append("- 服务器 SSH: `ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84`")
            content.append("- 面板地址: `http://43.160.193.84:5002`")
            content.append("- 凭证存于服务器 `/opt/xnlh/.env`，切勿硬编码到文档或代码中。")

        content.append("\n---\n")
        content.append("*本交接手册由 Agent Hub 自动生成，旧 Agent 原始对话轨迹已完整归档入库可做历史溯源。*")

        doc_text = '\n'.join(content)
        with open(doc_path, 'w', encoding='utf-8') as f:
            f.write(doc_text)

        # ── 滚动归档: 保留最近2代, 更早的移入 archive/ ──
        self._archive_old_handoffs(keep_generations=2)

        return doc_path

    def _archive_old_handoffs(self, keep_generations: int = 2):
        """
        扫描 docs/handoffs/ 目录下所有 Gen*_to_Gen*.md 文件,
        按代数排序, 保留最近 keep_generations 代, 更早的移入 docs/handoffs/archive/。
        """
        archive_dir = os.path.join(self.docs_dir, 'archive')
        os.makedirs(archive_dir, exist_ok=True)

        # 匹配格式: ROLE_ID_Gen{N}_to_Gen{M}.md
        pattern = re.compile(r'Gen(\d+)_to_Gen(\d+)\.md$', re.IGNORECASE)
        handoff_files = []
        for fname in os.listdir(self.docs_dir):
            if fname.endswith('.md') and not os.path.isdir(os.path.join(self.docs_dir, fname)):
                m = pattern.search(fname)
                if m:
                    from_gen = int(m.group(1))
                    to_gen = int(m.group(2))
                    handoff_files.append((from_gen, to_gen, fname))

        if len(handoff_files) <= keep_generations:
            return  # 不需要归档

        # 按 to_gen 降序排序 (最新的在前)
        handoff_files.sort(key=lambda x: x[1], reverse=True)

        # 保留前 keep_generations 个, 其余移入 archive/
        for from_gen, to_gen, fname in handoff_files[keep_generations:]:
            src = os.path.join(self.docs_dir, fname)
            dst = os.path.join(archive_dir, fname)
            if os.path.exists(src):
                shutil.move(src, dst)
                print(f'[handoff] Archived old handoff: {fname} → archive/')
