# STOP03 预审通过（codex；2026-10-18）

候选agy/T-FIX-20261018-STOP03@df19be9eb7e7dc777586ad6ca952870497d3c610；主干基点0529f19。结论：限定代码预审通过，进入最终全量门禁；尚非最终合入批准、发布验收或生产运行证明。

## 核查结论

- C1：恢复函数不再写drain时间；到期检查与消费由正常主入口负责，内部不再二次拦截，有仓普通主入口的实际推进反例已补齐。
- C2：旧inflight替换、孤儿inflight转pending采用SQLite事务；失败返回并保留源身份，前者中断后续挂单，后者不删除原键。先前失败的真实SQL触发器用例与正常恢复对照均在候选中。
- C3：在途恢复拒绝dry-run与持仓降级，依据本轮可信持仓更新后的标的缓存区分持仓/孤儿；保护验证与confirms_owned_stop共用判定，检查reduce-only、方向、足额数量、触发方向和有限正价格，仍分别检查cloid身份。
- 挂单请求结果未知、事务失败补偿失败的身份保留、可信查询终态清理、多批公平重试、平仓处理active与inflight均沿真实调用链核查。未发现仍需阻塞本候选的明确问题。

独立Rust reviewer只读审阅，与根代理结论一致。根代理在独立worktree载入候选三个Rust文件，复用构建缓存但从本worktree源码编译；没有修改agy工作区。

## 独立验证

2026-10-18，本地WSL执行，解释器为/home/man_shan_ji/xnlh-venv/bin/python，命令与子进程退出码由subprocess直接捕获：

- cargo test -p xnlh-real：165 passed / 0 failed / 0 ignored，退出0；包含已有交易/风控用例与STOP03所有测试，不只复跑新增探针。
- cargo fmt --check -p xnlh-real：退出0。
- cargo clippy -p xnlh-real -- -D warnings：退出0。该结果是非test目标；不将它写成测试目标没有既存告警。
- rust_contract_audit.py输出：实盘域ERROR 0 / WARN 15，回测域92处记录。新增测试文件的mock时间戳被正则记为C-08 WARN，属于测试桩timestamp_ms，不是生产幂等键；其它已报条目未因本单扩大整改。

原始独立日志、摘要与直捕收据留存于主仓scratch/stop03-prereview-pass-df19be9/。下附本轮收据，不手工改写执行结果。

## 最后一步与停止条件

agy固定df19be9业务源码，先核对worktree私有输入、依赖与构建产物来源，然后运行code_check.py --full。禁止改时钟、刷新历史断言或复制无法追溯的旧二进制来造绿。

使用现有隔离数据与已验证后端；若数据/产物缺失，先准确定位并准备必要本地副本或同源构建，不碰生产、不修改真实业务库。最终门禁失败时保留真实退出码和日志，区分环境缺失与代码失败；不重复无差别跑门禁，也不另跑一遍全套pytest。

提交报告、TASK_BOARD与原始全量收据供最终验收。若仅补文档，不因提交SHA变化重复全量；若再改业务/测试则说明原因并做对应验证。用户对核心路径与主干合入须单独确认，生产部署仍另批。本轮未合main、未连生产、未读凭据或生产数据库。

## 直捕收据

```json
[
  {
    "check": "real-tests",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real"
    ],
    "returncode": 0,
    "log_sha256": "a2c2eb95b8de6e2a2b960ced2a70e6bd1f2699fc99f90461541a63b22e9e80b1"
  },
  {
    "check": "fmt",
    "args": [
      "cargo",
      "fmt",
      "--check",
      "-p",
      "xnlh-real"
    ],
    "returncode": 0,
    "log_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
  },
  {
    "check": "clippy",
    "args": [
      "cargo",
      "clippy",
      "-p",
      "xnlh-real",
      "--",
      "-D",
      "warnings"
    ],
    "returncode": 0,
    "log_sha256": "a0de53d1aa8d464137ad91d3597e7555827616fc2b455ee3d68107e1a88f1d92"
  }
]
```
