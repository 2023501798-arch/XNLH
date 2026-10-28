# U1：日历共享契约归位

codex，2026-10-28。状态：**full_gate_passed_pending_user_merge**。

## 批准与范围

用户在[统一接口调查](SHARED_INTERFACES_SURVEY_CODEX_20261028.md)及U1顺序后明确“开始吧”，本轮按该具体范围实施目录迁移。分支`codex/T-REF-20261028-calendar-contracts`从最新origin/main建立后，快进承接codex自己的调查/发布文档；业务前基线为9513ef0，任务前HEAD为066543ac677c5cec767b77b0a40d7347e265063c。没有自行合入main。

只迁移两份日历JSON、添加契约导航索引、修改读者/生成器/发布清单的数据路径并补测试。Python模块不搬迁，公开import路径不改；符号、参数、信号/时窗、风控、账户/数据路径政策均不变，不启用子代理、不连接生产。

## 唯一维护位置与调用闭包

新增[contracts/manifest.json](../../contracts/manifest.json)，只登记当前真实存在的日历契约、三个读者、消费者、生成器、测试和发布入口。没有空的符号/参数schema或动态执行索引中的entry字段。运行读者继续使用原生接口，manifest是导航和发布完整性检查入口，不是线上配置服务。

| 原位置 | 新位置 | 内容验证 |
|---|---|---|
| quant/config/market_calendar.rules.json | [contracts/market-calendar.rules.json](../../contracts/market-calendar.rules.json) | 原字节迁移，SHA256 ccd6b2b2e70f40969bd2bb841bc987916e35c67f703843f9c01c1b12d337110b |
| quant/config/market_calendar.sessions.json | [contracts/market-calendar.sessions.json](../../contracts/market-calendar.sessions.json) | 原字节迁移，SHA256 82e316fe2bf21585ff47f8cf418725dba4df79633529debb12b7a32cc74c0ee3 |

旧位置本地源码文件删除，不保留会继续被读取的副本；Git历史保留原文件。1460个US/KR逐日查询的完整规范化结果迁移前后SHA同为`81666949b278bc020716f02a27e7553fdbe5e88993a2213a4550ddc766d79143`。

| 入口 | 本批处理 |
|---|---|
| Python `quant/config/market_calendar.py` | 只从文件位置推导项目根下contracts，和cwd/XNLH_DATA_DIR无关；不尝试旧JSON路径 |
| 生成器 `quant/scripts/generate_market_calendar.py` | RULES/OUTPUT定位新文件；生成算法不变，`--check`不写，`--write`仍为显式维护动作 |
| Python日期CLI/面板/采集器/sync/reference调用 | 模块路径及函数不变；现有check_market_calendar按文件加载同一reader，独立CLI已实际运行 |
| Rust `quant-core/src/market_clock.rs` | 只修改include_str及对应磁盘身份测试的路径；表数据和查询逻辑不变 |
| Go `marketclock.Load`/calendar CLI | API仍要求显式文件，不增加cwd猜测或旧路径回退；测试与实际CLI传新路径 |
| Python/Go发布清单 | 三件contracts文件均指向云端contracts/；旧两件JSON登记移除。真实CollectManifest与Python FILES逐项一致、tar打包测试通过 |

本批的Python导入闭包没有新节点：AST比较证明calendar/生成器除路径赋值外相同，deploy除FILES外相同；Rust源在归一化两处路径字符串后与前基线逐字节相同。已扫描三个代码树，旧JSON路径仅出现在新增反向测试，其他命中若在archive中属于历史材料，不改写历史。

## 验证

先写测试再搬迁：新布局、完整发布清单、独立payload、缺少规则/生成物却存在有效旧副本、坏新表被旧表掩盖、生成器只检查新源等7项，在旧布局下全部按预期失败；这证明旧布局未满足新约定，不把它写成7个生产缺陷。

- Python组合定向：**110 passed,1 deselected，33.61秒**，包括新增布局、原日历、真实前端时钟、Go/Python共享脚本、dashboard/runtime与相关回归；native_gate为本批无关项未选。随后扩展索引引用校验，7个布局用例单独复核通过；不累计成117个独立用例。
- Rust：`cargo test --offline --locked -p quant-core market_clock -- --nocapture`，**2 passed,6 filtered**；编译嵌入表的SHA与磁盘相同，遍历覆盖日期。quant-core Clippy `-D warnings`、单文件rustfmt检查通过，不声称全部Rust实盘单测已执行。
- Go：`go test -count=1 ./pkg/marketclock ./cmd/xnlh-ctl ./pkg/ops`三个包通过，包含真实发布清单及打包核验、无运行配置的calendar入口；未进行本地二进制采用或生产部署。
- 实际Python独立CLI、Go源码CLI返回同一完整calendar_sha256；Python仍`strategy_clock=fixed_utc`，冬令时/提前收盘与独立引擎EOD语义保持。
- 生成检查返回既有SHA；F821检查通过。追加静态检查来自本会话直接工具输出，没有单独完整日志，不补造原始日志摘要。

原始基线、旧布局失败、定向测试的真实返回码/日志SHA和闭包/CLI结果见[验证目录](calendar-contracts-u1-20261028/verification.json)。局部验证后已完成下节完整门禁，主干合入仍需用户批准。

## 合入前完整验证（2026-10-28）

固定候选 `1a3ea30a76eacf45c494b1436afa94b517c3146c` 执行原入口 `python quant/scripts/code_check.py --full`，使用本地 `/mnt/d/XNLH/data`，未修改门禁源码、测试选择或断言。结果 **13/13 PASS**，TESTS **698 passed, 5 skipped**；子进程直接退出码 **0**，外部单调耗时 **101.60秒**。跳过项保持跳过，本轮未新增生产核查。

原始日志SHA256为 `e90de8195860df50f35b5dfd571beaa899dc6cf2f83d12167036f4f768344606`；[直捕收据](calendar-contracts-u1-20261028/full-gate/receipt.json)、[压缩原始日志](calendar-contracts-u1-20261028/full-gate/full.log.gz)、[独立检查项提取](calendar-contracts-u1-20261028/full-gate/verification.json)及实际包装器源码已归档。压缩回环核对原字节摘要。原收据提取正则遗漏行首空格，其 `pass_records` 为空；原收据未改写，另按真实日志提取13个命名项并核对最终RESULT。

门禁GO阶段构建工具后，包装器恢复原采用版本；前后SHA256同为 `ea914351794e03d6266299437149baf842fb95675d07442da8edb1ed0aef7a39`。未采用新工具、未合入main、未部署。归档与看板提交只记录结果，不改变受测业务源码。

## 维护方式

```bash
# WSL项目根目录；唯一作者输入为 contracts/market-calendar.rules.json
python -B quant/scripts/generate_market_calendar.py --write
python -B quant/scripts/generate_market_calendar.py --check
python -B quant/scripts/check_market_calendar.py --at '2026-11-02 14:30:00'
# 显式给Go文件，不依赖账户/配置解析
cd quant-go
go run ./cmd/xnlh-ctl calendar --file ../contracts/market-calendar.sessions.json --date 2026-11-02 --market US
```

新增年份仍修改唯一规则后审阅生成差分；不是改多份源码假期表。manifest应在读者/生成器/发布依赖确有变更时同步，布局测试检查引用存在和完整发布；不手工给索引再抄数据版本或日历摘要，现有规则/表身份是其来源。

## 发布边界（本轮未执行）

仓内迁移不等于生产迁移。以后若批准Python发布，具体载荷为**contracts目录三件文件和quant/config/market_calendar.py**，先完整暂存核验后停启dashboard/market-collector；不需要为本次纯路径变化换Rust实盘二进制，Rust新日历模块仍未接交易时钟B。

云端旧两件JSON不能因本地Git删除就假称已清理。以后清理须点名旧路径/旧SHA，在所有相关旧Python进程退出且新源验证成功后按具体授权执行；不让通用发布脚本顺手扫目录。保留可恢复的旧reader及旧两件位置状态；真实回滚另批。

本轮未上传文件、未停启服务、未读生产库/凭据、未采用新的本地Go工具；最近引用的线上证据仍为上批日历A，不更新其健康时点。U2符号、U3参数/状态、U4新模型及交易时钟B均未夹带实施。
