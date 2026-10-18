# OPEN01 12a9347 集中复核

codex主审，Rust专审独立静态核对客户端；基线4f03675，对象12a9347。本轮仅离线定向取证，未连接生产、未跑全量门禁。本报告不撤销已修点、不增加新平台，列出原开仓生命周期契约尚未满足之处。

## 已修点

上一轮三项解析反例已正式覆盖：不完整常规数量、oid/cloid显式冲突、订单side与fill.side不一致。增加数量核对、first_fill_time、trade_id持久化、增量事件、终态事务与单标的缓存合并；常驻风险入口复用同一仓位快照。

## C1 P1：未终态部分成交事务失败时不再挂SL（回归）

engine.rs:3180–3204：Open且已成交部分的commit_entry_fill_tx失败分支只保留意图，arm_exchange_sl被放进成功else。与Filled/Cancelled分支失败仍保护的约束不一致。真实已成交仓位不能因为审计表写入失败而放弃本轮结构止损保护；随后普通ensure的兜底也不能替代原结构元数据。

最小修复：将已验证、可归属的当前敞口保护与元数据提交结果解耦；任何分支失败都保留意图/错误证据，同时仍执行必要保护。事务失败不允许泄漏/覆盖另一生命周期的元数据。

反例：Open已成交0.5，当前真实同向0.5，DROP event_log使提交失败，调用真实reconcile_inflight_entries，仍必须有reduce-only保护请求，且原意图留存。

## C2 P1：60秒请求年龄不能证明已经平仓

engine.rs:2758–2799及部分取消对应分支：历史订单Filled但当前快照空，intent.created_at年龄>=60就调用commit_inflight_closed_fill_tx结束意图。请求早并不表示成交早；可在请求61秒后刚成交、仓位快照尚未可见。事务再完整也只是原子写入了未经证实的“已平仓”。

最小修复：请求时间只用于重查/告警节拍；结案需与本订单/仓位生命周期对应的退出事实或明确一致性契约。缺证据保持已知成交、终态/当前持仓待核实，不造仓、不误结案。不能再换一个固定秒数。

反例：请求在61秒前，真实first/last_fill_time_ms=now，Filled且快照空，没有退出成交，必须保留意图。对应部分成交取消也覆盖。

## C3 原B1/B2剩余接线：意图方向、真实成交补齐与已知成交恢复

- query_order_by_cloid与parser依旧只传symbol/cloid，未传本地预期方向。order.side=A、fill.side=sell可以互相一致却与本地多单意图反向。缺/非法side仍在get_my_trades被默认sell；应严格解析并把持久化意图方向/数量带入真实HTTP链路验证。
- get_my_trades(None)仍是一次最近fills查询；没有意图时间窗、分页/截断及补齐路径。现有数量不足会正确Unknown，不再错结算，但旧订单恢复可能一直Unknown。未知状态应携带已可靠绑定的成交事实，不能unknownOid时仅返回字符串而完全失去结构止损/时间恢复能力。终态未知与已成交部分不是互斥状态。
- client.rs:2069/2102以固定1e-5判断真实成交是否存在，将已有合法非空小额fill变fills:None。数量核对容差不能充当成交存在阈值；有真实成交就必须保留，后续按交易所精度处理。

反向验证：本地多意图/订单和成交均卖、缺或garbage side；超出最近窗口的多页fill、分页失败/截断；unknownOid但有可绑定cloid成交和当前敞口；合法小额真实成交不归零。范围仍为原B1/B2，不能只在mock里填完整OrderFillSummary绕过真实client接线。

## C4 原B3/B4：恢复幂等及生命周期原子比较

db.rs:723起已有position_opened就无条件插position_fill_increment：同一未终态订单反复查询且成交没增加，也每次写“增量”。需记住累计数量/成交身份，仅真有变化时更新，不接受倒退的累计量或覆盖已推进的首笔时间/均价。

三个终态/成交事务删除entry_inflight前仍须在事务内比较预期cloid/trade_id，防止旧回调删除新意图。取消/已平仓路径不能不经归属核对就删除entry_trade_id。坏意图的trade_id、UTC、建议止损等必填/语义校验按原R5一并完善，不只字符串能解析。

反例：同一Open快照恢复两次增量事件不增加，下一批真实成交才增加一次；回退旧快照不得回写旧均价；事务前替换为另一意图，旧任务提交须失败且新意图及持仓身份原样保留。

## 验证记录与交付要求

本轮在独立worktree恢复候选Rust源码，临时scratch探针通过真实Broker mock及真实reconcile_inflight_entries分别构造C1/C2；原件测试接线收工撤回，探针全文归档如下。定向命令使用实际候选重新编译xnlh-real，依赖复用已有缓存，不以缓存测试二进制当源码证明。

执行 `cargo test -p xnlh-real codex_open01_ -- --nocapture`，0 passed / 2 failed / 186 filtered out，测试耗时0.08秒，cargo退出101（工具外壳exit1）。C1输出 `protection requests = 0`；C2输出 `intent deleted although fill occurred now and no exit evidence exists`。两者是独立新增反例实测，其余C3/C4为源码核对，不冒称全部动态复现或复跑186项。

返工在原agy分支集中完成C1–C4，先跑这些正确期望在旧稿失败，再实现并跑定向。不得预先跑全量门禁、合main或部署。修复后由codex集中复核，原业务范围及审批边界不变。

```rust
#[tokio::test]
async fn codex_open01_partial_db_failure_must_still_protect() {
    let path=taud01_db();
    let broker=Arc::new(AuditMockBroker::new());
    let factor=signal_builder::BreakoutFactor{hold_hours:MAX_HOLD_HOURS,wick_threshold:WICK_THRESHOLD,body_threshold:BODY_THRESHOLD,enable_sweep:ENABLE_SWEEP};
    let mut engine=RealTradingEngine::new(broker.clone(),factor,crate::pool::SqliteUniversePool,db::open_db(&path).unwrap(),&taud01_cfg()).await.unwrap();
    let sym="XYZ-PROBE";
    let now=Utc.with_ymd_and_hms(2026,10,8,15,0,0).unwrap();
    let cloid="0x11111111111111111111111111111111";
    let intent=db::InflightEntryIntent{symbol:sym.into(),cloid_hex:cloid.into(),trade_id:"TRD_PROBE".into(),direction:1,target_qty:1.0,limit_px:202.0,bar_time:"20261008_150000".into(),today_period:"2026-10-08-d".into(),suggested_stop_val:Some(196.0),created_at:now.to_rfc3339()};
    db::record_entry_intent(&engine.conn,&intent).unwrap();
    engine.metas.insert(sym.into(),AssetMeta::new(2,4,10.0));
    broker.set_positions(vec![HlPosition{symbol:Symbol::new(sym),size:0.5,entry_price:Price::new(200.0),unrealized_pnl:0.0,return_on_equity:0.0,liquidation_price:None,margin_used:50.0,max_leverage:2}]);
    broker.set_order_status(cloid,Ok(OrderStatusQuery::Open{oid:999,limit_px:202.0,orig_sz:1.0,remaining_sz:0.5,fills:Some(hl_client::OrderFillSummary{total_sz:0.5,avg_px:200.0,first_fill_time_ms:Some(now.timestamp_millis()),last_fill_time_ms:Some(now.timestamp_millis()),fill_count:1})}));
    engine.conn.execute_batch("DROP TABLE event_log;").unwrap();
    engine.reconcile_inflight_entries(now).await.unwrap();
    let count=broker.placed_orders.lock().unwrap().iter().filter(|x|x.reduce_only).count();
    assert!(count>0,"partial fill persisted unsuccessfully, but protection requests = {count}");
}

#[tokio::test]
async fn codex_open01_sixty_seconds_is_not_exit_proof() {
    let path=taud01_db();
    let broker=Arc::new(AuditMockBroker::new());
    let factor=signal_builder::BreakoutFactor{hold_hours:MAX_HOLD_HOURS,wick_threshold:WICK_THRESHOLD,body_threshold:BODY_THRESHOLD,enable_sweep:ENABLE_SWEEP};
    let mut engine=RealTradingEngine::new(broker.clone(),factor,crate::pool::SqliteUniversePool,db::open_db(&path).unwrap(),&taud01_cfg()).await.unwrap();
    let sym="XYZ-PROBE";
    let now=Utc.with_ymd_and_hms(2026,10,8,15,0,0).unwrap();
    let cloid="0x11111111111111111111111111111111";
    let intent=db::InflightEntryIntent{symbol:sym.into(),cloid_hex:cloid.into(),trade_id:"TRD_PROBE".into(),direction:1,target_qty:1.0,limit_px:202.0,bar_time:"20261008_150000".into(),today_period:"2026-10-08-d".into(),suggested_stop_val:Some(196.0),created_at:(now-chrono::Duration::seconds(61)).to_rfc3339()};
    db::record_entry_intent(&engine.conn,&intent).unwrap();
    broker.set_positions(vec![]);
    broker.set_order_status(cloid,Ok(OrderStatusQuery::Filled{oid:999,fills:hl_client::OrderFillSummary{total_sz:1.0,avg_px:200.0,first_fill_time_ms:Some(now.timestamp_millis()),last_fill_time_ms:Some(now.timestamp_millis()),fill_count:1}}));
    engine.reconcile_inflight_entries(now).await.unwrap();
    assert!(db::get_inflight_entry(&engine.conn,sym).unwrap().is_some(),"intent deleted although fill occurred now and no exit evidence exists");
}
```
