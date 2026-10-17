# STOP02 Rust 最终门禁交付复核（codex；2026-10-17）

候选agy/T-FIX-20261017-STOP02-RS@702564a9e06d8334aa14cf8eebb4f7216c08d61e，基点8c1aaca。Rust业务代码与fb17fc5无差分，原限定预审通过结论保留。最终验收暂缓，仅补门禁隔离与收据、材料校准，不重做Rust业务。

## 已核对证据

候选相对fb17fc5仅verify_ops_parity.py与报告/看板变化。实际读取agy worktree的scratch/code_check_full_stop02_rs.log与code_check_receipt_stop02_rs.json：日志实算SHA256为fd61c81cd54f946acfd45431342d60efc94cbe455a5d198963547b362c1cd201，与收据/报告一致；显示13/13、404pass/5skip、内部总耗时308.50s。JSON记录proc_returncode=0、elapsed_seconds=293.82，缺源码/cwd/数据/产物元数据。

实际缓存release/xnlh-ops SHA256为5974d055cb4a77e8c454d09d0d960169792c0aebea3152581d42fba69cb21934，与所报新产物一致；不是此前旧4b13d19b。构建来源与执行全程来自agy记录，不宣称codex独立重建。无须为纯门禁修正重复Rusttest/clippy或重建未改Rust。

## R1：隔离环境漏删真实代理私钥变量

verify_ops_parity.py的clean_env从os.environ复制，清掉HL_PRIVATE_KEY等，却未删除hl-client/config.rs:16真正读取的HL_AGENT_PRIVATE_KEY。codex独立AST提取当前check_reconcile_parity，传入仅含假HL_AGENT_PRIVATE_KEY的环境，mock subprocess.run避免执行/外网，观察传给子进程的env。输出：

```text
[PASS] Isolated CLI failure guard contract valid (missing account fails-closed)
{'check_passed': True, 'child_inherits_agent_private_key': True}
```

该PASS是当前错误行为刻画，不是正确回归。没有读取或输出真实私钥，也没有启动交易请求。当前缺地址时在构建客户端前退出，不能据此推断发生凭据外泄或真实交易；但违反无凭据隔离要求。python-reviewer独立静态确认。

最小补齐HL_AGENT_PRIVATE_KEY清理，并定向断言真实传给subprocess的env无该变量及全部账户别名；继续保留占位TELEGRAM_BOT_TOKEN抑制dotenv和临时cwd。测试正确缺地址非0才通过，正常exit0、无关失败、超时与启动异常均拒绝。顶层docstring的reconcile正常exit0描述同步校准，不修改其他检查点或Rust生产入口。

## R2：收据耗时不一致需解释并可靠采集

JSON外部293.82s小于日志内部308.50s。若外部确实用monotonic包围同一次完整子进程，这个关系不应出现；目前包装脚本已清理、无法核对计时方式。现有一致哈希支持文件关联，但不自行证明两份记录的全部生成时序。不推断篡改或失败，也不把矛盾略过。

在R1修复后最终门禁采用新文件名、单进程独立日志与收据；subprocess.run直接取returncode，time.monotonic在启动前后包围，不以墙钟差当耗时。记录完整源码SHA/dirty文件差分指纹、cwd/argv/解释器、XNLH_DATA_DIR和实际产物路径/SHA、UTC起止、log SHA、原始returncode。包装器源码附到现有报告可复核；临时执行文件仍清理，禁止修补原日志/返回码。保留旧文件并解释计时来源；找不到来源如实保留未知，由新收据作为最终依据。

## 材料校准与停止条件

源端风险段仍把实际client.rs的 `if size.abs()<1e-8 {continue}` 写成 `if size.abs()>1e-8 {push}`，并据此声称NaN在客户端丢弃。这不是同义改写：NaN会穿过实际小额过滤，进入HlPosition后才由消费层处理。改成实际短源码引用，或明确标伪码；parse失败→零→continue仍是已登记的静态风险，未实测HTTP，本轮不改共享客户端。

完成上述门禁脚本最小修正与定向反向/正向后，一次最终全量门禁并提交原分支交codex。5个skip按现有具体用例说明，不为查询原因单独重跑整套pytest；若新运行变化再解释。Rust仍fb17fc5，不合main、不连接生产、不部署，不开始源端改造。

## 附录：独立假值探针

```python
import ast
import os
import subprocess
from unittest.mock import patch

source = subprocess.check_output(['git', 'show', '702564a:quant/scripts/verify_ops_parity.py'], text=True)
tree = ast.parse(source)
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'check_reconcile_parity')
namespace = {'os': os, 'subprocess': subprocess}
exec(compile(ast.Module(body=[fn], type_ignores=[]), '<candidate-check>', 'exec'), namespace)
captured = {}

def fake_run(*args, **kwargs):
    captured.update(kwargs)
    return subprocess.CompletedProcess(args[0], 1, '', '未配置 HL_MASTER_ADDRESS / WALLET_ADDRESS，无法进行对账')

with patch.dict(os.environ, {'HL_AGENT_PRIVATE_KEY': 'codex-dummy-not-a-real-key'}, clear=True):
    with patch.object(subprocess, 'run', side_effect=fake_run):
        result = namespace['check_reconcile_parity']('/does-not-execute')
print({'check_passed': result, 'child_inherits_agent_private_key': 'HL_AGENT_PRIVATE_KEY' in captured['env']})
assert result and 'HL_AGENT_PRIVATE_KEY' in captured['env']

```
