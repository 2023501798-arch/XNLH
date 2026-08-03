"""
Automated Integration Tests for Agent Hub
==========================================
Tests:
1. Agent & Task Registration
2. Inter-Agent Communication Bus
3. Handoff Document Generation
4. Automatic Context Aging (>30) & Infinite Relay Retirement Flow
"""
import os
import sys
import shutil
import tempfile
import gc

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
sys.path.insert(0, '/opt/xnlh')

from agent_hub.db import init_agent_db
from agent_hub.registry import AgentRegistry, TaskRegistry
from agent_hub.bus import MessageBus
from agent_hub.handoff import HandoffGenerator
from agent_hub.lifecycle import AgentLifecycleManager

def test_full_agent_lifecycle_and_relay():
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_agent_system.db")
    docs_dir = os.path.join(temp_dir, "handoffs")

    try:
        # 1. 注册 Gen 1 量化分析师 Agent
        agent_reg = AgentRegistry(db_path)
        gen1_id = agent_reg.register_agent(
            role_id="quant_analyst",
            role_name="量化分析师",
            generation=1,
            max_compression_threshold=30
        )
        assert gen1_id.startswith("QUANT_ANALYST_G1_")
        gen1_info = agent_reg.get_agent(gen1_id)
        assert gen1_info['status'] == 'ACTIVE'
        assert gen1_info['compression_count'] == 0

        # 2. 创建并分配任务
        task_reg = TaskRegistry(db_path)
        task1_id = task_reg.create_task(
            title="优化 6H OIV 信号参数",
            role_id="quant_analyst",
            priority="HIGH",
            assigned_agent_id=gen1_id
        )
        task2_id = task_reg.create_task(
            title="审核实盘引擎出场精度",
            role_id="quant_analyst",
            priority="MEDIUM",
            assigned_agent_id=gen1_id
        )

        task_reg.update_task_progress(
            task1_id,
            progress_summary="已完成 2026 年 1-7 月全量回测对账，复利回报 +5573%",
            deliverables=["backtest_cli.py", "backtest/engine.py"],
            status="IN_PROGRESS"
        )

        tasks_g1 = task_reg.get_tasks_by_agent(gen1_id)
        assert len(tasks_g1) == 2

        # 3. Agent 间通信测试
        bus = MessageBus(db_path)
        risk_agent_id = agent_reg.register_agent("risk_controller", "风控员", generation=1)

        msg_id = bus.send(gen1_id, risk_agent_id, "QUERY", "请确认止损系数是否设为 5%")
        assert msg_id.startswith("MSG_")

        unread = bus.receive_unread(risk_agent_id)
        assert len(unread) == 1
        assert unread[0]['content'] == "请确认止损系数是否设为 5%"

        # 4. 模拟上下文压缩增加至 30 次，触发老化退休
        lifecycle = AgentLifecycleManager(db_path, docs_dir)
        count, should_relay = lifecycle.record_activity(gen1_id, compression_increment=30)
        assert count == 30
        assert should_relay is True

        # 5. 执行自动轮换与无缝接棒
        relay_result = lifecycle.check_and_relay_if_needed(gen1_id, custom_notes="重点关注 ZEC 在震荡市中的止损触发率。")
        assert relay_result is not None

        gen2_info = relay_result['new_agent']
        gen2_id = gen2_info['agent_id']
        handoff_path = relay_result['handoff_doc_path']

        # 验证结果
        assert gen2_info['generation'] == 2
        assert gen2_info['status'] == 'ACTIVE'

        # 验证老 Agent 是否已退休
        old_agent_updated = agent_reg.get_agent(gen1_id)
        assert old_agent_updated['status'] == 'RETIRED'
        assert old_agent_updated['retired_at'] is not None

        # 验证交接 Markdown 文档是否真实落盘生成
        assert os.path.exists(handoff_path)
        with open(handoff_path, 'r', encoding='utf-8') as f:
            handoff_text = f.read()
            assert "量化分析师" in handoff_text
            assert "优化 6H OIV 信号参数" in handoff_text
            assert "重点关注 ZEC 在震荡市中的止损触发率" in handoff_text

        # 验证任务是否自动移交给 Gen 2 新 Agent
        tasks_g2 = task_reg.get_tasks_by_agent(gen2_id)
        assert len(tasks_g2) == 2
        assigned_ids = [t['assigned_agent_id'] for t in tasks_g2]
        assert all(aid == gen2_id for aid in assigned_ids)

        # 验证 Gen 2 是否收到交接通知消息
        gen2_messages = bus.receive_unread(gen2_id)
        assert len(gen2_messages) == 1
        assert "已完成代际接棒轮换" in gen2_messages[0]['content']

        print("\n[OK] Agent Hub 全流程单元与交接测试通过！")

    finally:
        gc.collect()
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass

if __name__ == '__main__':
    test_full_agent_lifecycle_and_relay()
