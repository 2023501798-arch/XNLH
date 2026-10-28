# 市场时钟A批：共用日历底座（codex，2026-10-28）

## 范围与状态

用户明确“先把调查清楚的东西搞好，全项目统一接口放后面，先开始执行”。按既有调查建议实施A批，沿用codex/T-FIX-20261028-market-calendar；业务前基线c23c688。没有新建contracts目录或全项目插件平台，不搬目录、不连接生产，不读行情或研究封存数据，不启用子代理。

本批只接日历数据与只读查询，不改变突破模型、Rust实盘守卫/配置签名、选股、回测或cron。新增quant-core查询模块将在B批接入实际信号/执行；不把A批编译通过当成整套交易时钟已切换。旧Python显示候选继续保留，不单独发布。

## 实现与维护方式

1. `quant/config/market_calendar.rules.json`是日历事实唯一维护文件：US/KR、2026/2027、时区、正常开收盘、假期/提前收盘、来源。US已有内容和提前收盘沿用前批官方依据；KR假期从原源码原样迁移，未新增“官方日历已全面核实”的保证。JP仍保持既有Rust实现，不在A批变更。
2. `quant/scripts/generate_market_calendar.py`离线生成`market_calendar.sessions.json`：每个覆盖日期都有交易/闭市记录；包含规则摘要和所用IANA时区文件摘要，不含行情、账户、密钥或运行时间。生成物一日一行便于检查差分，不人工维护第二套表。
3. Python日历改为生成表的薄查询；旧假期常量名只作同源派生兼容，现有真实导入和测试不再维护独立字面量。版本/规则摘要/覆盖范围不符、缺记录、错误日期、缺交易标记等不得伪装正常。兼容当前面板的engine_eod字段仍按原引擎规则映射，半日市正股close与原引擎EOD分列。
4. Rust新增`quant_core::market_clock`，编译嵌入同一文件，纯查询且不调用Python/服务器/数据库。日期越界、未知市场、记录矛盾返回错误。未将其接入现役engine或signal-builder，因此Rust旧日历算法仍是B批待替换项。
5. Go新增纯读取包及`xnlh-ctl calendar`，显式传文件和市场本地日期；在账户/环境集中配置加载之前分流，测试证明无有效运行配置也可查询。没有将Go工具部署至服务器，也未替换本地已采用二进制。
6. Python/Go部署清单均增加两个JSON文件，避免Python模块更新后漏传数据；本批未实际执行部署。生成器是本地维护工具，不增加云端定时生成任务。

### 固定维护命令

```bash
# 在WSL项目根目录，本地更新规则后明确生成
python -B quant/scripts/generate_market_calendar.py --write
# 只检查，不写入；规则、生成物或时区来源漂移返回非0
python -B quant/scripts/generate_market_calendar.py --check
# Python现有按UTC时刻预览
python -B -m quant.scripts.check_market_calendar --at '2026-11-02 14:30:00'
# Go源码运行例，不采用/替换现用二进制；date是市场当地日期
cd quant-go
go run ./cmd/xnlh-ctl calendar --file ../quant/config/market_calendar.sessions.json --date 2026-11-02 --market US
```

日历内容更换须同步审阅规则和生成差分；Python读者为进程内缓存、Rust为编译嵌入，更新需经过重启/重建发布，未做未经验证的热更新。冬夏令时已包含在日期表中，不要求半年手改一次。年份扩展先更新规则/来源并验证；未知年份明确不可用，不套用旧年假期。

## 验证记录

共享生成物SHA256：`82e316fe2bf21585ff47f8cf418725dba4df79633529debb12b7a32cc74c0ee3`。
规则SHA256：`ccd6b2b2e70f40969bd2bb841bc987916e35c67f703843f9c01c1b12d337110b`。
生成检查、Python全覆盖日期测试、Rust编译物与工作区文件逐字节测试及打印、Go实际CLI输出均绑定上述生成物。

- Python最终：`pytest -q -p no:cacheprovider quant/tests/test_calendar_artifact.py quant/tests/test_market_clock.py quant/tests/test_market_calendar.py quant/tests/test_go_config_evidence_regressions.py quant/tests/test_dashboard_runtime.py quant/tests/test_risk_review_regressions.py -k 'not native_gate'`，**103 passed,1 deselected，20.39s**。排除本批无关native_gate，未声称全套测试。新增生成确定性、全覆盖日、损坏/缺项/跨日错误、规则冲突、发布清单检查；已有前端/认证路由回归保留。
- `ruff check --select F821`检查日历读者、生成器、新测试通过。
- Rust：`cargo test --offline --locked -p quant-core market_clock -- --nocapture`，**2 passed,6 filtered**；遍历两市场覆盖日期，验证DST两侧、假日、半日市、2027、越界。`cargo clippy --offline --locked -p quant-core -- -D warnings`、单文件rustfmt检查通过。日期守卫修改后首轮格式检查只报行折叠，格式化后上述最终重跑通过；不改断言迁就。
- Go：`go test -count=1 ./pkg/marketclock ./cmd/xnlh-ctl ./pkg/ops`三个包通过；`go vet ./pkg/marketclock ./cmd/xnlh-ctl`通过。实际`go run ... calendar`输出11-02开盘14:30/收盘21:00 UTC及同一完整摘要。新命令缺输入、坏文件、未知市场/年份非0，不调用账户/网络/生产数据库。
- 原始数字来自本会话实际工具输出；没有单独落盘完整原始测试日志，不补造日志SHA。未运行13项全量合入门禁，停在局部候选复核阶段。

## 待接线与退役边界

下一批B才更改两端信号按日纽约时钟、回测EOD/新开许可、评分传播、实盘日历/保护与运行身份，以及前端删除固定窗口。旧Rust假期常量、独立DST算法、旧Python helper和前端SESSIONS按既有退役清单处理，未在本批直接删除，避免活跃调用断裂。

研究规格和收益/Shadow验证属于后续既定步骤；本批没有改变旧信号基线、读取研究盲测行情或推出新策略。合入、采用工具、生产取副本及部署分别保持原授权边界。

## 后续合入与发布准备（2026-10-28）

本节更新前文当时状态，不改写历史定向结果。用户明确“合入 部署”后，标准原命令完整门禁最终13/13、691 passed/5 skipped、直接退出0；9513ef0已从ed3de34快进远程main并同步本地主干。随后取得具体执行批准，早前传输中断保留；本次恢复连接后于11:42 UTC完成五件Python日历/面板发布和两服务停启，后检及清理通过。完整材料见[发布记录](T_DEP_20261028_CALENDAR_A_CODEX.md)。Rust/Go生产二进制未替换，B模型切换不属于本次交付。
