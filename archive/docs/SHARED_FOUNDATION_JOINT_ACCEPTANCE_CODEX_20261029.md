# U1/U2 联合合入验收

codex，2026-10-29。候选分支：`codex/T-REF-20261028-calendar-contracts`。状态：full_gate_passed_pending_user_merge。本次为昨天候选的联合验收，不增加U3、新标的接入或生产操作。

## 联合范围与核心触点

- U1把日历规则和生成表原字节迁入contracts，三端读者、生成器和两端发布清单使用新位置；1460个US/KR查询等价证据见[U1记录](CALENDAR_CONTRACTS_U1_CODEX_20261028.md)。
- U2由唯一JSON派生静态别名；Go只读对账按venue/DEX/native区分同名合约，重复或矛盾身份不覆盖。Python/Rust/Go共用36组规范化例子；Go/Rust各23组原正向寻址输出保持，见[U2记录](ASSET_IDENTITY_U2_CODEX_20261028.md)。
- hl-client反向名字解析会被持仓/成交消费，属于核心路径触点；需要在合入时单独明确确认。本次未改交易数量、保护状态机、风控阈值或固定UTC模型窗口。
- 本候选承接9项昨天自己的代码/文档提交，包括已执行日历A批的历史发布记录。历史已部署不代表U1/U2已部署；AGENTS/CLAUDE/GEMINI/README和原面板资产相对main无差分。

## 首轮失败、定位与修正

固定业务98845b0、开工文档提交4bdf677，标准入口`python quant/scripts/code_check.py --full`结果12/13、直接退出1；TESTS为740通过/7失败/5跳过。原始[压缩日志](shared-foundation-joint-20261029/full-gate-v1/full.log.gz)、[直捕收据](shared-foundation-joint-20261029/full-gate-v1/receipt.json)和执行包装器均保留。

7个失败节点逐项重放，均在隔离源码树导入symbols时因缺少contracts/asset-identity.rules.json失败，见[诊断收据](shared-foundation-joint-20261029/pytest-diagnostic-v1/receipt.json)和[调用栈](shared-foundation-joint-20261029/pytest-diagnostic-v1/output.log.gz)。这不是随机抖动，也没有以重试当作修复。

仅修改两套测试夹具：`test_nonbacktest_data_boundary.py::private_tree`和`test_path_tail_readonly.py::source`，把已跟踪的contracts纯JSON纳入私有载荷；不复制.env/真实数据库，不增加宿主路径回退。原测试断言、子进程代码和网络/数据库隔离守卫不改，[AST核对](shared-foundation-joint-20261029/fixture-review.json)证明其余顶层节点一致。

定向运行两套边界测试和资产/日历契约测试，82 passed，直接退出0，见[定向收据](shared-foundation-joint-20261029/pytest-fixed/receipt.json)。标准门禁源文件未改。

## 最终完整门禁

固定候选 dc2be2c80bcab4b155ab81f72006fc84844ac34b 执行同一标准入口，**13/13 PASS**，TESTS **747 passed, 5 skipped**，子进程直接退出码 **0**；外部单调耗时104.71秒。无跳过整个门禁检查项，没有修改门禁源码、测试选择或业务断言。

[最终直捕收据](shared-foundation-joint-20261029/full-gate-v2/receipt.json)、[原始压缩日志](shared-foundation-joint-20261029/full-gate-v2/full.log.gz)与实际包装器源码均已保留；原始日志SHA256 269f3630bcd9ce2ac904f0d38e606af6a54bcaffcf8fdf08b2dc7890ac33849b。gzip解压回环、13项命名提取、受测业务指纹及原U2的25份指纹复核通过，见[汇总](shared-foundation-joint-20261029/verification.json)。

门禁GO阶段产物为49ee013f...，已恢复原采用版本ea914351...，未将构建成功当作采用授权。收据后的提交仅补充归档和状态，不改变受测业务/测试源码。原首轮12/13及7项失败调用栈不覆盖、不撤回。

## 交付与后续边界

本轮不连接生产、不读生产库/凭据、不采用新Go工具、不构建或部署生产release。门禁构建过本地Go工具后恢复原采用摘要ea914351794e03d6266299437149baf842fb95675d07442da8edb1ed0aef7a39。

完整门禁的Rust数值对账使用已存在的release后端，具体路径/摘要在收据中；不能将其解释为新hl-client生产二进制已经重建。U2真实Rust源码验证来自前日同指纹hl-client/xnlh-real/xnlh-ops测试及Clippy记录。本次若仅测试夹具变化，该证据范围保持。

主干合入须由user批准；核心名字解析单列确认。生产发布应另备源身份、完整contracts载荷、原件回退及具体服务清单，重新编译包含改动的Rust/Go产物；没有授权就不替换或重启。U3有效profile/只读DTO、市场时钟B和新增标的接入继续分开。
