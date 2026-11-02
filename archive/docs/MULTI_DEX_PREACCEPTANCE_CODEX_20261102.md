# M1–M3 候选预验收与整合清单 · codex · 2026-11-02

本轮只读核对业务源、离线测试和合入预演；报告分支 `codex/T-AUD-20261102-multi-dex-acceptance`。未整合或修改候选代码，未合 main、部署、连接生产、取数据库或启用子代理。

## 结论

候选已经实现发现、独立历史和受保护执行准备，不是三个空计划；但它仍不是可以直接合入/发布的当前联合候选。需要一次有边界的整合，再对固定尖端验证。新供应商开仓准入保持关闭，不在该整合中顺便放行。

- 已核主干：`1b78581ceff64bf6533327ca3c39befaec5b9373`。
- agy候选：`513914128b55e2d7be78bf9a327336ccc7a1a174`；其父包含主干 `9b38e65` 和原M3候选 `ba8fde5`。
- 主干独有15提交，候选独有12提交。原M3完整门禁实际受测的是 `b1250b85437843396610b06668dcf0c9bfacb504`，不是5139141。
- 原完整门禁返回0、压缩日志摘要匹配收据；5139141相对该受测点又变更了引擎、客户端、信号函数及面板等文件，不能复用旧门禁证明整合尖端。
- 使用git merge-tree只做对象级预演，没有执行分支合并：四处冲突为双份panel.js、DECISIONS.md和TASK_BOARD.md。app.py自动合并不代表语义已验收。

[版本、冲突和规则原始检查](multi-dex-preacceptance-20261102/version-and-merge.json)。本结论针对上述固定主干快照；agy同时收尾的文档若再合入，整合前再fetch并保留其记录。

## 沿调用的核对

| 链路 | 已核实现 | 本轮边界 |
|---|---|---|
| M1 发现 | quant.hl.client入口→instruments.discover_catalog→perpDexs原索引→逐DEX元数据→目录/上新差分；完整键和代际/规格保留 | 默认discovery_only，reviewed_instruments为空；selection_enabled/execution_enabled保持false。不改正式池或广度分母 |
| M2 历史 | catalog-prepare→HistoryWorkspace按完整身份/代际/规格保存→readiness逐小时检查→catalog-evaluate实际滚动/质量/上下文/v2→只读preview | 私有SQLite拒绝覆盖业务数据路径；闭合bar、坏批拒收、迟到数据和评估截断有测试；有离线候选不等于生产观察或准入 |
| M3 执行 | Catalog同快照装配→资产ID/精度→entry_check→HlClient.validate_entry→引擎按underlying_id占位→原生合约归属 | prepared包含main/xyz/para/mkts/io，legacy仅main/xyz，reviewed_contracts为空；新供应商默认无开仓能力 |
| 旧仓保护 | checked_binding检查逐合约unsafe_bindings，metadata健康另管新准入；未将整DEX上新等同原合约寻址已变 | 源码接线已走查；本轮没有重新编译/执行Rust SDK与引擎回路，旧M3材料只作为历史证据 |
| 报价展示 | 后端按当前池与移出池持仓订阅，浏览器保留各DEX规范键 | 候选旧测试通过；与主干新增缓存范围、连接代次和轮询调度存在待整合的共同边界，不能只取ours或theirs |

本轮走查的是上述调用和默认准入，不宣称重新逐行审计全部新增代码。

## 离线验证

固定5139141，环境PYTHON_DOTENV_DISABLED=1、PYTHONDONTWRITEBYTECODE=1，执行：

    python -m pytest -q -p no:cacheprovider quant/tests/test_instrument_catalog.py quant/tests/test_instrument_history.py quant/tests/test_multi_dex_display.py quant/tests/test_signal_builder_contract.py quant/tests/test_signal_unification.py

结果 **110 passed / 4 warnings**。四条NumPy警告来自私有实际v2正向夹具，与原候选报告一致，没有改成无警告。第一轮只跑目录/历史/显示为98通过，随后因冬夏时交叉检查扩到上述110项；不是为刷绿重复门禁。
[直接测试收据](multi-dex-preacceptance-20261102/targeted-tests.json) · [原始输出](multi-dex-preacceptance-20261102/targeted-tests.txt)。

另用真实build_breakout_opening_signal、显式session=US和相同合成OHLCV验证：

| 日期 | 参考bar UTC | 首信号bar UTC | 输出signal |
|---|---|---|---|
| 2026-10-30 | 13 | 14 | 0,1,1,1 |
| 2026-11-02 | 14 | 15 | 0,1,1,1 |

[显式会话结果](multi-dex-preacceptance-20261102/dst-explicit-session.json)。此处是信号bar起点，不冒充实盘发单时刻。
复现输入为连续四根一小时bar，OHLCV依次：(100,102,98,101,100)、(101,106,100.5,105,500)、(105,107,104,106,200)、(106,106.5,105,105.5,150)；symbol=para:ACME，日期及起点见表，直接调用真实函数，不复制信号算法。

## 本批需处理的整合项

1. **主干兼容**：以整合时最新main建分支，保留M1–M3源码和原失败/通过证据；不重置或覆盖原候选历史。合并两份JS时保留主干请求共享、四并发队列、完成后轮询、节点复用、连接代次/重连、隐藏页和动效；同时保留M3按DEX订阅及大小写/别名身份。镜像仍需逐字节相同。
2. **缓存与换池语义**：当前主干只缓存池内及持仓报价。旧M3测试先发送MKTS报价、后把MKTS加入池，并要求仍读到之前缓存；联合用例应让新入池合约在入池后接收新报价。保留四家同名不串价断言，不能为兼容旧测试恢复全市场缓存。
3. **报告时钟身份**：catalog_pipeline.py的report仍写model_clock=fixed_utc，M2/M3旧说明也有固定UTC措辞；真实信号已按日期切冬夏时。应改为明确、可追溯的现役时钟标识并补显式会话夏冬两例；不改交易窗口、信号公式或阈值。这里是报告身份/说明落后，不是冬令时未实施。
4. **文档冲突**：保留agy最新部署收尾与主干导航/历史锚点，再登记候选状态；不拿旧“待合”覆盖已发布记录。
5. **联合验收**：固定整合尖端后，跑M1/M2及显式DST、M3 SDK/引擎/同底层去重/原生费用、旧仓保护、四DEX报价和最新面板性能/只读测试；校验Python/Go发布闭包及静态镜像。Rust对账产物须绑定该尖端；随后只跑一次标准完整13道门禁，失败如实保留并按原因处理。

以上是同一个整合批次，不追加其他平台、选股政策、财务政策或自动放行开仓。实现完成后的核心合入和生产发布仍需用户针对具体结果批准。

## 停止点

预验收完成，状态integration_required。没有跑不适用于当前基线的完整门禁，没有用旧release冒充当前产物，也没有提前宣称Rust联合验收或新标的实盘准入通过。下一步明确为上述一次整合，不需要重新从发现项目开始。
