# T-AUD-03 剩余九项审核问题修复

- 实施与主审：codex；开工基点 origin/main=a32e5004003ce2b0e331c1b820a2f5fa1fea4b6e。
- 用户授权：按codex/omp分工继续，并要求当晚推进剩余九项；本地修复不包含main合入、生产部署、重启或Gate恢复。
- 代码提交：24df2fbdcd982da7a5e06406a4912568adbb2a45；概览错误路径补修：bbe4c416186d8092c8c621809e9434c36f0addc3。
- 最终登记：2026-10-13 15:40:49 UTC；状态 verified_pending_core_and_rules_approval_and_merge。生产仍是此前已取证的bbedbc3/bfdbcd48，未执行本批生产操作；历史观察不能代替当前现场状态。

## 逐项交付

| 工单 | 改动与验收 | 影响和边界 |
|---|---|---|
| F01 日损基准 | 换日以首个可信权益建立当日锚点；不可信启动保留旧锚点日期等待可信重建；真实清零同时清日损锚点。金额与日期事务保存，初始化写锁失败保留待重试。三个原回归先0/3失败，修复后通过，既有重启/边界/冷却/写锁用例保留 | breaker核心风控；5%/10%/6次等参数未变；仓内修复尚未部署 |
| F02 外部控制 | Go写JSON请求，Rust在风险周期消费；状态与ack同事务，命令与镜像状态分离；未持久化内部状态时延后untrip。确认不等于开仓许可，真实超限仍立即重熔断；旧ack不在重启后重放。覆盖真写锁、重复请求、重启、冷却、待落盘冲突、损坏请求及Go written/pending/adopted输出 | 新Go工具与新Rust消费端需配套上线；旧引擎不会采纳新协议，CLI必须明确pending；既有旧CLI只写镜像键也不能作为新协议命令。未调用真实控制命令 |
| F03 报告UTC | generated_at显式用timezone.utc并按全系统YYYY-MM-DD HH:MM:SS格式序列化。TZ=UTC/Asia/Shanghai均校验相同UTC口径 | 回测元数据；收益/撮合未变 |
| F04 库实体契约 | CLAUDE补充生产四实体与本地alpha/hyperliquid软链别名的区别；实体识别、权限与备份去重口径明确。复用13:02生产副本清单，本地Path.resolve/device/inode取证 | 文档澄清完成；别名保留，不拔链、不分库、不重写路径。T-OPS-32三端符号收敛仍是后续独立计划，不冒称本轮完成 |
| F09 残余持仓快照 | 单仓全平/可信拒单闭仓后发布完整残余批次；部分成交保留实际剩余数量。快照同事务替换同秒批次，插入失败回滚整个批次；降级空视图不能发布可信FLAT。真实evaluate_exits路径验证2仓平1、同秒最后1仓平掉、部分成交；内部trip不阻断退出 | engine/db核心仓位路径；Python/Go消费者仍按MAX(ts)读取；未写原账本 |
| F10 桥接提交 | 收敛后保存冻结决策rotation_bridge_pending，桥接失败退出1且不盖last_rotation_date；重跑优先重试冻结池，桥接成功再事务盖日期/清pending；池变化拒绝误提交。覆盖同池收敛、失败后主流程重跑、桥接后盖章前中断、非轮换冻结和pending池被改变 | Python run_daily仓内路径；未手动触发生产换池或改cron。不是跨库分布式事务；通过幂等桥接与持久pending支持重试 |
| F13 面板未知状态 | Python所有手写连接收口mode=ro，失败也关闭连接，不建缺库；Python/Go风险、持仓/监控的缺失/损坏/缺表/陈旧/非法状态明确不可用，不伪造1000或正常/空仓。有效零权益保留0；前端读取失败清掉旧正常风险状态，显示未确认；loss消耗为正数。概览保留部分信息但valid=false/open_positions=null | 正常数据响应保持原字段并增加有效性；风险/持仓等不可用返回503，概览部分信息200但明确未知；认证/监听未改，未撤实验页，与omp页面工单分离 |
| F14 离线冒烟 | dry-run主入口始终NullBroker，不构造HlClient；独立临时库/锁目录，退出清理。构造时不设杠杆，撤SL也守dry-run；部署smoke清凭据类环境并隔离cwd/data/alpha。假格式凭据下实际release二进制运行，不触及指定账本/行情/锁哨兵；mock构造/挂单/撤单写调用为0 | 核心构造/客户端入口；不改变真实模式初始化；未使用真实凭据或账户 |
| F15 发布核验 | gzip暂存上传，压缩与解压SHA逐级核验，主/ops二进制及service均验证后才激活；scp、哈希命令、解压、service传输/校验失败阻断激活。关键替换/安装/restart返回码必须检查；取消未批准自动回滚 | 发布工具局部；只运行IO替身，未SSH/SCP/部署。无法保证两个二进制和service跨文件激活原子性，真实部署需报备与回滚预案 |

## 验证记录

- 第一轮全量12/13（93.45s）：374 passed/1 failed/3 skipped；失败为旧概览冒烟遇缺快照未捕获ValueError。保留失败日志；没有改成忽略错误，概览新增明确未知状态且原认证断言保留。
- 最后一轮全量13/13 PASS（93.27s）：375 passed/3 skipped；参数52/52、真实信号0 discrepancies、OPS parity、Go静态/单测/vet/build、集成6 PASS均通过。
- 定向新增Python回归29项全部实际通过（含Node读取两份真实JS的语法与风险渲染、隔离解释器实际Flask入口、实际release dry-run）；Node通过XNLH_NODE_BIN显式指定，未将此路径写死进项目。
- Rust workspace全部通过；最后xnlh-real定向全包113 passed。fmt --check与clippy --workspace -D warnings通过；release已按本分支源重建。
- Rust契约实盘ERROR0/WARN14：13处原有WARN；新增1处为dry-run临时目录取时间作唯一名，被C-08误认为交易幂等键。人工核对它不参与任何订单ID；不把WARN伪装成0，也未开展领域类型重构。回测域91处既有记录。
- Go全包测试/vet通过，缺库/坏库/陈旧/非法风险值的真实HTTP handler反向用例通过。
- 本地输入指纹：alpha_os.db、experiments.db、universe.db前后SHA未变；根trading_log.db从d42acffe…变为a20e6f22…（mtime15:34 UTC）。本批测试用WSL私有副本；私有账本回归产生23交易/5536事件，根账本仍20交易/5532事件、63051权益且最新权益10-07 05:44:12。指纹变化来源未确认，不能按本批证据宣称原四库完全不变；不擅自恢复/覆盖原库。并行omp工作区的账本是指向根库的软链，后续执行可能写本地状态的门禁应先使用副本；软链事实不能单独证明此次变化由omp造成。诊断SQL为各表COUNT/MAX(ts)与event_log末5条，结果留在local-db-drift.json。
- 生产13:02副本清单仅作为历史实体证据，本轮未新读生产库、未连接生产执行操作。


## 产物及审批

- 本地release xnlh-real SHA256：f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad。
- 本地release xnlh-ops SHA256：4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01。
- 日志和核心/规则diff随交付复制到scratch/T-AUD-03-receipts/；报告在本分支archive提交保存。这些hash只表示本地候选，不是生产已部署版本。
- 核心风控/下单/仓位diff须单独确认；CLAUDE只有一段环境实体补充，须单独展示规则文件diff；任何main合入和任何生产部署仍分别审批。
- 本轮已确认九项均有仓内修复/澄清和验证；六项前批已合入a32e500。本候选未合main、未部署，不将15项仓内处理完写成15项生产已生效。
- 保留原13项Q/E/L准则：20次门禁连续记录、全边界突变、独立干净环境重建、当前版本成交/滑点等证据缺口仍未补齐。本批测试通过不自动替代这些长期证据，不宣称系统所有未知问题为零。
