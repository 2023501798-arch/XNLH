# OPEN01 951e5ff 集中复核

代号codex；基线4f03675；对象951e5ff。结论Block，暂不跑全量门禁。未连接生产，未修改或部署业务代码。以下是原R1–R6尚未满足的接口/状态交接，不另扩新平台。

## 已落实的部分

- R1的120秒自动释放已经删除；NotFound保留。
- 不再用limitPx冒充成交价，开始查询userFills；订单数值字段大部分严格校验。
- 恢复已接入实际main调用的evaluate_exits_and_risk，dry-run恢复分支跳过。
- 坏JSON有锁定分支，COMMIT失败有ROLLBACK，删除失败保留内存锁；peak不再简单覆盖回退。

## B1 P1：成交集合不完整仍被升级为完整终态

client.rs:1442只调用get_my_trades(None)，未用意图起始时间/分页/截断状态；:1965–1987对任意非空匹配fill集合直接返回Filled或部分取消，不验证累计数量是否符合订单终态。真实get_my_trades:1007/1015–1016还将缺失time/oid/tid默认为0，缺tid的多笔记录被:1928–1930误去重。

确定反例：origSz10，真实4@100+6@110，传入窗口仅6@110，解析返回Filled数量6/均价110；应为完整10/均价106或Unknown，不得以子集提交并删除意图。查询失败还被吞为Vec::new，不能和完整成功空集合混同。

返工：真实HTTP接线提供带起始时间和分页/截断证明的成交证据，严格身份解析与去重，聚合数量与终态约束核对。数量不足、超额、缺身份、缺页、查询失败均保持未决；不得仅修改mock返回值。unknownOid时仍需检查已取得的可靠cloid成交证据，不能在:1798提前丢弃，保留订单终态未知与已知成交事实的区别。

## B2 P1：订单及持仓归属仍只做部分校验

client.rs:1921–1924用oid相同OR cloid相同匹配，允许两个身份矛盾；未核订单side与成交side是否一致、是否符合本地意图。响应cloid仍可缺失，接口未携带意图方向/数量验证。engine.rs:2754–2766仅同标的同方向就按当前全部仓位量挂保护，无法区分另一笔同方向人工/新生命周期仓位。

返工：可获得的oid/cloid必须一致，明确不可得字段的绑定证明；订单、成交、意图方向/数量互相校验。同标的同方向不是充分归属，必须有生命周期/成交关联，冲突保留并告警，不把现存人工仓元数据写成本意图。

回归：同oid异cloid、同cloid异oid、买单关联卖fill、当前同方向另一仓，均不提交/删除原意图、不覆盖另仓参数或挂错误保护。

## B3 P1：未终态部分成交的持续更新及时间仍错误

db.rs:670–675对已有entry_px不更新；:689只插首个position_opened事件。首次部分成交0.4@100，下一轮累计1@106，entry_px与事件仍留在100/0.4，sl_pct却已按106更新，后续ensure_exchange_sls可能用旧entry_px和新sl_pct计算另一止损。保留peak是对的，但不能因此冻结同一订单尚在变化的真实累计均价/数量。

engine.rs:2691/2819及Open分支选last_fill_time_ms，db首次写入后不再更新：如果多笔成交在第一次恢复前都发生，计时从最后一笔开始，被动顺延。真实开仓持有计时应明确定义并使用首笔有效成交时点，重复恢复不改变该起点。

返工：绑定trade_id/cloid再更新同生命周期累计成交事实、加权均价和相应止损，保持事件/审计可追溯且无重复成交；真实持仓均价与历史累计均价区别处理。新旧生命周期不得只凭symbol共用峰值/时间。回归两轮递增部分成交、真实价格变化、已推进peak、首次恢复前多笔成交、同symbol旧意图冲突。

## B4 P1：恢复交接仍有非原子结束与局部快照覆盖

- engine.rs:2727–2750（及部分取消同类路径）看到当前空仓便先删意图再let_写entry_fill_already_closed；零成交取消也分开delete+event。事件写入失败/中途退出即丢证据；已成交已平仓路径还没有原去重键与成交/退出账务的明确归属处置，不能用空仓替代已完成生命周期核实。
- engine.rs:2795/对应部分成交分支调用update_cached_positions(&[pos],false)，而false语义是替换完整缓存，处理A可能抹去B。应合并单标的观察或提交完整可信快照。
- evaluate_exits_and_risk先取一份positions，恢复又查询一份但返回后继续用前一份；不得让较旧空快照在恢复成功后重新覆盖新持仓、参与外部平仓判断。需明确单轮快照与恢复更新的一致性。

返工：终态记录/去重及意图删除同事务；失败保留身份和锁，已成交仍保护已知当前敞口。空仓且确有历史成交要保留与退出事实对应的审计/去重，证据不足不能声称已闭合。回归两标的并存、恢复中查询从空变有仓、删除/事件失败、历史已成交已平仓但去重缺失。

## codex 独立反向探针

在独立worktree恢复951e5ff的Rust源码，临时仅向hl-client引入scratch中的三项测试，调用真实parse_order_status_and_fills；复用编译缓存但实际重新编译quant-core与hl-client源。命令：

```bash
CARGO_TARGET_DIR=/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/quant-rs/target cargo test -p hl-client codex_open01_ -- --nocapture
```

结果：0 passed / 3 failed / 17 filtered out，cargo退出101（工具外壳报告exit1）；三项均按正确期望Unknown断言，旧草稿实际返回Filled：

1. 不完整fills：total_sz6，avg_px110，fill_count1；
2. 同oid但cloid冲突：total_sz10，avg_px110；
3. 买单关联卖fill：total_sz10，avg_px110。

这是新增反向用例揭示缺口，不是重跑原20项突然失败；未声称本轮独立跑过182项或完整门禁。以下归档探针全文供原分支改为正式回归，临时源文件及测试接线在收工时撤回。

```rust
use super::*;

fn probe_order() -> serde_json::Value {
    serde_json::json!({"status":"order","order":{"status":"filled","order":{
        "coin":"xyz:SNDK","side":"B","limitPx":"120","origSz":"10","sz":"0",
        "oid":123,"cloid":"0x11111111111111111111111111111111","reduceOnly":false
    }}})
}
fn probe_fill(oid:u64, cloid:&str, sz:f64) -> HlFill {
    HlFill {symbol:Symbol::new("SNDK"),side:"B".into(),px:110.0,sz,time_ms:1792320000000,
        fee:0.0,closed_pnl:0.0,dir:"Open Long".into(),oid,tid:5,cloid:Some(cloid.into())}
}
#[test]
fn codex_open01_incomplete_fills_must_stay_unknown() {
    let cloid="0x11111111111111111111111111111111";
    let actual=parse_order_status_and_fills(&probe_order(),&[probe_fill(123,cloid,6.0)],&Symbol::new("SNDK"),cloid).unwrap();
    assert!(matches!(actual,OrderStatusQuery::Unknown(_)),"incomplete fill set accepted: {actual:?}");
}
#[test]
fn codex_open01_conflicting_identity_must_stay_unknown() {
    let cloid="0x11111111111111111111111111111111";
    let actual=parse_order_status_and_fills(&probe_order(),&[probe_fill(123,"0x22222222222222222222222222222222",10.0)],&Symbol::new("SNDK"),cloid).unwrap();
    assert!(matches!(actual,OrderStatusQuery::Unknown(_)),"contradictory cloid accepted: {actual:?}");
}
#[test]
fn codex_open01_conflicting_direction_must_stay_unknown() {
    let cloid="0x11111111111111111111111111111111";
    let mut fill=probe_fill(123,cloid,10.0);
    fill.side="A".into(); fill.dir="Open Short".into();
    let actual=parse_order_status_and_fills(&probe_order(),&[fill],&Symbol::new("SNDK"),cloid).unwrap();
    assert!(matches!(actual,OrderStatusQuery::Unknown(_)),"sell fill accepted for buy order: {actual:?}");
}
```
