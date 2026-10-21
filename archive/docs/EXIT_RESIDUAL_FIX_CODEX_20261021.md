# EXIT-RESIDUAL 剩仓数量修复（codex；2026-10-21）

## 改动与授权

- 用户明确“修复”，承接已确认P1及两文件最小范围：engine.rs、position_protection_tests.rs；随后明确“本轮不启用子Agent”。本轮由codex实现和自审，不声称独立审阅。
- 业务固定来源 **87427acc824304cadfd522b055672274d0fe3da2**；仅engine.rs插入13行，退出后先沿用全平过滤，再以已更新缓存刷新原positions的同名成员。部分成交和reduce-only可信复核后，补SL、最终快照、敞口共用确认剩仓。
- 不把cache-only持仓追加成“本轮完整交易所事实”；不增加Broker/数据库请求，不改模型、阈值、费用、开仓判断、接口、键名或已有足额SL的换防策略。config/breaker/gate/hl-client/shared crates/Go/Python无本批业务改动。
- 正式回归追加到既有position_protection_tests.rs，没有新增业务模块/依赖/目录改造。先在原引擎上复现，再做最小修改；没有修改断言迁就失败。
- 包含前次限定发布收据与本次组合核查文档的后继候选；旧部署/审计文档分支不重复合。主干和生产本轮均未改变。

## 怎样验证

1. **先红**：12正式回归在原引擎（SHA2e445490…）上4通过/8失败，数字退出101；失败含四个多空/权益拍边界、既有SL下残仓快照、多仓、reduce-only后复核和降级子集。原始日志SHA **7d0dc70be6ab84e55fc0476d81aeec9d29a1fdcf4fd192b68cd50f265de41a58**。
2. **后绿**：同一正式测试文件SHA **efd1c21228fe0c34457bb3a1e259f4d67e194ac2ce12a37e9f191d8b8b77d972** 未变；修复后完整xnlh-real包 **204通过/0失败**（68.90s），禁网namespace、清空凭据、私有HOME/TMPDIR/SQLite。不是只跑12个新增测试。日志SHA **35b198cbb3acddc4ff047a3617db273e1ba44649ae53eb8b9a6effd2cf13a736**。
3. **核心正反场景**：
   - 2份成交0.5后，多空/record_equity两值均按1.5用于新挂SL，最终可信快照及记录拍exposure正确；
   - 真实SQLite跨连接换池、真实突破信号、Gate/Breaker分别及共同拦新仓时，旧仓止损/超时/止盈/EOD仍有效；
   - 未成交和429不编造成交，不清持仓/entry_time；重试仅一次实际模拟成交；部分减仓后重启恢复原entry_time/sl_pct，超时按实时剩仓退出；
   - 完整多仓视图中另一标的存活；全平不补孤儿SL；已有足额、方向正确的reduce-only保护不因数量较大而反复换单；
   - reduce-only拒单后可信复核出的剩仓也传入后续消费者；降级视图保留缓存缺失标的和旧保护身份，但不将其追加成新确认SL目标。
4. **静态与格式**：生产目标cargo clippy -p xnlh-real -- -D warnings退出0；cargo fmt --check退出0。额外--all-targets严格检查返回101，14条旧测试风格lint与固定cc8e36f基线的code/message/file多重集合相同，新增0；未扩改无关旧测试，不把all-targets说成通过。
5. **固定源码最终全量**：完整code_check.py --full **13/13 PASS**，内部148.49s、外部148.774s，子进程直接捕获 **proc_returncode=0**，受测前后tracked diff为空；450 Python passed/6 skipped，契约2 passed/20 deselected，Rust/Python对账0差异，Rust契约ERROR0/WARN16。日志SHA **8d540bce63f9a54c8b9aef41d8ec3d4d21ba5950cc71899d41fa17cadd57cbf9**。
6. **输入与后端**：三个本地历史镜像mode=ro backup至私有副本；hyperliquid别名仍指私有alpha。原三个主文件全量前后SHA未变；不声称缓存/sidecar零写入。挂载空视图隐藏宿主.env、移除DAC覆盖能力，清理凭据环境；全量保留网络供现有HTTP/DNS测试，新Rust单测自带禁网。ops复用已绑定2105c084，回测后端1eac9f85；实际查找优先级指向HOME缓存backtest而非私有副本，SHA与副本一致；该路径身份来自确定性解析核对，不冒称exec追踪。PyO3扩展SHA与路径亦入证据，未重建未改变的共享回测/信号内核。
7. **跳过保留**：3个旧K线种子/归档db_cleanup依赖用例为固定skip；2个旧前端用例因未配置XNLH_NODE_BIN且PATH无node；1个fresh release real smoke因本候选私有target无release real。按源码条件与同环境核对6项，不重复全套pytest“测掉skip”；未选20项也不升级为通过。单独新Go配置前端测试的Windows Node回退不等于这两个旧用例已验证。

完整[原始收据、差分边界及运行器](EXIT_RESIDUAL_FIX_EVIDENCE_CODEX_20261021.json)；原始log/JSON保留scratch/exit-residual-fix-20261021。正式测试和业务逻辑已提交Git，运行器全文先归档再清理。

## 自审结论与未做事项

- 出口的cache在真实evaluate_exits入口已合并本轮持仓，然后才处理真实成交/可信复核；本补丁只对原列表里仍存在的标的复制确认结果，全平过滤在前，没有将整份cache替换账户视图。
- 没新增延时或账户查询，没有改变reduce-only方向/精度、cloid、通知、持久化事务和风险锚点；正式测试覆盖相应守卫。测试使用模拟Broker IO与真实引擎/SQLite，不是交易所HTTP/撮合端到端。
- 用户明确不启用子Agent，本轮无独立Agent审阅；不以“全绿”替代这项事实。
- 没构建/安装生产release real，没连接生产、读取生产库、通知、开Gate或部署。线上仍是此前取证版本，当前修复仅候选；不声称实盘已经修好。下一步涉及engine核心改动，需用户明确确认核心差分并批准合main，生产发布仍另行报备/授权。
- Q1/L3、真实成交/通知送达与其他观察/冻结事项未改成完成，不因本次修复扩大平台或策略范围。

## 最终全量原始输出

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            ( 5.07s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 0.32s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 6.0 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.22s) — 146 files
  [PASS] F821             ( 0.08s) — all clean
  [PASS] PARAM_AUDIT      ( 1.03s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (116.22s) — 450 passed, 6 skipped in 115.35s (0:01:55)
  [PASS] PARITY_CONTRACT  ( 1.27s) — 2 passed, 20 deselected in 0.88s
  [PASS] INTEGRATION      ( 1.99s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 2.23s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.44s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 101 处（豁免）
  [PASS] OPS_PARITY       ( 1.72s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               (17.90s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.00s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 148.49s]
===========================================================================
```
