# Rust 持仓输入与未决DEX修复最终验收（codex；2026-10-17）

候选agy/T-FIX-20261017-RS-POSITION-INPUT@0473e81bf272e7464eb364c222c392da76875552，基点7d5c76f。限定验收通过，等待用户对hl-client核心路径明确确认及main合入批准；不是已合入或已部署。

## 已核对结果

- 候选相对2227f14仅报告与看板变更，quant-rs无差分，沿用d03d1c6中的codex独立16+3测试、clippy/fmt和rust-reviewer审阅。真实get_positions调用同一解析、扫描列表、DexScanBatchOutcome，修复坏数量假空仓/非有限值逃逸、成功不能解除pending、429跳过新DEX后假恢复。
- agy报告当前共享客户端消费者cargo test -p xnlh-real -p xnlh-ops共122+81通过；本轮未独立重复这些消费者测试，不能标为codex新运行结果。通过测试仅支持所覆盖行为，不称完全契合/无冲突。
- codex读取原样全量日志与JSON，实算日志SHA ad1af7084a889efa88f38073a4e9958f12933695301bcf05f4ea8d6cf17faaf5，与报告/收据一致。日志13/13、398pass/11skip、243.79s；收据returncode0、外部monotonic243.90s。HEAD2227f146f91806a8b4fc4dfb9f6e4064118303a1且git_status为空，最终提交仅改文档。
- 实算agy worktree真正门禁产物路径quant-rs/target/release/xnlh-ops的SHA为ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14，与收据/报告一致，大小8209048。此worktree的target是独立目录；全局cargo缓存另有旧5974d055，不能混同。构建过程按agy记录，不冒称独立干净重建。
- 数据XNLH_DATA_DIR=/mnt/d/XNLH/scratch/fresh_data，三库指纹在JSON归档；生产状态不能由本地门禁推断。包装器源码已保留，subprocess直接returncode、monotonic计时，未重复全量门禁。

## 校正跳过项及证据限制

报告列第11项为test_risk_review_regressions.py长周期跳过，没有源码支持：该文件无skip。候选worktree缺少target/release/xnlh-real，test_system_audit_remaining.py:338会跳过真实二进制dry-run冒烟。应校正为该项，属于本轮按边界不构建交易引擎发布包造成的未执行验证，不等于通过。

其余10项沿用环境分类：3历史种子/归档依赖、2Node环境、1根目录行情路径、4PyO3数据/池快照依赖。完整本次pytest -rs未独立重跑，所以这些分类是源码条件与交付说明核对，不称已取得本轮逐条原始skip日志。原398pass/11skip计数来自已核日志。此材料校正不改变hl-client定向测试与门禁结论，不为文案重复门禁。

真实交易所HTTP异常响应、外层网络/缓存时序及引擎实例级故障注入未完整实测；测试验证私有解析和生产共用状态转换，生产接线另做静态审阅。没有下单、撤单或生产操作来制造验证事件。当前代码修复不等于观察到市场中真实异常。

## 审批与后续

相对origin/main差分3文件、971+/68−：业务仅quant-rs/crates/hl-client/src/client.rs，其余为现有报告/看板。公共API、策略/风险阈值、xnlh-real源码未变。hl-client为生产共享仓位路径，用户须明确确认：非法/非有限szi标记降级，未决DEX持续核查，恢复需该DEX自身可信成功；此后才允许合main。

当前main为候选祖先，可快进；不自合、不部署。合入后是否发布共享客户端变更须另列来源、产物、生产前基线和回滚方案报批；本次本地ops门禁构建不是生产交易引擎发布物。原STOP03、自然Gate恢复及首笔成交观察不因本项通过自动完成。

本验收分支只有文档，独立于agy候选；后续文档批次按文件汇总，不整支重复合入过程审阅历史。
