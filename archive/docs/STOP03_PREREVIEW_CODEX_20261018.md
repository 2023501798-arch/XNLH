# STOP03 集中预审（codex；2026-10-18）

候选：agy/T-FIX-20261018-STOP03@46acc87fb940140b5b96df5951505fe772a2e231；基点0529f19。本单为预审，未批准核心路径合入、未合main、未连接生产。使用source-command-rust-review的交易契约清单，验证范围按AGENTS局部定向要求；未跑全工作区或全量发布门禁。

结论：Block，待返工。原始两个缺陷的方向成立，但“未知不盲撤、落盘失败不丢身份、dry-run不破坏追踪”的交付结论不成立。以下行号均针对候选46acc87。

## R1 / P1：查询未知及持仓降级没有成为撤单硬守卫

engine.rs:412–421真实get_open_orders错误分支传None；2149–2166只在Some时检查在场，None落入cancel_sl_cloid_hex。持仓degraded只影响对账分支，非空positions仍继续进入挂单检查与drain，没有传递持仓可信性。不能把取消请求自身再次报错后“队列还在”解释成没有盲撤。

候选场景6仅断言队列保留，故意让cancel再失败，从未检查Broker调用数。codex探针改用正常drain入口，断言None时真实撤单调用为0。

要求：生产入口与重试入口共同明确可信条件；未知/降级保留记录且无撤单写请求。受控测试应让cancel本来能够成功，仍断言调用为0；覆盖真实evaluate_exits_and_risk接线、非空部分持仓降级、查询恢复后才处理。

## R2 / P1：失败持久化与崩溃窗口仍会丢失订单身份

engine.rs:2016–2029和2053–2066写pending失败仅打印。随后换防1915–1917覆盖旧cloid；平仓2071无条件clear_sl_keys。codex对shadow_state加仅拒绝pending INSERT的SQLite触发器，真实cancel_exchange_sl先发生网络失败，再触发队列写失败，验证原活跃键或pending至少保留一份身份。

另一个静态确认窗口：新保护接受后先await撤旧，再写新cloid/价格。若在撤单请求返回前后中断，新保护尚未持久化；已有重启测试只在方法正常返回、队列已落盘后重建引擎，不能证明跨await恢复。此窗口部分继承原实现，但本单明确承诺重启可靠，属于同一订单生命周期必须补齐的缺口，不扩成其它策略整改。

要求：建立持久化意图/状态交接顺序，在危险网络await前保留需要恢复的旧、新身份；涉及多个键时原子交接。写失败不得继续清除或覆盖唯一身份，不把打印告警当可靠恢复。也不能为保护追踪而阻止必要风险平仓。覆盖换防与平仓的写失败、网络await取消/进程重建及多轮替换；正常恢复不能误撤已接受的新保护。

## R3 / P1：dry-run删除真实待撤队列

engine.rs:2081–2087枚举并删除所有pending后返回。已有dry-run用例只写DRY_RUN活跃键并调用cancel_exchange_sl，没有预置真实pending，也没有测试drain。共享账本若被误用于dry-run，真实待清理身份会被销毁；本轮不声称线上运行dry-run，问题是函数行为本身不满足本单约束。

要求：dry-run既不发撤单，也不删除或推进真实pending终态；模拟状态应隔离。新增真实cloid预置队列的断言，执行后内容保持，正常模式恢复仍可处理。

## R4 / P1：15秒节流没有覆盖空仓挂单查询，也未限制每批请求量

engine.rs:365–371每轮先get_open_orders再调用drain，15秒检查位于2090之后，故pending持续失败时1秒主循环仍反复启动完整多DEX扫描；hl-client get_open_orders对每个DEX串行HTTP并存在重试。drain批内也无请求间隔或批次预算，全部pending逐一撤销。单个全局last_drain不是逐请求节拍或超时预算，不能宣称遵守现有限速。

要求：将是否到期判断放到本单新增网络查询之前，复用已有节拍/退避机制，限制一次处理量与时间，避免清理在evaluate_exits之前长时间阻断必要退出。不要在已有有仓订单查询路径机械重复查询；重启仍须尊重已保存的重试状态或有明确保守规则。通过真实主入口和受控Broker计数验证“未到期不新增查询/撤单”、多pending限流及退出可继续执行。

## 验证与返工交付

codex独立worktree仅在验证期间载入候选三个Rust文件并追加探针，没有修改agy工作区。复用候选Broker与真实RealTradingEngine方法、私有SQLite，不实现另一套业务逻辑。结果见后附直捕收据。候选自带10用例与codex反向用例分开报告。

返工请一次覆盖R1–R4，不先跑全量；提交定向结果与真实接线测试供复核，再安排最终全量门禁。对未验证场景如实保留，不再写“不漏清、不误撤、强原子性”等超出证据的结论。不改策略/风控参数、公共API或目录；必要设计变更先按原工单边界报计划。

## 直捕结果

Python subprocess直接捕获子进程退出码；不是从PowerShell的$?或文本修正得出。

```json
[
  {
    "label": "codex-probes",
    "args": [
      "cargo",
      "test",
      "-p",
      "xnlh-real",
      "--",
      "test_codex_stop03",
      "--nocapture"
    ],
    "returncode": 101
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

候选自带10项全部通过；codex三项反向探针全部失败，退出101。未知视图撤单调用数实测1而非0；注入pending INSERT失败后原sl_cloid与pending均无身份；dry-run后pending丢失。R2崩溃窗口及R4为源码接线确认，未伪称已经实例级故障复现。

codex-probes.log SHA256: `1bb59bd37b3ea4fc7ff421316e1c8da645fe573df8acdd37d086425f22a36f54`

candidate-tests.log SHA256: `e855617f34cf877326dce23410d115b10835874e5eda9be8526ce259b04030ea`

## 反向探针全文

在46acc87候选的stop03_cancel_lifecycle_tests.rs末尾追加以下用例，复用原文件Stop03ControlBroker、taud01_db、taud01_cfg等。测试仅使用私有本地SQLite及受控Broker。运行 cargo test -p xnlh-real -- test_codex_stop03 --nocapture；不得写入生产。

```rust
#[tokio::test]
async fn test_codex_stop03_unknown_view_must_not_send_cancel() {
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
    broker.set_cancel_rule(cloid, Err(anyhow::anyhow!("timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout")).unwrap();

    // 当查询为 None (降级或未知) 且撤单请求依然失败时
    engine.drain_pending_sl_cancels(Utc::now(), None).await;
    assert_eq!(broker.cancelled_cloids.lock().unwrap().len(), 0, "unknown orders must not send cancel");

    // 绝不能盲目判定已撤销，记录必须继续保留！
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid));

    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex_stop03_failed_pending_write_must_retain_identity() {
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
    let active_cloid = "0x22222222222222222222222222222222";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(active_cloid, Err(anyhow::anyhow!("network timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    set_shadow_str(&engine.conn, &k_sl_cloid(sym), active_cloid).unwrap();
    engine.conn.execute_batch("CREATE TRIGGER fail_pending BEFORE INSERT ON shadow_state WHEN NEW.key LIKE 'pending_sl_cancel_%' BEGIN SELECT RAISE(FAIL, 'injected pending persistence failure'); END;").unwrap();
    engine.cancel_exchange_sl(sym, Utc::now()).await;
    let preserved = get_shadow_str(&engine.conn, &k_sl_cloid(sym)).as_deref() == Some(active_cloid)
        || check_pending_sl_cancel_exists(&engine.conn, sym, active_cloid);
    assert!(preserved, "failed pending write must not erase the only durable order identity");
    drop(engine);
    let _ = std::fs::remove_file(path);
}

#[tokio::test]
async fn test_codex_stop03_dry_run_must_preserve_real_pending() {
    let path = taud01_db();
    let conn = db::open_db(&path).unwrap();
    let mut cfg = taud01_cfg();
    cfg.dry_run = true;
    let factor = signal_builder::BreakoutFactor {
        hold_hours: MAX_HOLD_HOURS,
        wick_threshold: WICK_THRESHOLD,
        body_threshold: BODY_THRESHOLD,
        enable_sweep: ENABLE_SWEEP,
    };
    let sym = "XYZ-ARM";
    let cloid = "0x66666666666666666666666666666666";

    let broker = Arc::new(Stop03ControlBroker::new());
    broker.set_cancel_rule(cloid, Err(anyhow::anyhow!("timeout")));

    let mut engine = RealTradingEngine::new(
        broker.clone(),
        factor,
        crate::pool::SqliteUniversePool,
        conn,
        &cfg,
    )
    .await
    .unwrap();

    db::record_pending_sl_cancel(&engine.conn, sym, cloid, &Utc::now(), Some("timeout")).unwrap();

    // 当查询为 None (降级或未知) 且撤单请求依然失败时
    engine.drain_pending_sl_cancels(Utc::now(), None).await;
    assert_eq!(broker.cancelled_cloids.lock().unwrap().len(), 0, "unknown orders must not send cancel");

    // 绝不能盲目判定已撤销，记录必须继续保留！
    assert!(check_pending_sl_cancel_exists(&engine.conn, sym, cloid));

    drop(engine);
    let _ = std::fs::remove_file(path);
}
```
