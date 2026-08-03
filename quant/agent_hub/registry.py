"""
Agent & Task Registry Manager
=============================
Handles registration of active agents, task assignment, progress updates,
and task reallocation upon agent retirement.
"""
import uuid
import json
from datetime import datetime, timezone
from agent_hub.db import get_connection, init_agent_db

class AgentRegistry:
    """Agent 员工注册表 API"""

    def __init__(self, db_path=None):
        self.db_path = init_agent_db(db_path)

    def register_agent(self, role_id: str, role_name: str, generation: int = 1,
                       max_compression_threshold: int = 30) -> str:
        """注册一个新 Agent 实例。"""
        now_str = datetime.now(timezone.utc).isoformat()
        agent_id = f"{role_id.upper()}_G{generation}_{uuid.uuid4().hex[:6]}"

        with get_connection(self.db_path) as conn:
            conn.execute(
                """INSERT INTO agents 
                   (agent_id, role_id, role_name, generation, status, compression_count, 
                    max_compression_threshold, created_at)
                   VALUES (?, ?, ?, ?, 'ACTIVE', 0, ?, ?)""",
                (agent_id, role_id, role_name, generation, max_compression_threshold, now_str)
            )
            conn.commit()
        return agent_id

    def get_agent(self, agent_id: str) -> dict | None:
        """获取特定 Agent 的注册信息。"""
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
            return dict(row) if row else None

    def get_active_agent_by_role(self, role_id: str) -> dict | None:
        """获取特定职能角色当前 ACTIVE 的最新 Agent。"""
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                """SELECT * FROM agents 
                   WHERE role_id = ? AND status = 'ACTIVE' 
                   ORDER BY generation DESC, created_at DESC LIMIT 1""",
                (role_id,)
            ).fetchone()
            return dict(row) if row else None

    def increment_compression(self, agent_id: str, delta: int = 1) -> int:
        """增加上下文压缩/轮数计数，返回更新后的总数。"""
        with get_connection(self.db_path) as conn:
            conn.execute(
                "UPDATE agents SET compression_count = compression_count + ? WHERE agent_id = ?",
                (delta, agent_id)
            )
            conn.commit()
            row = conn.execute("SELECT compression_count FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
            return row['compression_count'] if row else 0

    def set_agent_status(self, agent_id: str, status: str, handoff_doc_path: str = None):
        """更新 Agent 状态 (ACTIVE, HANDOVER, RETIRED)。"""
        now_str = datetime.now(timezone.utc).isoformat() if status == 'RETIRED' else None
        with get_connection(self.db_path) as conn:
            if status == 'RETIRED':
                conn.execute(
                    "UPDATE agents SET status = ?, retired_at = ?, handoff_doc_path = ? WHERE agent_id = ?",
                    (status, now_str, handoff_doc_path, agent_id)
                )
            else:
                conn.execute(
                    "UPDATE agents SET status = ?, handoff_doc_path = ? WHERE agent_id = ?",
                    (status, handoff_doc_path, agent_id)
                )
            conn.commit()


class TaskRegistry:
    """任务注册表 API"""

    def __init__(self, db_path=None):
        self.db_path = init_agent_db(db_path)
        self.agent_reg = AgentRegistry(db_path)

    def create_task(self, title: str, role_id: str, priority: str = 'MEDIUM',
                    assigned_agent_id: str = None) -> str:
        """创建一个新任务并指派给对应岗位的 Agent。"""
        if not assigned_agent_id:
            active_agent = self.agent_reg.get_active_agent_by_role(role_id)
            if not active_agent:
                raise ValueError(f"No active agent registered for role '{role_id}'. Register an agent first.")
            assigned_agent_id = active_agent['agent_id']

        task_id = f"TASK_{role_id.upper()}_{uuid.uuid4().hex[:6]}"
        now_str = datetime.now(timezone.utc).isoformat()

        with get_connection(self.db_path) as conn:
            conn.execute(
                """INSERT INTO tasks 
                   (task_id, title, role_id, assigned_agent_id, status, priority, progress_summary, deliverables, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'IN_PROGRESS', ?, '', '[]', ?, ?)""",
                (task_id, title, role_id, assigned_agent_id, priority, now_str, now_str)
            )
            conn.commit()
        return task_id

    def update_task_progress(self, task_id: str, progress_summary: str,
                             deliverables: list = None, status: str = None):
        """更新任务的最新进展、产物与状态。"""
        now_str = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            updates = ["progress_summary = ?", "updated_at = ?"]
            params = [progress_summary, now_str]

            if deliverables is not None:
                updates.append("deliverables = ?")
                params.append(json.dumps(deliverables))

            if status is not None:
                updates.append("status = ?")
                params.append(status)

            params.append(task_id)
            conn.execute(f"UPDATE tasks SET {', '.join(updates)} WHERE task_id = ?", params)
            conn.commit()

    def get_tasks_by_agent(self, agent_id: str) -> list[dict]:
        """获取特定 Agent 当前负责的所有任务。"""
        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM tasks WHERE assigned_agent_id = ?", (agent_id,)).fetchall()
            return [dict(r) for r in rows]

    def get_active_tasks_by_role(self, role_id: str) -> list[dict]:
        """获取特定职能未完成的所有活动任务。"""
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE role_id = ? AND status IN ('PENDING', 'IN_PROGRESS', 'PAUSED')",
                (role_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def reassign_tasks(self, old_agent_id: str, new_agent_id: str):
        """在 Agent 退休时，将其名下所有未完成任务转交给新 Agent。"""
        now_str = datetime.now(timezone.utc).isoformat()
        with get_connection(self.db_path) as conn:
            conn.execute(
                """UPDATE tasks 
                   SET assigned_agent_id = ?, updated_at = ? 
                   WHERE assigned_agent_id = ? AND status IN ('PENDING', 'IN_PROGRESS', 'PAUSED')""",
                (new_agent_id, now_str, old_agent_id)
            )
            conn.commit()
