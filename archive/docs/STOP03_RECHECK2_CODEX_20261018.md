# STOP03 第三轮预审（codex；2026-10-18）

候选agy/T-FIX-20261018-STOP03@15c5398；基点0529f19。仅本地定向审阅，未连接生产或合main。独立Rust审阅与根代理实测分开：本轮5个反向用例全部失败，原6项codex76及14项场景通过。不是因为测试数不足而拦截，而是已有生产接线没有执行声称的行为。

## 结论：Block

SQLite事务主体、公平排序、查询失败推进节拍已有实现；不要撤销这些已修部分。剩余四组是本次新增inflight和节流接线的具体错误；一次处理，不新增平台、不改策略参数、不扩展其他模块。

## S1 / P1：入口与内部双重节流，真实主入口永远不排空

engine.rs:367及455先设置last_pending_cancel_drain=Some(now)，紧接着调用正常drain；2199–2202以同一个now检查间隔<15而直接返回。每个到期周期都重复此过程。有仓、空仓生产接线都受影响，forced helper跳过该检查。

实测在原真实evaluate_exits_and_risk成功查询空挂单之后，pending没有删除，test_codex15_main_loop_actually_drains失败。原节流用例只数查询次数而不验证实际处理效果，不能覆盖此错误。

要求：一处拥有“检查到期+消费本次尝试”职责，查询失败也消费节拍，但取得执行资格后本轮处理必须实际运行；不能把生产入口改成无条件force解决表象。测试必须走普通主入口，验证查询次数、实际撤单或可信终态清理、未到期无操作、到期可继续，以及有仓/空仓分支。

## S2 / P1：结果未知时仍销毁在途身份

- engine.rs:1985–1986：事务失败补偿撤新单结果let_=忽略，随后立即删inflight。若补偿也超时/Failed，新单实际仍可能存活而唯一身份消失。
- 2009–2010：三次place Err后删inflight。传输Err不等于交易所明确拒绝。
- db.rs:224–231：clear_sl_keys新增无条件删除sl_inflight，但cancel_exchange_sl只核实active cloid，没有处理独立在途新单。
- engine.rs:1917每标的单槽写入；旧inflight未决时再次调用arm，会覆盖前次未知身份。不能用下一次新登记掩盖上一次未知订单。

前两项分别由test_codex15_compensating_cancel_failure_keeps_new_identity、test_codex15_transport_errors_keep_inflight实测失败；后两项为静态调用关系确认，本轮未伪称全部故障注入。

要求：未知身份直到可信终态或原子转存后才能删除；补偿失败也进入相同可恢复生命周期。清理active和清理inflight职责分开；未决项不能被新请求覆盖。保留现有SQLite能力即可，不另建任务平台。加入补偿超时/业务失败、放单传输失败、平仓清键及再次挂设组合测试。

## S3 / P1：空仓且仅inflight时没有恢复入口

engine.rs:366要求has_pending_sl_cancels才查挂单；另一条恢复入口又要求positions非空。重启为空仓、只有sl_inflight而无pending时永远不触发可信查询。

test_codex15_flat_inflight_only_gets_reconciled在真实主入口仅预置inflight，查询次数实际0而预期1，失败。原挂起重启测试显式重建非空仓位，漏掉此分支。

要求：只存在inflight也应参与受节流的恢复；可信持仓空仓时按孤儿清理规则处理，不盲目把单转成有效持仓保护。查询未知保留身份，到期恢复再推进。测试持仓已退出、挂设结果晚到以及单独inflight重启场景。

## S4 / P1：恢复把限价写成触发价

engine.rs:2077–2087将order.limit_px写入k_sl_px和事件trigger_px。sl_limit_px本就按方向施加滑点，真实limit与trigger不同；后续confirms_owned_stop依据trigger_condition校验，错误价格将导致保护误判或重复换防。

test_codex15_recovery_preserves_trigger_not_limit使用同一挂起恢复入口与真实reconcile_inflight_sls，保留trigger为95，令limit为93.1，实测k_sl_px写入93.1而预期95，失败。原mock同时令limit/trigger均95，隐藏了价格口径差异。

要求：在途意图保留必要的原始触发价、数量、方向与身份等恢复依据，或复用已有可信完整信息；恢复时核对实际订单归属、保护类型与字段，不用limit冒充trigger。多空均覆盖limit!=trigger，缺字段/非法记录保持未知而非伪造有效保护。不因修此点改变实际策略止损参数。

## 一次返工的验收顺序

1. 先用状态表列出active/pending/inflight在挂设前、请求未知、接受、事务失败、补偿失败、平仓、重启的保留/转存/删除条件，写清唯一节流归属。
2. 将本报告5个探针与上述静态确认组合补入正常入口用例，旧实现失败；实现修正后再验证全部相关场景。
3. 主入口验证不能只断言发起查询，也要断言处理真正推进；forced只用于隔离内部逻辑，不能代替生产接线。
4. 定向通过后推送交codex，不提前跑全量门禁。不合main、不部署、不碰生产。

根代理原始收据和测试全文附后；测试只使用受控Broker及私有SQLite。编译缓存复用不代表复用旧可执行文件，本轮cargo从独立worktree源码编译。

## 直捕收据

```json
[
  {
    "label": "round3-probes",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real",
      "--",
      "test_codex15",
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
      "test_codex76",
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

round3-probes.log SHA256 `f3c518b8fa05737a4e1ae7ad51b5c151d7159bb6a70e11a2376b6e35c82b7260`

prior-probes.log SHA256 `5fa2329db0cdbfbba8dc076988a5049b4178ba501dc26269bcd8cd4949921628`

candidate-tests.log SHA256 `e40d5e5ce402f5ba839150c0c7a47c4e8815cfc78a4c8011722e13e9c7d446f2`

## 复现方法与测试代码

在候选15c5398的stop03_cancel_lifecycle_tests.rs追加下述用例。Broker仅增加故障注入开关：结构体all_cancel_fail: Arc<AtomicBool>，new初值false；cancel_by_cloid记录调用后，若该开关为true则返回anyhow transport cancel timeout。其它生产代码不改。编译运行cargo test -p xnlh-real -- test_codex15 --nocapture，退出101、5项失败。

```rust
#[tokio::test]
async fn test_codex15_main_loop_actually_drains() {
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
    *broker.open_orders.lock().unwrap() = Ok(vec![]);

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
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, cloid), "real main loop must drain a confirmed absent order");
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
async fn test_codex15_compensating_cancel_failure_keeps_new_identity() {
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

    // 注入失败 1: 阻止 pending_sl_cancel 写入，验证原子事务回滚与旧单身份保留
    engine.conn.execute_batch("CREATE TRIGGER deny_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'pending write denied'); END;").unwrap();
    broker.all_cancel_fail.store(true, Ordering::SeqCst);
    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(!armed, "换防持久化事务写入失败时必须返回 false，绝不冒充成功！");

    let current_sl = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap();
    assert_eq!(current_sl, old_cloid, "事务回滚后，旧止损单身份完好保留在活跃键中，绝不丢失！");

    // 旧单绝不能被发起撤单
    assert!(
        !broker
            .cancelled_cloids
            .lock()
            .unwrap()
            .contains(&old_cloid.to_string()),
        "事务回滚时绝不能向交易所发出旧单撤单请求！"
    );

    let new_hex = broker.placed_intents.lock().unwrap().last().unwrap().client_order_id.to_hex();
    assert!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).as_deref() == Some(new_hex.as_str()) || check_pending_sl_cancel_exists(&engine.conn, sym, &new_hex), "failed compensation must retain accepted new order identity");
    drop(engine); let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex15_transport_errors_keep_inflight() {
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
    let old_cloid = "0x55555555555555555555555555555555";

    let broker = Arc::new(Stop03ControlBroker::new());
    // 模拟新挂单失败
    broker.place_should_fail.store(true, Ordering::SeqCst);

    let engine = RealTradingEngine::new(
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

    let now = Utc::now();
    let armed = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now).await;
    assert!(!armed, "新单挂设失败必须返回 false");

    // 旧保护必须依然完好无损
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), old_cloid);
    // 旧单绝不能出现在 cancelled_cloids 列表中
    let cancelled = broker.cancelled_cloids.lock().unwrap();
    assert!(!cancelled.contains(&old_cloid.to_string()));
    assert!(!check_pending_sl_cancel_exists(&engine.conn, sym, old_cloid));

    assert!(get_shadow_str(&engine.conn, &db::k_sl_inflight(sym)).is_some(), "transport Err is not proof of rejection");
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex15_flat_inflight_only_gets_reconciled() {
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
    *broker.open_orders.lock().unwrap() = Ok(vec![]);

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
    set_shadow_str(&engine.conn, &db::k_sl_inflight(sym), cloid).unwrap();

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
async fn test_codex15_recovery_preserves_trigger_not_limit() {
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
    broker.place_hang_enabled.store(true, Ordering::SeqCst);
    let notify = broker.place_hang_notify.clone();

    let engine = RealTradingEngine::new(
        broker.clone(),
        factor.clone(),
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), old_cloid).unwrap();
    set_shadow_float(&engine.conn, &k_sl_px(sym), 90.0).unwrap();

    let now = Utc::now();
    // 启动换防任务并在网络挂起处捕获中断
    {
        let arm_fut = engine.arm_exchange_sl(sym, 1, 95.0, 1.0, now);
        tokio::pin!(arm_fut);

        tokio::select! {
            _ = &mut arm_fut => panic!("arm_fut should not return while network is hung"),
            _ = notify.notified() => {},
        }
        // 离开此作用域即 drop arm_fut，模拟网络挂起 await 中断/超时/进程崩溃
    }

    // 验证现场:
    // 1. 在途意图 sl_inflight 必须已写入 SQLite
    let inflights = db::list_inflight_sls(&engine.conn).unwrap();
    assert_eq!(inflights.len(), 1, "网络挂起中断前必须已持久化在途意图");
    let (inflight_sym, inflight_cloid) = &inflights[0];
    assert_eq!(inflight_sym, sym);

    // 2. 原主键 k_sl_cloid 仍为 old_cloid (未被覆盖)
    assert_eq!(get_shadow_str(&engine.conn, &k_sl_cloid(sym)).unwrap(), old_cloid);

    // 3. 旧单绝未被撤销
    assert!(!broker.cancelled_cloids.lock().unwrap().contains(&old_cloid.to_string()));

    // 模拟进程崩溃/重启: drop 旧 engine，使用同一个 SQLite 库创建新 engine 实例
    drop(engine);

    // 在交易所链上, 该在途订单确实挂单成功了 (符合网络断开但链上挂单成功的真实场景)
    let mut placed_order = mock_sl_order(sym, inflight_cloid, 95.0);
    placed_order.limit_px = Price::new(93.1).unwrap();
    placed_order.side = "A".to_string(); // 多头平仓止损卖单
    placed_order.trigger_condition = Some("Price below 95.0".to_string());
    let mut old_order = mock_sl_order(sym, old_cloid, 90.0);
    old_order.side = "A".to_string();
    old_order.trigger_condition = Some("Price below 90.0".to_string());
    *broker.open_orders.lock().unwrap() = Ok(vec![old_order.clone(), placed_order.clone()]);
    broker.place_hang_enabled.store(false, Ordering::SeqCst);

    let conn2 = db::open_db(&path).unwrap();
    set_shadow_float(&conn2, &k_peak(sym), 100.0).unwrap();
    set_shadow_float(&conn2, &k_sl_pct(sym), 0.05).unwrap();

    let mut restarted_engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn2,
        &cfg,
    )
    .await
    .unwrap();

    restarted_engine.reconcile_inflight_sls(&[old_order.clone(), placed_order.clone()], now);
    assert_eq!(get_shadow_float(&restarted_engine.conn, &k_sl_px(sym)), Some(95.0), "trigger price must not be replaced by limit price");
    let pos = HlPosition {
        symbol: Symbol::new(sym),
        size: 1.0,
        entry_price: Price::new(100.0),
        unrealized_pnl: 0.0,
        return_on_equity: 0.0,
        liquidation_price: None,
        margin_used: 10.0,
        max_leverage: 2,
    };
    *broker.positions.lock().unwrap() = vec![pos];

    let t1 = now + chrono::Duration::seconds(5);
    restarted_engine.evaluate_exits_and_risk(t1, false).await.unwrap();

    // 重启后对账核验:
    // 1. 在途订单已在事务中被转正为当前活跃止损！
    assert_eq!(get_shadow_str(&restarted_engine.conn, &k_sl_cloid(sym)).unwrap(), *inflight_cloid);
    // 2. 旧订单已自动移入 pending_sl_cancel 队列！
    assert!(check_pending_sl_cancel_exists(&restarted_engine.conn, sym, old_cloid));
    // 3. 在途键已被清除
    assert!(db::list_inflight_sls(&restarted_engine.conn).unwrap().is_empty());

    // 推进排空 drain，旧单被可靠清理
    restarted_engine.drain_pending_sl_cancels_forced(t1, Some(&[old_order])).await;
    assert!(!check_pending_sl_cancel_exists(&restarted_engine.conn, sym, old_cloid));
    assert_eq!(get_shadow_str(&restarted_engine.conn, &k_sl_cloid(sym)).unwrap(), *inflight_cloid);

    drop(restarted_engine);
    let _ = std::fs::remove_file(path);
}
```
