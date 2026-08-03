"""
Agent Hub Database Schema
=========================
Manages SQLite tables for:
- agents: Agent Registry
- tasks: Task Directory
- messages: Inter-Agent Communication Bus
- archives: Retired Agent Transcript & Handoff Archives
"""
import os
import sqlite3
from datetime import datetime, timezone

def _get_db_path(db_path=None):
    if db_path is not None:
        return db_path
    base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, 'agent_system.db')

def get_connection(db_path=None):
    path = _get_db_path(db_path)
    conn = sqlite3.connect(path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn

def init_agent_db(db_path=None):
    """Initialize agent system tables if they do not exist."""
    path = _get_db_path(db_path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    with get_connection(path) as conn:
        # 1. agents 表: 员工注册表
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agents (
                agent_id TEXT PRIMARY KEY,
                role_id TEXT NOT NULL,
                role_name TEXT NOT NULL,
                generation INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'ACTIVE', -- ACTIVE, HANDOVER, RETIRED
                compression_count INTEGER NOT NULL DEFAULT 0,
                max_compression_threshold INTEGER NOT NULL DEFAULT 30,
                created_at TEXT NOT NULL,
                retired_at TEXT,
                handoff_doc_path TEXT
            )
        """)

        # 2. tasks 表: 任务注册表
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                role_id TEXT NOT NULL,
                assigned_agent_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING', -- PENDING, IN_PROGRESS, PAUSED, COMPLETED, FAILED
                priority TEXT NOT NULL DEFAULT 'MEDIUM', -- HIGH, MEDIUM, LOW
                progress_summary TEXT DEFAULT '',
                deliverables TEXT DEFAULT '[]', -- JSON array of file paths
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (assigned_agent_id) REFERENCES agents(agent_id)
            )
        """)

        # 3. messages 表: Agent 通信总线
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                msg_id TEXT PRIMARY KEY,
                sender_agent_id TEXT NOT NULL,
                receiver_agent_id TEXT NOT NULL, -- Target Agent ID or Role ID
                msg_type TEXT NOT NULL, -- TASK_ASSIGN, STATUS_UPDATE, QUERY, RESPONSE, HANDOVER_NOTICE
                content TEXT NOT NULL,
                read_status INTEGER NOT NULL DEFAULT 0, -- 0=unread, 1=read
                sent_at TEXT NOT NULL
            )
        """)

        # 4. archives 表: 历史轨迹与退休交接归档
        conn.execute("""
            CREATE TABLE IF NOT EXISTS archives (
                archive_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL,
                role_id TEXT NOT NULL,
                generation INTEGER NOT NULL,
                transcript_path TEXT,
                handoff_summary TEXT NOT NULL,
                archived_at TEXT NOT NULL
            )
        """)
        conn.commit()
    return path
