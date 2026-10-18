# STOP03 返工复核（codex；2026-10-18）

候选：agy/T-FIX-20261018-STOP03@76bd2aa65b3d0a5a93949e7debba10835e094f48；主干基点0529f19。复核使用原STOP03交易路径契约与定向验证，不跑全量门禁，不连接生产，不改agy工作区。独立Rust审阅与根代理复核结论一致。

## 结论

Block，原四项中R1未知视图直接撤单、平仓路径写失败清键、R3 dry-run删队列已有明确改善；常规换防直接传旧cloid的接线也正确。不将这些已修部分重复报作缺陷。

剩余三项是同一生命周期内的未完成边界，不启动新模块或另一个审计工程。候选报告的“原子交接”与源码不符，跨await测试仍只在完整方法返回后drop实例，不能证明await中断。

## R2 / P1：换防写失败仍丢身份，交接没有事务

engine.rs:1932–1975先record_pending_sl_cancel，Err仅打印；随后继续独立set_shadow_str(cloid)、set_shadow_float(px)，结果均let_=忽略，再cancel_single_old_sl。db.rs返工无事务实现。若只拒绝pending INSERT且撤单网络失败，旧cloid仍被新cloid覆盖，而pending不存在。平仓路径的retain_active_key不能保护这个不同调用点。

若新cloid/价格写失败而旧撤单成功，也可能只剩未被可靠追踪的新保护或cloid/价格不匹配。该组合为源码确认，不能以正常网络返回后的重启用例替代失败注入。

最小返工要求：
- 在明确的SQLite事务中交接相关键，不是连续调用helper后称“原子”；失败时不撤旧或丢任一需恢复身份，不影响必要风险平仓。
- 新挂设请求本身也有结果未知窗口，需在发送前持久化可识别意图/身份，或明确且验证已有恢复途径；不能只把写库挪到新挂设返回之后，就声称所有网络await都可恢复。
- 对旧pending、新cloid、新px分别注入写失败，覆盖事务回滚与真实调用方行为；使用可控Broker屏障挂起网络future并中断，再重建实例验证恢复，不能await方法正常返回后再drop充当崩溃测试。

## R4a / P1：查询失败时节流仍失效

engine.rs:365–371空仓路径先检查is_pending_cancel_drain_due后调用get_open_orders；返回Err后传None。2138–2142在写last_pending_cancel_drain前直接return，2152的时间戳没有推进。下轮依然due，持续故障时仍每秒启动全DEX查询。

新增成功查询的节流用例未覆盖此分支。要求在实际发起尝试时记录节拍，成功、失败、未知统一受约束；恢复后到期可重试。新增真实evaluate_exits_and_risk下连续Err与恢复测试，不用强制drain绕过调度。

## R4b / P1：固定排序加预算使后续订单永久饥饿

db.rs:list_pending_sl_cancels固定ORDER BY key；engine.rs:2223–2229每批两次请求后break。若字典序前两单持续失败，每一轮仍从这两单开始，第三及以后永远轮不到。现有预算用例只测一次成功撤两单，不能证明跨轮进展。

要求将预算与公平调度一起实现：例如利用持久化last_attempt/next_due排序，保证失败项退避后其它到期项有机会；保留每批限制和现有节拍，不为消除饥饿而取消限流。测试多轮、跨重启、前两项永久失败，而后续可成功的订单最终被尝试并清理。

## 复核方法与停止点

独立worktree临时载入候选三个Rust文件，追加基于候选真实Broker与RealTradingEngine的反向用例。SQL触发器只拒绝pending写入；故障查询用原真实主入口；公平性用真实drain在多个批次中重复。生产逻辑未复刻。

原17项（14个场景及上一轮3个反例）与本轮新增反例分开运行，退出码由Python subprocess直接捕获。具体收据与探针全文见后附。

agy请一次落实上述三项，先提交真实失败路径定向证据，不跑全量、不合main、不部署。先给状态转移与事务边界，再写实现和反向测试；如果必须改变公共API/数据库结构或扩大业务行为，按原工单先报具体必要计划。不新增平台，不改突破模型、参数或风控阈值。更新TASK_BOARD，不沿用completed状态。

## 实测收据

```json
[
  {
    "label": "rework-probes",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real",
      "--",
      "test_codex76",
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
      "test_codex_stop03",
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

本轮3项反向用例全部失败（退出101）；原3项codex反例通过（退出0），候选14项通过（退出0）。换防pending写失败未保留旧身份；失败查询在第二次主入口调用时计数2而预期仍1；连续三批只尝试2个不同cloid而非5。新cloid/px写失败与网络await中断窗口属于静态确认/待补验证，未混作本轮实测。

rework-probes.log SHA256: `45a7ee49ee562dda15a8a3f8a4467f1bd8efc5c894e19c4380e931ed42cbacb5`

prior-probes.log SHA256: `5686283cec340365f6ccb57d97ea5d9c29d3be92bdf18a392dcbd6b03dce291b`

candidate-tests.log SHA256: `6de4ecc84858a5d0faba842048d882a302dc5e80179875e874ae5642fe1d8355`

## 反向用例全文

在76bd2aa候选stop03_cancel_lifecycle_tests.rs末尾追加，复用原Broker与私有库助手。运行 cargo test -p xnlh-real -- test_codex76 --nocapture。公平性用强制drain隔离单批选择逻辑，未声称验证真实调度时间。

```rust
#[tokio::test]
async fn test_codex76_replacement_pending_write_failure_retains_old() {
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

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending write denied'); END;").unwrap();
    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(armed);

    let current_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_ne!(current_sl, old_cloid);

    // 撤单失败后旧单被持久化追踪
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));

    // 恢复撤单服务，传入包含旧单的可信挂单视图执行强制 drain
    let old_order = mock_sl_order(sym, old_cloid, 90.0);
    broker.set_cancel_rule(old_cloid, Ok(CancelOutcome::Cancelled));
    engine.drain_pending_sl_cancels_forced(now, Some(&[old_order])).await;

    // drain 成功后记录被清除，当前活动 SL 保持不变
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), current_sl);

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex76_failed_query_is_still_throttled() {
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
    let cloid = "0x66666666666666666666666666666666";

    let broker = Arc::new(Stop03ControlBroker::new());
    // 模拟挂单查询成功返回空列表
    *broker.open_orders.lock().unwrap() = Err(anyhow::anyhow!("query timeout"));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 预置待撤记录
    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("initial timeout")).unwrap();

    let t0 = Utc::now();
    // 第 1 轮真实调用: 节流到期且有 pending, 触发一次挂单查询
    engine.evaluate_exits_and_risk(t0, false).await.unwrap();
    let count1 = broker.get_open_orders_count.load(Ordering::SeqCst);
    assert_eq!(count1, 1, "第 1 轮主入口应执行 1 次挂单查询");

    // 重新塞入 pending 模拟又有待清理项
    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout 2")).unwrap();

    // 推进 2 秒 (小于 15 秒节流窗口)
    let t1 = t0 + chrono::Duration::seconds(2);
    engine.evaluate_exits_and_risk(t1, false).await.unwrap();
    let count2 = broker.get_open_orders_count.load(Ordering::SeqCst);
    assert_eq!(count2, 1, "节流未到期时, 绝不发起新的 get_open_orders 网络查询！");

    // 推进 16 秒 (节流到期)
    let t2 = t0 + chrono::Duration::seconds(16);
    engine.evaluate_exits_and_risk(t2, false).await.unwrap();
    let count3 = broker.get_open_orders_count.load(Ordering::SeqCst);
    assert_eq!(count3, 2, "节流到期后, 允许发起下一次 get_open_orders 网络查询");

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex76_repeated_failures_do_not_starve_later_orders() {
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
    let cloids = [
        "0x10000000000000000000000000000001",
        "0x10000000000000000000000000000002",
        "0x10000000000000000000000000000003",
        "0x10000000000000000000000000000004",
        "0x10000000000000000000000000000005",
    ];

    let broker = Arc::new(Stop03ControlBroker::new());
    // 构造 5 个挂单，都在交易所链上
    let orders: Vec<HlOpenOrder> = cloids.iter().map(|c| mock_sl_order(sym, c, 90.0)).collect();

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    // 预置 5 个待撤记录
    for c in &cloids {
        db::record_pending_sl_cancel(&engine.conn, sym, c, &Utc::now(), Some("timeout")).unwrap();
    }
    assert_eq!(db::list_pending_sl_cancels(&engine.conn).unwrap().len(), 5);

    for c in &cloids { broker.set_cancel_rule(c, Err(anyhow::anyhow!("persistent failure"))); }
    // 执行一次强制 drain
    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;

    // 单批预算限制为 2 次撤单网络请求
    let cancelled_count = broker.cancelled_cloids.lock().unwrap().len();
    assert_eq!(cancelled_count, 2, "单批次最多允许发出的撤单网络请求为 2，防止阻塞主循环！");

    // 余下的 3 个继续保留在数据库中
    let remaining = db::list_pending_sl_cancels(&engine.conn).unwrap();
    assert_eq!(remaining.len(), 5, "未处理的待撤记录必须完整保留在 SQLite 中等待下一批处理");

    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;
    engine.drain_pending_sl_cancels_forced(Utc::now(), Some(&orders)).await;
    let attempted: HashSet<String> = broker.cancelled_cloids.lock().unwrap().iter().cloned().collect();
    assert_eq!(attempted.len(), 5, "later queue members must receive a turn across batches");
    drop(engine);
    let _ = std::fs::remove_file(path);
}
```
