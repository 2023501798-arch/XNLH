# 采集器停止修复（codex；2026-10-26）

## 范围与现场

user明确“可以 修复”，并允许本批一个只读Python审阅Agent。基点origin/main 1b08ae8；
业务候选5b39a8b33a901f4e7781824f6c9c9b7e3206a286。仅market_collector.py与deploy.py两业务文件及正式测试/记录。
不修改Rust、策略、阈值、存储路径、systemd时限或公共客户端；本轮不部署、不停止生产、不读取生产数据库/凭据。

10:45:14 UTC只读核对线上collector PID2900249/active；TimeoutStopUSec=90秒。
线上源码SHA aff6e6b37e31e276e3be37dcb8571f3460fa1c3721a38c55fce6eb718b4c8edc，与Git基线逐字节一致。
上次SIGTERM后90秒超时/SIGKILL及前向恢复以原[部署记录](T_DEP_20261026_DIRECTORY_CLARITY_CODEX.md)为准，本轮不重做线上故障注入。

## 根因与改动

停止信号原来只设置running=false；WS session内部recv/ping/flush/watchdog不检查它，
建连/订阅和重连sleep也不会因此醒来。退出时只flush writer，可能漏掉还在books/trades_buf中的末批输入。
REST sleep和限流长等待同样不响应该标志，已排队任务需取消、已接收结果需留存。

- WS在整个会话循环外等待停止通知，覆盖建连、订阅、recv和退避；取消并join所有生产者后关闭连接，
  使用2秒关闭握手时限，独立排空盘口/逐笔，再关闭两个writer。异常/有限duration/外部取消也经过finally。
- REST信号处理只设bool，不调用logging或Event.set；预算与轮询每次最多短睡0.1秒检查停止，保留原480/min。
  排队任务停止；已在途请求沿用客户端6秒I/O timeout与原重试，已得到的结果仍写盘；finally再flush。
- 不以更长systemd停止时限替代修复。writer最终写失败保留内存缓冲并抛错，进程非零；一条流失败仍尝试另一条。
  逐笔部分转移异常只保留未接收后缀，避免下次重试重复转移前缀。
- deploy.py服务操作使用argv SSH并留240秒预算（停止90+启动预算90+就绪预算30+网络余量30）；
  timeout返回失败并提示只读核查，既不重试也不回滚。既有重启接线使用该入口。
  此处是未来发布驱动预算修正，不修改历史原始90秒收据，也未现场执行发布。

## 验证与边界

20项正式退出测试：真实main/OS SIGTERM与SIGINT、建连/订阅/recv/退避、有限duration、任务取消，
两流排空与写失败、队列/预算等待、实际进程锁、部分缓冲重试、部署超时无重试。
除传输替身外，还启动真实本机WebSocket服务，核实SIGTERM后的关闭握手、gzip数据与锁可再次取得。
独立审阅对固定候选无阻塞，自己运行20项通过及F821/F823通过；未把离线结论写成线上停止已验。

最初旧实现10项反例全部失败；其中预算新接口是API缺失反例，其余含超时与末批文件缺失，不能把10项都称作线上故障复现。
增补部署预算两项旧入口缺失失败原样保留。后续20项通过；46项采集/风险/布局联合回归通过。

完整验证第一轮因遗漏私有universe副本，门禁DATA触发既有n_pool未初始化；补副本后第二轮12/13，
TESTS 7失败。诊断复跑6失败，四项新增REST构造/两个既有URL与feed用例失败于禁网namespace中DNS解析。
第一轮TESTS另外两项旧exchange失败在诊断中未出现，未取得其完整trace，不能据此宣称同一根因。
修正的是私有hosts.fixture（Fake-IP域名映射），不改门禁/断言，不开放外网。各轮日志与数字退出码均保留。

第三轮完整验证12/13，TESTS仅旧test_synthetic_result_persists_and_reruns_identically失败，
其断言为comp.comparable，不是采集器退出断言。该用例使用写死的主仓alpha/universe路径；
进一步将它们在独立mount namespace内映射到私有固定副本，单项复验通过。
并未取得第三轮比较内部差异，不能断言该失败必由主仓变化引起。没有修改该用例、收益断言或compare逻辑。
原三轮失败、单项诊断及最终组合均分开保留。

最终固定源码5b39a8b完整13/13 PASS，直接子进程退出0；611 passed / 5 skipped，
门禁70.53秒、外部单调70.99秒。五项既有skip保留，不将跳过项标为已验证。
原始日志SHA256：7a537c4d20aac0dd474085b6846457ef75a2a5bd8f79669f353bd4c713849ade。
[最终收据](collector-shutdown-20261026/full-v4.json) · [原始日志gzip](collector-shutdown-20261026/full-v4.log.gz) · [独立审阅](collector-shutdown-20261026/readonly-review.txt)。
门禁与收益/策略断言未改；Rust产物沿用现有缓存后端，本批无Rust重建。

## 后续发布边界

本轮仅本地修复和只读服务器源码核对；尚未合main或部署。
合入后发布应仅上传collector源文件，并只重启collector；首次停止仍在旧代码上，必须预先报备超时处置，
不能把新代码的正常退出当成旧进程已经有的能力。不得未经批准强杀/回滚。
正式线下测试不承诺磁盘永久阻塞、异常DNS或持续慢速HTTP下存在严格总退出秒数；
这些异常会保留错误/未完成状态，不把强杀当成功。

[完整证据目录](collector-shutdown-20261026/)。


## 复现环境准备

正式用例为quant/tests/test_market_collector_shutdown.py。完整验证沿用既有namespace隔离配方：
先在当前worktree的scratch/isolated-data复制本地SQLite数据（mode=ro源连接SQLite backup），
baseline从已登记data/baseline复制并保持原SHA；额外hardcoded-data存相同固定快照。
hosts.fixture只提供本地和Fake-IP域名解析，网络namespace仅启用lo，dotenv/SSH目录屏蔽。
verify.py与failure_observer.py归档用于重建，将其复制至scratch后更新其中worktree路径；
创建empty-env/empty-ssh、hosts与私有副本再运行，禁止直接使用原生产数据或凭据。
本批后台测试用固定源码5b39a8b；后续只提交报告/收据与状态，不再改业务。
