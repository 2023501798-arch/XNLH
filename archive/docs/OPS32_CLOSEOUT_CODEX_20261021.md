# T-OPS-32 总项收口与剩余范围（codex；2026-10-21）

基线main4bcdebe008817fd5d43ab9a7e29ce1ea2afe386b。用户“按顺序开始吧”授权本地收口/核查，不含再次合main、修改模型或本轮生产操作。前次c295ace/e1640a4发布文档已以自身cherry-pick纳入统一后继候选，旧发布分支不重复合。

## 已完成，不重复维修

| 范围 | 结论与现有证据 |
|---|---|
| 三端符号 | Python xyz反向解析/别名/非xyz namespace隔离已修，Go/Rust既有canonical/wire入口保留；前序有限输入验证不升格所有DEX/资产完整覆盖。 |
| 离线源及实验身份 | 显式文件/目录缺库不跨目录、SQLite/Parquet实际帧身份与比较缺口校验已合；复用既有正式回归和同源证据。 |
| Python现役路径 | Universe/Flask/Feed/Auditor显式目录边界、paths纯解析、写入冷启动、pool_bridge只读精度查询已修。 |
| Go目录与同步 | paths.go/sync.go及真实配置→假传输→诊断读回已验；本地Go1c9b4e33已安装。 |
| Rust ops目录/日报/池 | 显式目录、可信日报、监控池三消费者按所选账本取证均已修，ops2105c084已发布。 |
| 发布状态 | 2026-10-21路径批次与EXIT-RESIDUAL均有逐项SHA/服务身份/backup收据；本轮复用本地已有证据，不新连云、不重复部署。 |

## SD-01 / P1：时段识别默认源越过显式目录

- **触发/位置**：quant/config/session_detect.py::_default_db（40–67行）。XNLH_DATA_DIR=A缺所需行情，旧代码旁B有库时，paths已经选择A，但该函数继续在B自动发现。真实消费者quant/trading/signal_builder.py::classify_session（约34–60行）无显式路径调用它。
- **实证**：Git导出的真实模块、私有不存在A和带AUDITNEW/KR量能的B；禁网子进程里paths.DATA_DIR=A，_default_db选B，detect_by_volume与classify_session均判KR。显式db_path=A缺库作为对照返回None；A未创建，B主文件SHA未变。初版只导出目标模块，随后v2导出完整quant包并经过真实config/trading包初始化与settings依赖，结论相同；完整源码和两轮输出均保留。
- **影响版本**：仓内main4bcdebe的Python信号/回测时段推断存在该输入越界；不等同Rust实盘直接调用Python，也没有生产当下触发证据。不是13行剩仓补丁引入。
- **测试漏点**：既有test_session_detect多传入db_path，只测分类/精确标的/种子名单；未覆盖“显式目录缺库+旧库有数据+真实classify_session消费者”。
- **最小修复候选**：session_detect.py与test_session_detect.py。显式目录只在所选角色内解析，缺失沿原None/保守分类；保留db_path最高优先、无env旧布局、既有优先角色。检查默认缓存是否绑定实际来源，避免跨源缓存泄漏；若需要改signal_builder的传参闭包，先单独说明具体范围。
- **验收**：A缺/B有效不读B；A中有效hyperliquid/alpha按角色优先；显式文件覆盖；无env兼容；缺/坏库不建目录或文件；真实分类消费者与原时段套件通过。KR/US/JP/CRYPTO清单、窗口、60%阈值与突破条件不改。
- **审批**：本轮只核查、尚未修复。代码修复及主干/生产操作分别批准；没有为了文档重跑全量。

## 手动/研究/物理布局的保留边界

- 本地hyperliquid_1h→alpha同实体别名保留；生产alpha与hyperliquid为不同职责实体，不合并。仍有默认布局依赖，不满足全部调用方覆盖后的拔链条件，不为勾完而移库。
- factor_lab.py/regime_profiler.py有--db；universe-engine有--db、hl-sync有--db-path，默认quant/data仍依赖旧布局。仅登记，不联网运行/退役/重写研究。
- export_to_parquet与backtest_hl_baseline是保留手动工具，沿用现有源解析；healthcheck.py固定生产路径是其服务器诊断范围，未执行或改造。
- code_check保留quant/universe/universe.db这一既有状态库角色；不因目录不同就统一实体。
- Q1/L3/历史证据/真实事件与冻结任务不自动完成。

总项状态：active_repairs_deployed_session_boundary_open_layout_retained。已修路径不重复修，SD-01为明确待修遗漏，物理布局延期有具体原因。
[真实探针、源指纹与直接数字收据](EXTERNAL_STATE_AUDIT_EVIDENCE_CODEX_20261021.json)。
