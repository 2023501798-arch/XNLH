# STOP02 Rust 运维预审（codex；2026-10-17）

候选agy/T-FIX-20261017-STOP02-RS@06544b4，基点8c1aaca。暂缓预审通过：两处P1假正常在本工单范围内，需限定返工；另补命令出口行为测试与报告证据校准。未合main、未连接生产、未部署，不进入全量门禁。

## R1：降级标记读取早于本轮查询

reconcile.rs:634–655先读positions_degraded再get_positions；真实HlClient在client.rs:784查询结束才更新标记，新客户端初始false。一次查询由完整变部分失败，可能本轮summary仍正常；旧true后实际恢复也会误留失败。原mock只预置true、不在get_positions更新，漏掉时序。

codex独立真实编排反例：同一broker初始false，get_positions中store(true)并返回空集合，get_open_orders完整返回空，私有SQLite。实际：flag_after=true、summary_clean=true、summary_degraded=false，并打印空仓无单PASS。应在查询后检查本轮标记，在未知时停止完整性/保护正常结论，不用部分数据断言缺失。补同一broker false→true→false两轮与持仓/订单Err；恢复必须来自实际查询完成后的状态。

## R2：缺失/坏本地止损价绕过归属核验

query_shadow_sl_keys:223–227对非数字sl_px静默忽略；audit_position_protections的price_match缺价分支默认true。合法同CLOID、实际合格SL、本地sl_px缺失或not-a-price，均被认定OwnedMatch。本地负价也未拒绝，相对偏差除以负分母可错误满足<=0.001（该负价路径为静态推导，未本轮运行）。

codex用私有库与真实run_reconcile_with_broker独立验证两种输入：缺价及not-a-price，均summary_clean=true、owned=1、unknown=0。不能称已跟踪。缺失须归属未知；非法/零/负/NaN/Inf明确未知或错误，禁止默认匹配。只有本地价正且有限、双方合法cloid匹配且真实触发价在0.001相对容差内才能OwnedMatch。保留97.0正常价及价格圆整正对照，不改变生产阈值。

## R3：命令结果与报告证据

- 测试只调用编排拿Ok(summary)，生产summary→bail Err→main的?传播目前为静态核对。把生产实际调用的最小结果转换提为共用函数并行为验证：正常成功、缺保护/未知失败；缺trades表不能覆盖此前错误。无需新CLI框架或联网凭据。
- 报告第2节“修复后实际输出”含当前实现没有的标题/FAIL行；旧反例片段含基线没有的立即return Ok。改为真实捕获结果或明确标示意/静态推导，不能作为实测。旧缺陷与当前源码分开，不宣称已实测线上裸仓。
- 将源端NaN风险说清：get_positions内NaN会穿过size.abs()<1e-8判断，旧运维过滤可能丢弃；本候选audit已对非有限值报警。源端parse失败→零的继承风险仍独立，不称本轮已经修复或实测HTTP。

## 独立验证

codex独立worktree原样06544b4中，在现有tests模块临时追加两个错误行为刻画用例，使用该候选已有TestDir/setup_test_db/mk_pos/mk_order_full/MockReconcileBroker：一个动态降级broker，一个缺价/非数字价格的真实编排。quant-rs目录执行：

```bash
cargo test -p xnlh-ops --bin xnlh-ops -- --nocapture
```

退出0，79 passed / 0 failed / 0 ignored，1.89s（含原77及两项刻画）。关键输出：

```text
CODEX flag_after=true summary_clean=true summary_degraded=false
CODEX sl_px=None summary_clean=true owned=1 unknown=0
CODEX sl_px=Some("not-a-price") summary_clean=true owned=1 unknown=0
```

这里PASS证明错误可复现，不是正确回归；返工必须翻转断言。rust-reviewer独立静态复核同意R1/R2并指出R3证据缺口，未重复运行测试。未运行workspace或项目全量门禁；本轮有阻塞，未追加无必要的clippy/fmt重跑。原候选文件已恢复，探针源码在下附录归档，临时文件清理。

## 返工停止条件

原分支只修R1/R2、补R3共用命令结果转换测试及真实证据；定向test/clippy/fmt通过后推送交codex，不跑最终code_check --full，不开始其他实现，不合main、不部署。共享hl-client与xnlh-real不动。初始工单已要求这些场景，本次不扩大为所有API或目录改造。

## 附录：本次临时探针生成脚本

在06544b4独立worktree从根目录用WSL Python执行下列脚本后，按上方命令运行；测试完恢复reconcile.rs。脚本只向既有tests模块添加刻画，私有库由候选TestDir管理。

```python
from pathlib import Path

p = Path('quant-rs/bins/xnlh-ops/src/reconcile.rs')
s = p.read_text()
probe = r'''
    struct CodexFlipBroker { degraded: AtomicBool }
    impl ReconcileBroker for CodexFlipBroker {
        async fn get_positions(&self) -> Result<Vec<hl_client::HlPosition>> {
            self.degraded.store(true, Ordering::SeqCst);
            Ok(vec![])
        }
        async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> { Ok(vec![]) }
        fn positions_degraded(&self) -> bool { self.degraded.load(Ordering::SeqCst) }
    }
    #[tokio::test]
    async fn codex_probe_degraded_during_fetch() {
        let tmp = TestDir::new("codex_stop02_flip");
        let db = setup_test_db(&tmp);
        let b = CodexFlipBroker { degraded: AtomicBool::new(false) };
        let mut out = Vec::new();
        let r = run_reconcile_with_broker(20, &db, &b, "0x1111111111111111111111111111111111111111", &mut out).await.unwrap();
        println!("CODEX flag_after={} summary_clean={} summary_degraded={} text={}", b.positions_degraded(), r.is_all_clean(), r.positions_degraded, String::from_utf8_lossy(&out));
        assert!(r.is_all_clean(), "characterize current wrong result");
    }
    #[tokio::test]
    async fn codex_probe_missing_or_bad_stop_price() {
        for price in [None, Some("not-a-price")] {
            let tmp = TestDir::new("codex_stop02_px");
            let db = setup_test_db(&tmp);
            let cloid = "0x0123456789abcdef0123456789abcdef";
            let conn = Connection::open(&db).unwrap();
            conn.execute("INSERT INTO position_snapshots VALUES ('2026-10-17 12:00:00','SAMSUNG',10.0,100.0)", []).unwrap();
            conn.execute("INSERT INTO shadow_state VALUES ('sl_cloid_SAMSUNG',?1)", [cloid]).unwrap();
            if let Some(px) = price { conn.execute("INSERT INTO shadow_state VALUES ('sl_px_SAMSUNG',?1)", [px]).unwrap(); }
            drop(conn);
            let broker = MockReconcileBroker::new(vec![mk_pos("SAMSUNG",10.0)], vec![mk_order_full("SAMSUNG","A",10.0,true,true,Some("Price below 97.0"),Some(cloid),999)], false);
            let mut out = Vec::new();
            let r = run_reconcile_with_broker(20,&db,&broker,"0x1111111111111111111111111111111111111111",&mut out).await.unwrap();
            println!("CODEX sl_px={price:?} summary_clean={} owned={} unknown={}",r.is_all_clean(),r.owned_match_count,r.unknown_attribution_count);
            assert!(r.is_all_clean(), "characterize current wrong result");
        }
    }
'''
idx = s.rfind('}')
p.write_text(s[:idx] + probe + s[idx:])

```
