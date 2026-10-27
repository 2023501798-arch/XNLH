# Go 运维取证与失败语义修复（codex，2026-10-27）

状态：实现及最终验证完成，候选待合；未安装候选为现用工具，未部署生产。
分支 codex/T-FIX-20261027-go-inspection。
最终业务候选 9f65d6b467ebc8f1ee6f5147d5fba9dda1861250。
基于 origin/main 586320a9246d2a9eb084ef4fd8727b5e0a57f569 创建分支，
承接上轮调查三个 codex 文档提交；原调查分支无需再分别合入。
调查事实按原版本保存，不能把调查源指纹当修后源码指纹。

## 1. 已修什么

| 入口 / 边界 | 原行为与触发条件 | 本批结果 |
|---|---|---|
| check --remote / --cloud | 读取生产主库；SQL 失败补 0/空，随后输出核心表正常、未熔断；还可能回退读 universe | 仅查三个服务、资源和 heartbeat 日志；远端脚本不含 SQLite、备份、上传、sudo；报告明确 scope=remote_services_logs、financial_checked=false |
| status | 缺失/不可读断路器字段仍显示 NORMAL、连亏 0 和“安全” | 默认复用服务/日志检查，不再查询远端财务；--snapshot 显式读取本地副本且不发 SSH |
| 本地 check / 副本 | 查询失败、坏时间可能作为正常；没有持仓记录可能当空仓 | 表/风险键/权益/持仓/跟踪键读取错误输出 CRIT；读取异常不受 --strict 关闭影响，仍非零；坏时间、未来、非有限数值、缺批次、混合坏记录/矛盾空仓哨兵不能通过；旧副本标出时间和陈旧状态 |
| doctor | 本地表读取失败仍标可达；远端直接读主库并把未知断路器当放行 | 本地复用严格核查；远端只查询服务；保留既有公共 API/账户连通性检查，明确 remote_database_checked=false；完整报告后失败返回非零 |
| diff | 默认 SSH 创建备份；失败可回退原主库，宽松解析可能丢失错误 | 必须 --snapshot 指定本地对照文件；不 SSH、不创建/下载远端备份；两份输入均本地只读；任一缺表/风险/权益/持仓或关键风险字段，拒绝输出“同步” |
| SQLite URI / 查询 | 文件名直接拼 URI；部分行迭代错误、止损告警读取错误丢失 | 路径按 URI 编码固定 mode=ro；相关迭代错误向上传递；止损告警 NULL/查询错误不静默丢弃 |
| SSH 诊断输出 | 代理提示混入 stdout，破坏 JSON | 仅把 PickProxyContext 三处诊断改到 stderr；探测、上传、部署及控制动作不变；check 使用配置中的目标 |

真实熔断依然显示为熔断，legacy breaker_tripped 兼容保留；缺失/非法两者不是 false。
没有修改 Rust/Python 策略、门禁、风险阈值、交易所发单或应急控制 SQL。
trading_log.go 是 Go 的只读访问层，不是生产交易引擎。

## 2. 修改范围和调用

八个 Go 实现文件：
- [CLI](../../quant-go/cmd/xnlh-ctl/main.go)：显式副本选项、作用域帮助和无效参数拦截。
- [只读访问](../../quant-go/pkg/db/trading_log.go)：安全 URI、严格断路器与告警查询、迭代错误。
- [共享核查](../../quant-go/pkg/ops/inspection.go)：本地输入解析及表/风险/权益/快照检查。
- [check](../../quant-go/pkg/ops/check.go)、[status/control](../../quant-go/pkg/ops/control.go)、[doctor](../../quant-go/pkg/ops/doctor.go)、[diff](../../quant-go/pkg/ops/diff.go)。
- [SSH 共用实现](../../quant-go/pkg/ops/deploy.go)：只改代理诊断输出通道，没有改部署过程。

三份测试：
[运维真实入口](../../quant-go/pkg/ops/inspection_test.go)、
[CLI](../../quant-go/cmd/xnlh-ctl/inspection_test.go)、
[原 doctor 隔离回归](../../quant-go/pkg/ops/doctor_test.go)。
另更新 TASK_BOARD、STATUS、DECISIONS 与本档，不改四份规则文件。

调用与失败传播：
- check remote / status → 配置目标 → SSH 服务/日志 → 心跳状态解析 → 有限作用域报告；
  不产生财务默认值。
- check local / status snapshot / doctor 本地 → 明确文件 → 解析物理路径、普通文件与生产运行区检查
  → mode=ro → 严格查询/验证 → 带副本时间的结果；异常不当空仓或未熔断。
- diff → 必填对照副本 → 两份本地只读核查 → 比较；两边同时缺字段也拒绝，不用 None==None 放行。
- trip/untrip/halt 的确认、写请求与引擎采纳路径保留原实现。

没有新增目录搬迁、生产加载的 import 重写或第二个平台。
明确文件参数不自动证明文件来源，也不是批准按钮；获批 .backup 和下载由原授权流程完成。
已知生产运行区 /opt/xnlh 下的文件拒绝由核查入口直接打开。
普通本地 check/doctor 继续允许本地配置数据库，不冒称它是云端当前账户。

## 3. 原测试为什么没挡住

原心跳用例主要验证日志状态，fixture 已预填正常财务字段，没有验证发出的远端脚本是否直读主库。
原 doctor 的不完整本地库也能完成“可达”检查；远端只要不见 BREAKER:1 就标正常。
原 diff 多为纯解析/纯比较用例，未验证未指定副本时真实入口仍会访问 SSH。
本批用真实入口、私有 SQLite、真实 bash 片段与受控 SSH 可执行文件覆盖这些边界，
不以重写一份模拟业务算法代替真实接线。

[修前反例输出](go-inspection-20261027/before.log)来自修前运行，
不是把首次测试辅助函数签名编译错误当缺陷证据；该辅助错误已在实际反例运行前纠正。
当前测试对旧函数签名的回放需对应旧签名，不声称原临时测试文件逐字节留存。
用户明确不使用子代理，本批由 codex 自审实现与调用，未借用独立审阅结论。

## 4. 怎么验证

- 私有文件覆盖缺库/坏库/目录/空参数、文件名中的 URI 字符、只读写入拦截和前后 SHA 不变。
- 正常副本、显式 FLAT、真实/legacy 熔断均有正例；缺失/NULL/非法状态、
  未来/坏时间、非有限权益、坏持仓/混合批次和关键字段双边缺失有反例。
- 真正的远端 wrapper + 受控 SSH 校验完整 JSON；命令行错误参数不得启动 SSH。
- doctor 保留私有网络 namespace、取消/超时/配置目标/重试次数断言，增加不读库与服务状态断言。
- go test ./...、go test -race ./pkg/ops ./pkg/db ./cmd/xnlh-ctl、go vet ./...、
  本地候选构建均通过。相关原始输出见[包回归](go-inspection-20261027/go-packages.log)、
  [最终竞态回归](go-inspection-20261027/go-race.log)。
- 最终业务源执行原 code_check.py --full：13/13，634 passed / 5 skipped，直接退出码 0；
  单调耗时 82.40 秒。[原始日志](go-inspection-20261027/full-final.log)、
  [直接捕获收据](go-inspection-20261027/full-final.json)绑定源 SHA、文件指纹、数据路径和日志摘要。
  跳过仍是未验证，未拿它们当通过。
- 使用现有本地 data（最新行情 10-25），没有刷新数据、修改时间、放宽门禁或改断言。
- 完整门禁会构建 quant-go/bin/xnlh-ctl；验证前留存原字节，构建结果匹配预期后恢复原工具。
  原/最终 SHA 相同，保存在收据；未把未合候选悄悄安装到日常入口。

### 首轮失败必须保留

83e070b 首轮完整检查 12/13，TESTS 为 1 failed / 633 passed / 5 skipped，退出 1：
[日志](go-inspection-20261027/full-first.log)、[收据](go-inspection-20261027/full-first.json)。
pytest 当前缓存定位 test_custom_factor_acceptance.py::test_synthetic_result_persists_and_reruns_identically；
门禁原日志只保存汇总，没有该断言完整堆栈。该用例单独复跑通过（会话工具输出），
见[观察分级](go-inspection-20261027/isolated-observation.json)。
最终完整轮同样通过，但失败原因尚未确定，不把一次复跑成功写成该问题已修。
本批没有修改该 Python 测试、回测实现、模型或断言；本批 Go 修复也不用于解释其根因。

## 5. 合入后如何用

以下只是新候选用法，现用本地 CLI 仍为原版；先经合入/本地构建安装后再使用：

~~~bash
# 服务/资源/日志，不读生产数据库
quant-go/bin/xnlh-ctl check --remote --strict --json

# 已经单独获批并下载的本地副本；工具不会替你获取
quant-go/bin/xnlh-ctl check --snapshot /path/to/approved.backup.db --strict --json
quant-go/bin/xnlh-ctl status --snapshot /path/to/approved.backup.db --json

# 本地配置库 vs 显式提供的对照副本，不会连接 SSH
quant-go/bin/xnlh-ctl diff --snapshot /path/to/approved.backup.db --strict --json
~~~

旧 diff 不带副本的调用将明确失败，这是本批预期的操作边界变化。
doctor 仍是含公共网络探测的综合命令，--snapshot 只替换本地数据库输入，
不能把它说成完全离线或完整生产财务验收。
JSON 原 remote_* 差分字段保持兼容含义，但现在指指定的对照副本，并有 scope/来源说明，
不代表云端当前时刻。

## 6. 没做什么与停止点

没有生产 SSH/数据库副本/凭据读取、上传、重启、下单或回滚；没有部署。
上轮调查材料承接到同一分支，原调查分支不另合；历史 206 项与原十三准则保留。
A 批实现与验证已经结束，等待用户合入；不自动启动 B 面板或 C 资产清理。
不宣称全系统无缺陷；首轮回测测试间歇失败保持真实记录，未扩为本批无期限返修。
