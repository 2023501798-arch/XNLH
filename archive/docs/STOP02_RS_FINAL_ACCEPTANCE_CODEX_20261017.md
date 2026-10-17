# STOP02 Rust 运维子项 B 最终验收（codex；2026-10-17）

候选agy/T-FIX-20261017-STOP02-RS@7d5c76f，完整SHA由远程候选解析，基点8c1aaca。限定验收通过，待用户批准合main；未部署，不代表整个STOP02或源端输入风险完成。

## 代码与验证范围

Rust业务与预审fb17fc5无差分，沿用codex独立81项测试、clippy、fmt及rust-reviewer限定复核（8de716a）。本轮变化是Python门禁隔离及文档。python-reviewer独立审阅修正，原漏删HL_AGENT_PRIVATE_KEY已修，无新增阻塞。运行时反例自检存在冗余，但不以此扩大重构。

codex从7d5c76f AST提取真实门禁函数及敏感变量清单，独立执行：
- 仅注入假哨兵值，mock subprocess接收的env没有清单内私钥及地址，不读取或输出真实凭据。
- mock TimeoutExpired及FileNotFoundError，均返回检查失败；其[FAIL]输出为反向用例预期，不代表验证失败。
- 使用真实本地release产物运行隔离reconcile单项检查，明确缺账户失败契约通过；无账户在构建客户端前退出，未请求交易所。

Rust持仓保护的正常/缺失/未知编排与命令finalizer由定向测试覆盖；此隔离CLI检查不声称已对实际账户完整运行时对账。

## 最终门禁收据

codex读取并核对agy worktree scratch/code_check_full_stop02_rs_final.log及code_check_receipt_stop02_rs_final.json，实际日志SHA为ac81ce006c7786348371c65a7d2751fd35060b4cc39dd531cdc6a49a3a094555，与报告/收据一致。日志13/13、404passed/5skipped、338.47s；JSON proc_returncode=0、外部monotonic338.57s，关系吻合。5skip为既有环境限制，不说所有测试均执行。

收据HEAD为702564a并诚实记录verify_ops_parity.py/报告未提交修改，最终7d5c76f纳入这些变更；没有运行期源码diff摘要，因此不称不可篡改的源码绑定。codex已单独审阅并执行最终提交门禁函数，Rust无后续变化。包装器已在报告保留源码，直接subprocess.run取returncode，monotonic包围进程。没有因为文档差异重复全量门禁。

实际新xnlh-ops release SHA5974d055cb4a77e8c454d09d0d960169792c0aebea3152581d42fba69cb21934，大小8207800；本轮隔离实测使用该产物。构建来源依agy过程记录，不升格为独立干净环境重建证明。数据使用worktree data逻辑入口/本地fresh_data别名，不能据此推断生产新鲜度。

## 非阻塞材料边界

旧293.82s与308.50s差异的Hyper-V墙钟步进说法没有本次时钟事件证据，只能作为可能解释，不能称已定位根因。本次验收依新单调收据，不依旧收据。新UTC起止与monotonic跨度也不是相同计时源，不拿UTC墙钟作进程耗时。

git diff --check发现verify_ops_parity.py:191空文档行有尾空白，属于非功能格式问题，本轮记录而不为它重复门禁或追加业务返工。源端szi真实代码片段已校准；parse失败变零与NaN穿透风险仍独立，不在本单修复。

## 合入范围与下一步

相对origin/main总差分4文件、2486+/332−：reconcile.rs、verify_ops_parity.py、TASK_BOARD与实施报告。批准后只合已验收agy候选；本独立验收文档分支待文档批次按文件汇总，不整支带入过程审阅历史。合入不是部署授权。下一工单为RS-POSITION-INPUT最小离线取证/方案，核心客户端修改合入另按AGENTS确认；STOP03仍独立。

## 附录：本次独立隔离探针

```python
import ast
import os
import subprocess
from unittest.mock import patch

source = subprocess.check_output(['git', 'show', '7d5c76f:quant/scripts/verify_ops_parity.py'], text=True)
tree = ast.parse(source)
nodes = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in {'check_reconcile_parity', 'evaluate_isolated_reconcile_outcome'}) or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'SENSITIVE_OPS_KEYS' for t in n.targets))]
ns = {'os': os, 'subprocess': subprocess}
exec(compile(ast.Module(body=nodes, type_ignores=[]), '<candidate>', 'exec'), ns)
captured = {}
def fake_run(*args, **kwargs):
    captured.update(kwargs)
    return subprocess.CompletedProcess(args[0], 1, '', '未配置 HL_MASTER_ADDRESS / WALLET_ADDRESS，无法进行对账')
with patch.dict(os.environ, {k: 'codex-only-dummy' for k in ns['SENSITIVE_OPS_KEYS']}, clear=True):
    with patch.object(subprocess, 'run', side_effect=fake_run):
        assert ns['check_reconcile_parity']('/never-executed')
assert not any(k in captured['env'] for k in ns['SENSITIVE_OPS_KEYS'])
print('CODEX dummy-env inheritance: no sensitive keys')
for error in [subprocess.TimeoutExpired('dummy', 15), FileNotFoundError('dummy')]:
    with patch.object(subprocess, 'run', side_effect=error):
        assert not ns['check_reconcile_parity']('/never-executed')
print('CODEX timeout/start failure rejection: passed')
assert ns['check_reconcile_parity']('/home/man_shan_ji/.cargo_target_cache/xnlh/release/xnlh-ops')
print('CODEX actual candidate binary missing-account contract: passed')

```
