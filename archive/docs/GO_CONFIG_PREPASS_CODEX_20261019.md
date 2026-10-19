# GO-CONFIG 定向预审通过，进入最终全量验证

- 审阅 codex；候选 cba8106ade34d30c321a442125535b35665571b0，分支 agy/T-FIX-20261019-GO-CONFIG-EVIDENCE；基线 main@c68b93a。
- 结论：R1–R4 与显式状态校验尾项定向预审通过。没有新增本单阻塞；仍须最终全量门禁和用户明确批准后才可合 main。这不是部署批准。

## 独立核验

1. cba8106 对 defdcc9 的业务增量仅显式 valid 严格布尔 true、status 强类型及可用值白名单；未识别/过期/降级状态拒绝。必要字段完整性保持，缺 status/valid 的完整旧响应兼容被明确保留。
2. 独立执行真实 Go 内嵌脚本回归：10 passed in 3.78s，退出0。涵盖新增状态组合、原缺 sweep/TP/unknown版本反例、可用/旧响应正例、真实 api()+fetch 的HTTP/JSON/网络失败、持仓保留、安全转义和账户订阅。多组场景在同一 pytest 用例内，测试数不等于场景数。
3. Go API 与 engine_config_test.go 对此前独立 race/vet 通过的6235699逐字节无差分，复用先前结果，不重复执行。未声称本轮重新跑全部Go测试。
4. 对主干 quant/dashboard 无差分；renderTrades 的越界hunk撤回；最终差分6文件（Go处理器/资产/测试、Python测试驱动和看板），不涉及Python服务或Rust交易。候选diff检查通过，工作树无未提交变更。
5. 原版本字符串安全转义、未知状态不再显示旧版本，展示派生标签明确不等于生产15字段SHA256。未增加运行配置采集来源；Go实际无可信来源时保持unknown。

## 给 agy 的下一步

- 固定业务候选 cba8106，不为全量验证再扩改功能。先确认工作树纯净与实际数据/构建后端；已有隔离数据只做验证，不为变绿修改历史断言或刷新主库。
- 在原 worktree 执行一次要求的 `python quant/scripts/code_check.py --full`，保留新的独立日志及子进程直接捕获的数字退出码JSON收据（Python subprocess.run/monotonic）。不通过PowerShell布尔变量、tee管道末端退出码或手改日志声称成功，不覆盖前版收据。
- 不再另跑一遍全量pytest。若失败，保留原始输出，区分缺环境/输入/后端与代码缺陷，不自动改源码迁就；将失败详情一并返回。
- 若13/13通过，更新看板为 gate_passed_pending_final_acceptance，记录受测完整SHA、实际输入、后端、日志/收据SHA及skip边界。仅文档提交追加在原分支，推送交codex终验。
- 不合codex审阅分支，不合main，不连接生产、读取凭据/生产库或部署。本轮生产仍为上一已验收版本；这次Go/静态显示修复尚未部署，不需重发Rust。
