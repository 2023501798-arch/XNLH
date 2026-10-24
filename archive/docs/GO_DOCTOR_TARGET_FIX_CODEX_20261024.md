# Go Doctor 目标配置与诊断截止时间修复（codex；2026-10-24 UTC）

- 工单：T-FIX-20261024-GO-DOCTOR-TARGET；基点main 2ee12b57089eea23a1410c1a130457a9860301f4。
- 固定受测业务候选：204cdf51abc836f060799e2ca7ec9baeb2271312；独立分支codex/T-FIX-20261024-GO-DOCTOR-TARGET。
- user明确“开始吧”授权本地修复。未合main、未连接生产、未读生产数据库/凭据、未部署或重启；不修改交易参数/风控/Rust/Python业务代码。

## 调用链与已证实根因

CLI从配置加载cfg与Timeout→RunDoctor→SSHRunner构造→代理探测→远端只读诊断命令→Doctor报告。旧RunDoctor调用NewSSHRunner()直接丢弃cfg；共用NewSSHRunnerWithConfig读取Host/Key但忽略cfg.SSHPort。HTTP遵守诊断ctx，SSH使用exec.Command脱离ctx；HTTP阶段耗尽截止时间后SSH仍可继续等待。

在上一批禁网namespace基础上，先对旧实现加入真实入口假SSH记录与构造器优先级断言：实际连接参数仍为默认目标/2222，显式配置被忽略，原测试运行退出1（当次工具直接返回；before.log保留，不冒称旧结果有独立JSON进程收据）。现有测试此前仅验证诊断标题/本地数据库与容错完成，没有断言真实SSH argv，因此漏掉目标错误与越过截止时间。

## 最小实现与兼容边界

两业务文件doctor.go/deploy.go；对应doctor_test.go验证。

1. Doctor用NewSSHRunnerWithConfig(cfg)，每字段优先级为显式非空cfg→既有XNLH_SSH_HOST/PORT/KEY环境回退→原默认值。cfg中已有配置加载结果优先，不在连接器重新覆盖。nil/空cfg保留原默认行为；不改其他调用者的配置入口。
2. 补cfg.SSHPort。非法显式值不落回默认目标：host拒绝空/空白/控制字符/开头选项，port仅接受1..65535十进制数字，key路径拒绝空与控制字符。路径内空格保留，参数逐项传给SSH，不拼本地shell。
3. 增加PickProxyContext/RunSSHContext；Doctor把同一ctx传到底层exec.CommandContext，取消后不继续尝试其他代理，失败原因保留context canceled/deadline exceeded与目标上下文。原PickProxy/RunSSH调用签名保留，委托Background，不悄改其他运维命令的调用协议。
4. 每次探测前清除旧ProxyCmd；只认SSH退出0且stdout精确pong。stderr欢迎提示与stdout判定分开；包含pong的失败文本、非零退出不充当成功。
5. 为子进程输出管道设置250ms WaitDelay，避免退出/取消后管道一直不结束。CommandContext终止直接SSH进程，本批没有证明任意外部ProxyCommand整棵进程树都被终止；测试sleep桩用exec替换自身，不留下后台子进程。
6. 原远端命令正文、服务与SQLite查询/解析均未修改。本批证明目标选择/取消边界，不冒称该诊断所有健康判断、真实服务或交易所连通性已经验收。

## 真实入口及反向验证

- TestRunDoctor_LocalOnly在新网络namespace、空HOME/环境、假SSH与私有SQLite运行真实RunDoctor；成功、调用前取消、代理探测超时、远端命令超时四场景。逐次检查SSH argv中的指定主机/9999/dummy_key、调用次数、报告目标/取消原因；外网不可达不会跳过该测试，也不会回退宿主网络。
- TestSSHRunnerConfiguredTargetPrecedence：默认、旧环境、显式配置压过环境、部分配置、空配置；覆盖主机/端口/带空格密钥路径。
- TestDoctorSSHDeadlineAndCancellation：预取消不启动进程、探测/命令超时不重试，错误保持errors.Is可识别的context原因；计时上限只用于防永久等待。
- TestDoctorSSHRejectsMalformedExplicitTarget：选项形式host、空白/换行host、0/超范围/带符号/非法/空格port、NUL密钥路径，均在调用SSH前拒绝。
- TestDoctorSSHProbeAcknowledgementAndCommandFailure：stderr提示+合法stdout可成功；模糊pong、非零退出不成功；失败保留输出和目标。
- 最新定向真实入口及边界套件通过；go test -race -count=1 ./pkg/ops通过。业务实现完成后的Go全7包与go vet曾通过；追加真实入口取消场景后最终全量包含最新Go test/vet/build。

## 最终发布门禁及证据

固定204cdf51abc836f060799e2ca7ec9baeb2271312，私有4库副本和既有Rust后端，python quant/scripts/code_check.py --full。

- 13/13 PASS，子进程直接数字退出码0；外部耗时143.257s；源码前后不变、工作树干净。
- [PASS] TESTS            (122.12s) — 507 passed, 5 skipped in 121.39s (0:02:01)
- 5个Python既有跳过不变：2项缺Node前端验证，3项需历史种子/归档清理模块；不计已验证。
- [原始日志、退出码与SHA](GO_DOCTOR_TARGET_EVIDENCE_20261024/SHA256.json)。包含旧失败、修后/最终边界、竞态及full原始记录；不覆盖失败日志，不更改code_check断言。原始Go失败输出含尾随空格，直接文本归档首次diff --check拒绝；改用gzip无损归档而不编辑原文，RAW_LOG_SHA256.json同时留存解压原文与压缩文件SHA。
- 本轮由codex直接审查配置传递、上下文/参数、失败与报告路径，无独立子Agent审阅，不冒称独立验收。

## 交付与剩余边界

修复候选已完成，待用户明确合入。新Go二进制需要用合入后的源码重编才包含本修复；本轮没有替换任何现用二进制。资金费证据/归属、净PnL与连亏政策、资金流调整净值政策仍后续；自然市场事件、历史证据和既有冻结保持原状态。
