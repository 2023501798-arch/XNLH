# STOP03 第四轮预审（codex；2026-10-18）

候选agy/T-FIX-20261018-STOP03@78f76f9，主干基点0529f19。本轮仅本地源码和私有数据定向验证，不连接生产、不合main、不跑全量。沿用既有Rust交易契约；独立Rust审阅与根代理复核一致。

## 结论

Block。上一轮五项直接探针对应路径已有改善；不重复报已修的空仓入口、直接补偿失败保留、三次放单Err保留、正确区分limit/trigger等路径。下面三组仍是前序S1/S2/S4验收没有落实，并非新增研究或新工程。请先按状态转移和失败约束修正，再提交，不继续仅增加针对单个成功例子的分支。

## C1 / P1：有仓恢复函数仍污染drain时间戳

engine.rs:388有仓每轮成功get_open_orders后都调用reconcile_inflight_sls；2132恢复函数入口无条件last_pending_cancel_drain=Some(now)，即使没有任何inflight；454之后检查is_pending_cancel_drain_due恒不满足。有仓且挂单查询正常时，pending一直不能排空。所谓“节流仅由主入口负责”尚未实现。

要求：恢复函数不拥有drain节拍，只有明确的一处调度点检查/消费本轮许可。持仓保护的常规查询不应刷新待撤节拍；查询失败仍须受原退避约束。验证正常evaluate_exits_and_risk有仓多轮实际撤单及空仓终态清理，不能只看查询计数或forced方法。

## C2 / P1：两处转存写失败仍覆盖/删除唯一身份

- engine.rs:1925–1936旧inflight转pending的record结果let_=忽略；后续set_shadow_str仍覆盖inflight。候选报告称“原子转存”，但这一段没有事务或错误分支。
- engine.rs:2161–2168空仓恢复同样let_=写pending，随后无条件删除inflight。插入pending被拒绝时，这个孤儿单身份消失。

两处都使用仅拒绝pending INSERT的SQLite触发器验证，不是整库不可写导致读不到键。正常成功路径不代表失败路径也保留身份。

要求：把“写目标成功+移除/替换原身份”作为受检查的持久化交接：优先用同一事务，失败不发送新请求、不覆盖/删除原身份；成功后允许继续。不要只给函数加atomic注释，也不要只把错误打印出来。覆盖转存失败、恢复可写后推进、重启后源/目标身份仍可恢复；保持必要风险退出独立。

## C3 / P1：恢复在途单没有校验有效保护，仍可能换掉旧有效SL

reconcile_inflight_sls只按symbol/cloid匹配，再extract_order_trigger_px提取正数，就提交为active并将旧cloid送pending。未使用已有confirms_owned_stop等保护约束检查reduce_only、平仓方向、覆盖数量、触发方向、价格有限性。extract允许任意包含数字的文本和inf。报告所谓“核对方向与数量”没有对应实现。

有仓主分支在positions_degraded时也调用恢复函数；is_flat又依赖全账户cached_positions是否为空及影子键，而非该标的可信持仓。应从真实调用方传递可信性与该标的事实，不用过期影子键或别的标的持仓当作可以换防的证明。

要求：复用现有保护单确认约束，不创建第二套松散解析。新单确认为有效且覆盖当前可信持仓后才能替换旧保护；部分持仓降级、非减仓、错side、数量不足、错触发方向、无效/非有限价格及未知文本都保留未决状态，不撤旧、不伪报已武装。测试每次只改一个字段以区分缺哪项校验，并保留有效多空保护可正常恢复的正向对照。可信空仓按孤儿处理，与有效持仓恢复分开；dry-run不删除真实未决身份。

## 修复收口要求

本轮不增加新的生产接口、服务或研究模块，只修上述三个状态交界。请在写实现前把每个转存点的错误返回与删除条件逐个列清，并检查所有last_pending_cancel_drain赋值位置。正常入口至少同时断言调度次数、订单身份落盘、实际处理进展与有效旧保护保留。

定向通过再交codex，不提前全量、不合main、不部署。把TASK_BOARD从已完成改成真实返工状态。clippy输出有既存warning时如实记录，不写零告警。

## 独立验证方法

根代理在独立worktree载入候选三个Rust文件，复用原Stop03ControlBroker和真实RealTradingEngine，不复刻业务。新增4项用例覆盖：有仓普通主入口三个周期、supersede转存写失败、孤儿转存写失败、不合格恢复单替换旧SL。后附直接捕获的子进程退出码及测试全文；编译复用缓存但从该worktree候选源码构建。

## 实测直捕收据

```json
[
  {
    "label": "round4-probes",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real",
      "--",
      "test_codex78",
      "--nocapture"
    ],
    "returncode": 101
  },
  {
    "label": "prior-probes",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real",
      "--",
      "test_codex15",
      "--nocapture"
    ],
    "returncode": 0
  },
  {
    "label": "candidate-tests",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real",
      "--",
      "test_stop03",
      "--nocapture"
    ],
    "returncode": 0
  }
]
```

codex78四项全部失败，子进程退出101；codex15五项及候选test_stop03十四项通过，分别退出0。C1实测三轮没有目标撤单；C2两个触发器反例均丢源身份；C3坏新单确实覆盖了旧cloid。其余单字段/降级/非有限等组合为静态缺口与返工验收要求，未冒称全部运行。

round4-probes.log SHA256 `aa1cd3274d270045770cbc7710474ad37e1a13747872872889e3214f7c3f8250`

prior-probes.log SHA256 `641a6e3c7e4a7dbfc344bcf68b3604926a6f935f8f3e9c2324b921c21a4dc704`

candidate-tests.log SHA256 `e5d72f5ea1b79da88ef86f765a0ff7d12bab95b271db73a1fe6e334865158451`

## 复现用例全文

在78f76f9候选stop03_cancel_lifecycle_tests.rs末尾追加，复用原真实Broker接口与私有SQLite助手，不改生产函数。运行cargo test -p xnlh-real -- test_codex78 --nocapture。

```rust
#[tokio::test]
async fn test_codex78_positions_path_actually_drains() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let old_cloid = "0x11111111111111111111111111111111";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(old_cloid, Err(anyhow::anyhow!("transport timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    let pending = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();
    *broker.positions.lock().unwrap() = vec![HlPosition { symbol: Symbol::new(sym), size: 1.0, entry_price: Price::new(100.0), unrealized_pnl: 0.0, return_on_equity: 0.0, liquidation_price: None, margin_used: 10.0, max_leverage: 2 }];
    let mut active = mock_sl_order(sym, old_cloid, 97.0);
    active.side = "A".into(); active.trigger_condition = Some("Price below 97.0".into());
    *broker.open_orders.lock().unwrap() = Ok(vec![active, mock_sl_order(sym, pending, 90.0)]);
    db::record_pending_sl_cancel(&engine.conn, sym, pending, &Utc::now(), Some("retry")).unwrap();
    let now = Utc::now();
    for seconds in [0,16,32] { engine.evaluate_exits_and_risk(now + chrono::Duration::seconds(seconds), false).await.unwrap(); }
    assert!(broker.cancelled_cloids.lock().unwrap().contains(&pending.to_string()), "normal nonflat main loop must actually retry pending cancels");
    drop(engine); let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_failed_supersede_transfer_preserves_identity() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let old_cloid = "0x11111111111111111111111111111111";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(old_cloid, Err(anyhow::anyhow!("transport timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    let unresolved = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending denied'); END;").unwrap();
    broker.place_should_fail.store(true, Ordering::SeqCst);
    engine.arm_exchange_sl(sym, 1, 95.0, 1.0, Utc::now()).await;
    assert!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref() == Some(unresolved) || check_pending_sl_cancel_exists(&engine.conn, sym, unresolved), "failed transfer must not permit overwriting unresolved identity");
    drop(engine); let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_failed_orphan_transfer_preserves_identity() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let old_cloid = "0x11111111111111111111111111111111";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(old_cloid, Err(anyhow::anyhow!("transport timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    let unresolved = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending denied'); END;").unwrap();
    engine.reconcile_inflight_sls(&[mock_sl_order(sym, unresolved, 95.0)], Utc::now());
    assert!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref() == Some(unresolved) || check_pending_sl_cancel_exists(&engine.conn, sym, unresolved), "failed orphan transfer must retain inflight");
    drop(engine); let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex78_invalid_recovered_order_never_replaces_valid_sl() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let cfg = taud01_cfg();
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let old_cloid = "0x11111111111111111111111111111111";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(old_cloid, Err(anyhow::anyhow!("transport timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    let unresolved = "0x33333333333333333333333333333333";
    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), unresolved).unwrap();
    engine.cached_positions.push(HlPosition { symbol: Symbol::new(sym), size: 1.0, entry_price: Price::new(100.0), unrealized_pnl: 0.0, return_on_equity: 0.0, liquidation_price: None, margin_used: 10.0, max_leverage: 2 });
    let mut bad = mock_sl_order(sym, unresolved, 95.0);
    bad.side = "B".into(); bad.reduce_only = false;
    bad.quantity = Quantity::new(0.1).unwrap();
    bad.trigger_condition = Some("Price above 95.0".into());
    engine.reconcile_inflight_sls(&[bad], Utc::now());
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref(), Some(old_cloid), "wrong-direction undersized nonreduce order cannot supersede valid SL");
    drop(engine); let _ = std::fs::remove_file(path);
}
```
