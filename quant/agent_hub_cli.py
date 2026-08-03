"""
Agent Hub CLI
=============
管理 Agent 生命周期、任务注册、消息总线、交接退休的一站式命令行工具。

支持 --role-id 自动查找当前 ACTIVE Agent，无需手动指定 --agent-id。

用法示例:
  # 自动查找 ACTIVE Agent (推荐)
  python agent_hub_cli.py status     --role-id QUANT_ANALYST
  python agent_hub_cli.py heartbeat  --role-id QUANT_ANALYST
  python agent_hub_cli.py retire     --role-id QUANT_ANALYST --notes "修复了Bug，系统已稳定"
  python agent_hub_cli.py inbox      --role-id QUANT_ANALYST

  # 手动指定 agent-id (兼容旧用法)
  python agent_hub_cli.py register   --role-id QUANT_ANALYST --role-name "量化分析师"
  python agent_hub_cli.py task add   --role-id QUANT_ANALYST --title "修复实盘信号偏差"
  python agent_hub_cli.py task done  --task-id TASK_QUANT_ANALYST_abc123
  python agent_hub_cli.py task list  --role-id QUANT_ANALYST
  python agent_hub_cli.py send       --from QUANT_ANALYST_G1_xxx --to RISK_MONITOR --msg "信号已校准"
  python agent_hub_cli.py list-agents
  python agent_hub_cli.py list-archives
"""
import sys
import os
import argparse
import json

sys.stdout.reconfigure(encoding='utf-8')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), 'data'))

from agent_hub import (
    init_agent_db, AgentRegistry, TaskRegistry,
    MessageBus, HandoffGenerator, AgentLifecycleManager
)
from agent_hub.db import get_connection


def _resolve_agent_id(args) -> str:
    """从 --agent-id 或 --role-id 解析出 agent_id。优先使用 --agent-id，否则自动查找 ACTIVE Agent。"""
    if getattr(args, 'agent_id', None):
        return args.agent_id
    role_id = getattr(args, 'role_id', None)
    if not role_id:
        print("❌ 必须指定 --agent-id 或 --role-id")
        sys.exit(1)
    reg = AgentRegistry()
    agent = reg.get_active_agent_by_role(role_id)
    if not agent:
        print(f"❌ 岗位 {role_id} 当前无 ACTIVE Agent，请先 register。")
        sys.exit(1)
    return agent['agent_id']


def cmd_register(args):
    reg = AgentRegistry()
    aid = reg.register_agent(
        role_id=args.role_id,
        role_name=args.role_name,
        generation=args.generation,
        max_compression_threshold=args.threshold
    )
    print(f"✅ Agent 注册成功: {aid}")
    print(f"   岗位: {args.role_name} ({args.role_id}) | Gen {args.generation} | 退休门限: {args.threshold} 轮")


def cmd_status(args):
    agent_id = _resolve_agent_id(args)
    reg = AgentRegistry()
    agent = reg.get_agent(agent_id)
    if not agent:
        print(f"❌ 未找到 Agent: {agent_id}")
        return
    task_reg = TaskRegistry()
    tasks = task_reg.get_tasks_by_agent(agent_id)
    active = [t for t in tasks if t['status'] in ('PENDING', 'IN_PROGRESS', 'PAUSED')]
    done   = [t for t in tasks if t['status'] == 'COMPLETED']
    print(f"\n=== Agent 状态面板: {agent_id} ===")
    print(f"  岗位:    {agent['role_name']} ({agent['role_id']})")
    print(f"  代际:    Gen {agent['generation']}")
    print(f"  状态:    {agent['status']}")
    print(f"  上下文轮数: {agent['compression_count']} / {agent['max_compression_threshold']}")
    print(f"  活跃任务: {len(active)} 笔  |  已完成: {len(done)} 笔")
    if active:
        print("\n  --- 活跃任务 ---")
        for t in active:
            print(f"    [{t['priority']}] {t['task_id']}: {t['title']}  ({t['status']})")
            if t['progress_summary']:
                print(f"       └─ 进展: {t['progress_summary']}")


def cmd_heartbeat(args):
    """每次上下文压缩/对话轮结束时调用，自动计数并触发退休轮换。"""
    agent_id = _resolve_agent_id(args)
    lm = AgentLifecycleManager()
    count, should_relay = lm.record_activity(agent_id, args.delta)
    print(f"  上下文轮数 +{args.delta} → {count} 轮")
    if should_relay:
        print(f"⚠️  已达退休门限！自动触发无缝交接...")
        result = lm.execute_relay_handoff(agent_id, custom_notes=args.notes or "")
        print(f"✅ 交接完成: 新 Agent {result['new_agent']['agent_id']} (Gen {result['new_agent']['generation']}) 已接棒")
        print(f"   交接手册: {result['handoff_doc_path']}")
    else:
        agent = AgentRegistry().get_agent(agent_id)
        remaining = agent['max_compression_threshold'] - count
        print(f"✅ 心跳记录完毕，距离退休还剩 {remaining} 轮")


def cmd_retire(args):
    agent_id = _resolve_agent_id(args)
    lm = AgentLifecycleManager()
    result = lm.execute_relay_handoff(agent_id, custom_notes=args.notes or "")
    print(f"✅ Agent {agent_id} 已退休归档")
    print(f"   新任 Agent: {result['new_agent']['agent_id']} (Gen {result['new_agent']['generation']})")
    print(f"   交接手册路径: {result['handoff_doc_path']}")
    if result['reassigned_tasks']:
        print(f"   已移交未完成任务: {len(result['reassigned_tasks'])} 笔")


def cmd_task_add(args):
    reg = TaskRegistry()
    task_id = reg.create_task(
        title=args.title,
        role_id=args.role_id,
        priority=args.priority,
        assigned_agent_id=args.agent_id or None
    )
    print(f"✅ 任务创建成功: {task_id}")
    print(f"   标题: {args.title} | 优先级: {args.priority}")


def cmd_task_update(args):
    reg = TaskRegistry()
    deliverables = json.loads(args.deliverables) if args.deliverables else None
    reg.update_task_progress(
        task_id=args.task_id,
        progress_summary=args.progress or "",
        deliverables=deliverables,
        status=args.status or None
    )
    print(f"✅ 任务 {args.task_id} 进展已更新")


def cmd_task_done(args):
    reg = TaskRegistry()
    reg.update_task_progress(task_id=args.task_id, progress_summary="任务完成", status='COMPLETED')
    print(f"✅ 任务 {args.task_id} 已标记为 COMPLETED")


def cmd_task_list(args):
    reg = TaskRegistry()
    if args.agent_id:
        tasks = reg.get_tasks_by_agent(args.agent_id)
        print(f"=== Agent {args.agent_id} 任务列表 ===")
    else:
        tasks = reg.get_active_tasks_by_role(args.role_id)
        print(f"=== 岗位 {args.role_id} 活跃任务列表 ===")
    if not tasks:
        print("  (无任务)")
        return
    for t in tasks:
        print(f"  [{t['priority']}] {t['task_id']}: {t['title']}  ({t['status']})")
        if t['progress_summary']:
            print(f"       └─ 进展: {t['progress_summary']}")


def cmd_send(args):
    bus = MessageBus()
    msg_id = bus.send(
        sender_agent_id=args.sender,
        receiver_id=args.receiver,
        msg_type=args.msg_type,
        content=args.msg
    )
    print(f"✅ 消息已发送: {msg_id}")


def cmd_inbox(args):
    agent_id = _resolve_agent_id(args)
    bus = MessageBus()
    msgs = bus.receive_unread(agent_id)
    if not msgs:
        print(f"📭 {agent_id} 当前无未读消息")
        return
    print(f"📬 {agent_id} 收到 {len(msgs)} 条未读消息:")
    for m in msgs:
        print(f"  [{m['msg_type']}] 发件人: {m['sender_agent_id']} | 时间: {m['sent_at']}")
        print(f"    内容: {m['content']}")
        print()


def cmd_list_agents(args):
    db_path = init_agent_db()
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM agents ORDER BY created_at DESC").fetchall()
    if not rows:
        print("  (无已注册 Agent)")
        return
    print(f"=== 所有已注册 Agent ({len(rows)} 条) ===")
    for r in rows:
        r = dict(r)
        print(f"  {r['agent_id']:<35} | 岗位: {r['role_name']:<15} | Gen {r['generation']} | 状态: {r['status']:<10} | 轮数: {r['compression_count']}/{r['max_compression_threshold']}")


def cmd_list_archives(args):
    db_path = init_agent_db()
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM archives ORDER BY archived_at DESC LIMIT 20").fetchall()
    if not rows:
        print("  (无历史归档)")
        return
    print(f"=== 最近 20 条退休归档记录 ===")
    for r in rows:
        r = dict(r)
        print(f"  {r['archive_id']:<30} | 岗位: {r['role_id']:<20} | Gen {r['generation']} | 归档时间: {r['archived_at']}")


def cmd_whoami(args):
    """显示当前每个岗位的 ACTIVE Agent。"""
    db_path = init_agent_db()
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM agents WHERE status = 'ACTIVE' ORDER BY role_id, generation DESC"
        ).fetchall()
    if not rows:
        print("  (当前无 ACTIVE Agent)")
        return
    print(f"=== 当前 ACTIVE Agent ({len(rows)} 条) ===")
    for r in rows:
        r = dict(r)
        remaining = r['max_compression_threshold'] - r['compression_count']
        print(f"  岗位: {r['role_id']:<20} | Agent: {r['agent_id']:<35} | Gen {r['generation']} | 轮数: {r['compression_count']}/{r['max_compression_threshold']} (剩 {remaining})")


def main():
    parser = argparse.ArgumentParser(description='XNLH Agent Hub CLI')
    sub = parser.add_subparsers(dest='command')

    # register
    p = sub.add_parser('register', help='注册新 Agent')
    p.add_argument('--role-id', required=True)
    p.add_argument('--role-name', required=True)
    p.add_argument('--generation', type=int, default=1)
    p.add_argument('--threshold', type=int, default=30, help='自动退休的上下文压缩轮数门限')

    # status — 支持 --agent-id 或 --role-id
    p = sub.add_parser('status', help='查看 Agent 状态与任务面板')
    p.add_argument('--agent-id', default=None, help='Agent ID (与 --role-id 二选一)')
    p.add_argument('--role-id', default=None, help='岗位 ID, 自动查找当前 ACTIVE Agent')

    # heartbeat — 支持 --agent-id 或 --role-id
    p = sub.add_parser('heartbeat', help='记录对话轮活动，达到门限自动退休轮换')
    p.add_argument('--agent-id', default=None, help='Agent ID (与 --role-id 二选一)')
    p.add_argument('--role-id', default=None, help='岗位 ID, 自动查找当前 ACTIVE Agent')
    p.add_argument('--delta', type=int, default=1, help='本次增加的压缩计数')
    p.add_argument('--notes', default='', help='退休时的额外交接备注')

    # retire — 支持 --agent-id 或 --role-id
    p = sub.add_parser('retire', help='手动触发 Agent 退休与无缝交接')
    p.add_argument('--agent-id', default=None, help='Agent ID (与 --role-id 二选一)')
    p.add_argument('--role-id', default=None, help='岗位 ID, 自动查找当前 ACTIVE Agent')
    p.add_argument('--notes', default='', help='交接备注')

    # task add
    p_task = sub.add_parser('task', help='任务管理')
    tsub = p_task.add_subparsers(dest='task_cmd')

    pt = tsub.add_parser('add')
    pt.add_argument('--role-id', required=True)
    pt.add_argument('--title', required=True)
    pt.add_argument('--priority', default='MEDIUM', choices=['HIGH', 'MEDIUM', 'LOW'])
    pt.add_argument('--agent-id', default=None, help='若指定则跳过自动 ACTIVE 查找')

    pt = tsub.add_parser('update')
    pt.add_argument('--task-id', required=True)
    pt.add_argument('--progress', default='')
    pt.add_argument('--status', default=None, choices=['PENDING', 'IN_PROGRESS', 'PAUSED', 'COMPLETED', 'FAILED'])
    pt.add_argument('--deliverables', default=None, help='JSON 数组，如 \'["path/to/file"]\' ')

    pt = tsub.add_parser('done')
    pt.add_argument('--task-id', required=True)

    pt = tsub.add_parser('list')
    pt.add_argument('--role-id', default=None)
    pt.add_argument('--agent-id', default=None)

    # send
    p = sub.add_parser('send', help='向 Agent 或 Role 发送消息')
    p.add_argument('--from', dest='sender', required=True)
    p.add_argument('--to', dest='receiver', required=True)
    p.add_argument('--msg', required=True, help='消息内容')
    p.add_argument('--msg-type', default='STATUS_UPDATE')

    # inbox — 支持 --agent-id 或 --role-id
    p = sub.add_parser('inbox', help='查看 Agent 未读消息')
    p.add_argument('--agent-id', default=None, help='Agent ID (与 --role-id 二选一)')
    p.add_argument('--role-id', default=None, help='岗位 ID, 自动查找当前 ACTIVE Agent')

    # list-agents
    sub.add_parser('list-agents', help='列出全部已注册 Agent')

    # list-archives
    sub.add_parser('list-archives', help='列出退休归档历史')

    # whoami — 新增: 显示当前所有 ACTIVE Agent
    sub.add_parser('whoami', help='显示当前每个岗位的 ACTIVE Agent')

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    dispatch = {
        'register': cmd_register,
        'status': cmd_status,
        'heartbeat': cmd_heartbeat,
        'retire': cmd_retire,
        'send': cmd_send,
        'inbox': cmd_inbox,
        'list-agents': cmd_list_agents,
        'list-archives': cmd_list_archives,
        'whoami': cmd_whoami,
    }

    if args.command == 'task':
        if not args.task_cmd:
            p_task.print_help()
            return
        task_dispatch = {
            'add': cmd_task_add,
            'update': cmd_task_update,
            'done': cmd_task_done,
            'list': cmd_task_list,
        }
        task_dispatch[args.task_cmd](args)
    else:
        dispatch[args.command](args)


if __name__ == '__main__':
    main()
