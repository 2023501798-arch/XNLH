"""
Agent Lifecycle & Relay Manager
===============================
Monitors context aging (compression counts >= 30), automatically triggers
handoff document generation, retires the old agent, and spawns the next-gen
agent to seamlessly inherit role tasks.
"""
import os
import uuid
from datetime import datetime, timezone
from agent_hub.db import get_connection, init_agent_db
from agent_hub.registry import AgentRegistry, TaskRegistry
from agent_hub.bus import MessageBus
from agent_hub.handoff import HandoffGenerator

class AgentLifecycleManager:
    """Agent 生命周期与无限轮换管理器"""

    def __init__(self, db_path=None, docs_dir=None):
        self.db_path = init_agent_db(db_path)
        self.agent_reg = AgentRegistry(db_path)
        self.task_reg = TaskRegistry(db_path)
        self.bus = MessageBus(db_path)
        self.handoff_gen = HandoffGenerator(db_path, docs_dir)

    def record_activity(self, agent_id: str, compression_increment: int = 1) -> tuple[int, bool]:
        """
        记录 Agent 活动或上下文压缩。
        返回 tuple: (更新后的压缩计数, 是否触发出场轮换门限)
        """
        new_count = self.agent_reg.increment_compression(agent_id, compression_increment)
        agent = self.agent_reg.get_agent(agent_id)
        if not agent:
            return new_count, False

        should_relay = new_count >= agent['max_compression_threshold']
        return new_count, should_relay

    def execute_relay_handoff(self, old_agent_id: str, custom_notes: str = "",
                              transcript_path: str = None) -> dict:
        """
        执行 Agent 退休与无缝轮换接棒的全过程：
        1. 检查并获取老 Agent。
        2. 生成岗位交接手册 Markdown。
        3. 标记老 Agent 为 RETIRED，归档轨迹。
        4. 注册新一代 Agent (Gen N+1)。
        5. 将老 Agent 负责的所有活动任务重定向指派给新 Agent。
        6. 发送交接通知消息。
        7. 返回新 Agent 信息与交接文档路径。
        """
        old_agent = self.agent_reg.get_agent(old_agent_id)
        if not old_agent:
            raise ValueError(f"Agent '{old_agent_id}' not found in registry.")

        role_id = old_agent['role_id']
        role_name = old_agent['role_name']
        curr_gen = old_agent['generation']
        next_gen = curr_gen + 1

        # 1. 生成交接文档
        handoff_doc_path = self.handoff_gen.generate_handoff_document(
            old_agent, next_gen, custom_notes=custom_notes
        )

        # 2. 标记老 Agent 为 RETIRED
        self.agent_reg.set_agent_status(old_agent_id, 'RETIRED', handoff_doc_path=handoff_doc_path)

        # 3. 归档日志记录
        archive_id = f"ARC_{role_id.upper()}_G{curr_gen}_{uuid.uuid4().hex[:6]}"
        now_str = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            conn.execute(
                """INSERT INTO archives 
                   (archive_id, agent_id, role_id, generation, transcript_path, handoff_summary, archived_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (archive_id, old_agent_id, role_id, curr_gen, transcript_path or "", handoff_doc_path, now_str)
            )
            conn.commit()

        # 4. 自动入职下一代 Agent (Gen N+1)
        new_agent_id = self.agent_reg.register_agent(
            role_id=role_id,
            role_name=role_name,
            generation=next_gen,
            max_compression_threshold=old_agent['max_compression_threshold']
        )
        new_agent = self.agent_reg.get_agent(new_agent_id)

        # 5. 重向指派所有未完成任务
        self.task_reg.reassign_tasks(old_agent_id, new_agent_id)

        # 6. 发送广播 / 交接消息通知总线
        notice_content = f"岗位 [{role_name}] 已完成代际接棒轮换。原 Agent {old_agent_id} (Gen {curr_gen}) 已退休归档。新任 Agent {new_agent_id} (Gen {next_gen}) 已无缝接管任务。岗位手册: {handoff_doc_path}"
        self.bus.send(old_agent_id, new_agent_id, "HANDOVER_NOTICE", notice_content)

        return {
            'old_agent_id': old_agent_id,
            'new_agent': new_agent,
            'handoff_doc_path': handoff_doc_path,
            'reassigned_tasks': self.task_reg.get_tasks_by_agent(new_agent_id)
        }

    def check_and_relay_if_needed(self, agent_id: str, custom_notes: str = "") -> dict | None:
        """检查 Agent 是否达到老化条件，若达到则自动触发无缝交接。"""
        agent = self.agent_reg.get_agent(agent_id)
        if not agent or agent['status'] != 'ACTIVE':
            return None

        if agent['compression_count'] >= agent['max_compression_threshold']:
            return self.execute_relay_handoff(agent_id, custom_notes=custom_notes)
        return None
