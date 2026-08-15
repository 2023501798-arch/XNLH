"""
Inter-Agent Communication Bus
==============================
Enables point-to-point and role-based message routing between agents based on agent_id or role_id.
"""
import uuid
from datetime import datetime, timezone
from agent_hub.db import get_connection, init_agent_db
from agent_hub.registry import AgentRegistry

class MessageBus:
    """Agent 间通信总线"""

    def __init__(self, db_path=None):
        self.db_path = init_agent_db(db_path)
        self.agent_reg = AgentRegistry(db_path)

    def send(self, sender_agent_id: str, receiver_id: str, msg_type: str, content: str) -> str:
        """
        发送消息给特定 Agent ID 或 职能 Role ID。
        如果 receiver_id 是 role_id，自动路由到该角色当前 ACTIVE 的 Agent。
        """
        target_agent_id = receiver_id
        # 检查 receiver_id 是否为 role_id
        active_agent = self.agent_reg.get_active_agent_by_role(receiver_id)
        if active_agent:
            target_agent_id = active_agent['agent_id']

        msg_id = f"MSG_{uuid.uuid4().hex[:8]}"
        now_str = datetime.now(timezone.utc).isoformat()

        with get_connection(self.db_path) as conn:
            conn.execute(
                """INSERT INTO messages 
                   (msg_id, sender_agent_id, receiver_agent_id, msg_type, content, read_status, sent_at)
                   VALUES (?, ?, ?, ?, ?, 0, ?)""",
                (msg_id, sender_agent_id, target_agent_id, msg_type, content, now_str)
            )
            conn.commit()
        return msg_id

    def receive_unread(self, agent_id: str) -> list[dict]:
        """拉取指定 Agent 所有未读消息，并自动标记为已读。"""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE receiver_agent_id = ? AND read_status = 0 ORDER BY sent_at ASC",
                (agent_id,)
            ).fetchall()

            messages = [dict(r) for r in rows]
            if messages:
                msg_ids = [m['msg_id'] for m in messages]
                placeholders = ', '.join(['?'] * len(msg_ids))
                conn.execute(f"UPDATE messages SET read_status = 1 WHERE msg_id IN ({placeholders})", msg_ids)
                conn.commit()

            return messages

    def get_conversation_history(self, agent1_id: str, agent2_id: str, limit: int = 50) -> list[dict]:
        """获取两个 Agent 之间的通信记录。"""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM messages 
                   WHERE (sender_agent_id = ? AND receiver_agent_id = ?)
                      OR (sender_agent_id = ? AND receiver_agent_id = ?)
                   ORDER BY sent_at ASC LIMIT ?""",
                (agent1_id, agent2_id, agent2_id, agent1_id, limit)
            ).fetchall()
            return [dict(r) for r in rows]
