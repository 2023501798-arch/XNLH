# T-OPS-32 Rust 运维目录与日报失败边界修复

- 执行人codex；业务基线153376513f29847b94e1b49f67aea5afa0235c9c，用户明确“开始修复吧”，批准6b757a4两业务文件及正式测试。
- 仅main.rs、heartbeat.rs及tests/data_boundary.rs；不改公共规则/共享crate/策略风控/轮换算法/选池实体。候选包括前序计划及合入回写的自身cherry-pick，不再分别合旧文档分支。
- 主工作树在开工前已有CLAUDE.md及.claude/settings.json删除，本批保留不恢复、不混入提交。

## 实现与完整生命周期

main.rs 将显式目录选择与自动发现分开：环境变量存在即代表选择，空白/NUL/已有非目录报错；缺目录保留所选路径，解析只返回路径不创建。Result沿get_db_path及所有直接detect消费方传播；独立CLI文件覆盖优先级保留。main原先“包含有效DB”的未配置探测和heartbeat原先“目录存在”的探测分别保留，不统一成新的自动发现规则。

heartbeat.rs复用显式目录校验；--data-dir最高优先，真正执行heartbeat时仍只向选中目录写状态并报缺数据，不改变阈值/冷却/通知策略或pool三级回退。

目录角色在本地/网络/写库副作用前解析，doctor/fills先解析再构造客户端，signals先解析额外pool目录；rotate先解析交易/行情/选池角色，再进入原refresh/evaluate/score/features/registry次序，算法/参数和可选行情时的原行为保持。仅对非法目录做实际短路验证，不声称运行过整套写算法。

日报专用helper把资金、熔断与关键查询改成有上下文的Result；空/坏库、缺表/必需字段、非法或非有限值不再折成0或正常。真实0权益可显示；百分比基准不可用时显示未知。持仓逐行校验，不丢弃坏行；只有新鲜且唯一无冲突的__FLAT__批次才证明空仓，无/旧/未来/不完整时间快照明确未知，混合批次/坏数值失败。所有SQL在同一mode=ro连接的只读事务里取快照，输出和通知前结束事务。

不改全仓共享回退语义：原shadow_val/shadow_f64经rg确认仅run_report消费，改名为日报专用Result读取函数；旧短仓浮盈显示公式等非本批行为未顺手改。日报仍是报告，不是全系统健康/账户实况证明。

## 反向用例与独立审查

正式CLI测试先于业务修改：原实现13项5过8败，真实复现旧库/旧状态、坏库假正常、未知快照假空仓。日志scratch/rust-path-report-red-20261021.log保留。新实现13项通过后独立审查指出日期-only在午夜00:01可能被补成00:00并误Flat；主审添加固定时钟单测先红（scratch/rust-path-snapshot-time-red-20261021.log），再将日报限定完整UTC格式与roundtrip，不改heartbeat的兼容时间解析器。

最终14个真实CLI集成用例（含13命令×2非法输入短路）与93个本包单测均通过。14不是覆盖所有算法的14种实盘情形；26项短路仅证明非法目录在副作用前拒绝。测试env_clear、私有cwd/HOME、空TOKEN阻止dotenv加载、unshare禁网；不运行真实订单/通知。私有数据库/状态/输出前后字节对照，夹具RAII自动清理。

Rust专审与跨入口code-reviewer只读复核通过；二者提出的时间精度缺口已修并回审。cargo check由Rust审阅者执行；主审完成该包cargo test、clippy --all-targets -D warnings、fmt和契约审计。staticcheck不是本批工具且未声称运行。

## 验证环境失败保留

首次整包测试在user/mount namespace内拥有DAC覆盖能力，使已有chmod0555权限测试失真，91过2败。未修改业务和断言，只在挂载.env空视图后通过setpriv从bounding set移除dac_override/dac_read_search，重跑同源码：93单测+14CLI通过。首次ops-tests.log/json及v2记录分别保留，数字退出101与0由subprocess直接捕获，不替换原日志。

这些namespace能力只限本机临时验证进程，未修改宿主权限/原.env内容或生产。新CLI夹具可建立其自身私有namespace，文件全部自有；不把全量测试称全进程离线（既有DNS/本地HTTP检查仍正常联网）。

## 边界与状态

未合main、未操作生产、未读生产库、未真实push/refresh/rotate，不改变交易引擎。原universe绝对/相对候选与pool fallback仍保留，Python import建目录及物理路径/软链评估、Q1/L3/真实通知与自然成交证据不因本批完成。

定向源码固定后将仅构建必要ops release，绑定源码/产物摘要，再用新ops跑最终全量13/13；最终收据后续补本文件。缓存后端或可运行CLI不升格L3独立环境构建证明。
