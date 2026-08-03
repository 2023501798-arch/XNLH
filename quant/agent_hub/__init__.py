"""
Agent Hub — Agent Lifecycle & Inter-Agent Relay System
======================================================
Provides Agent Registry, Task Directory, Inter-Agent Message Bus,
and automatic 30-compression-count Handoff & Retirement Infrastructure.
"""

from agent_hub.db import init_agent_db
from agent_hub.registry import AgentRegistry, TaskRegistry
from agent_hub.bus import MessageBus
from agent_hub.handoff import HandoffGenerator
from agent_hub.lifecycle import AgentLifecycleManager

__all__ = [
    'init_agent_db',
    'AgentRegistry',
    'TaskRegistry',
    'MessageBus',
    'HandoffGenerator',
    'AgentLifecycleManager',
]
