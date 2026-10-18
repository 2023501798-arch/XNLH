# OPEN01 7f97507 复核：剩余三项客户端接线

codex；基线4f03675；对象7f97507。结论：暂不放行全量门禁。限于原OPEN01成交事实契约，不新增模型或平台，不动生产。

## 已独立通过的部分

在独立worktree恢复7f97507 Rust源码，重编译hl-client及xnlh-real，依赖复用编译缓存。`cargo test -p hl-client`：25单测+3集成测试通过，退出0；`cargo test -p xnlh-real codex_ -- --nocapture`：9 passed、183 filtered out、耗时0.09秒，退出0。上轮两个真实恢复反例、幂等、倒退量及trade_id冲突、Unknown已知成交保护都通过。不再要求返工这些已修点，未重复跑192项及全量门禁。

## D1 P1：零预期成交与非零真实成交矛盾仍被确认终态

client.rs:2285–2299，Cancelled分支仅在`expected_fill_sz>0`时检查summary与预期量差；Open分支:2319–2334同样如此。

反例：订单origSz10、remaining10、canceled，但同身份同方向合法fills为6@100，当前返回确定Cancelled(Some qty6)，下游可以删意图。矛盾证据应携带已知成交返回Unknown，不能只因为预期量是零就跳过校验。该情况不能靠把所有非零小额成交吞掉来修。

最小修复：有summary就一律校验累计量与状态一致性，容差只处理量化误差。参数化测试canceled/open、零/非零预期、完整/不足/超额、极小合法量组合，不为分支单独放宽。

## D2 P1：unknownOid又使用独立宽松聚合

client.rs:1844–1910按cloid匹配后直接累加，未复用普通分支去重、累计量上界/finite校验、同cloid对应oid约束。

反例：unknownOid、两条同tid/oid/cloid的相同6@100成交，当前输出Unknown携带total_sz12而非6；engine Unknown恢复路径会将其作为真实累计事实写入元数据，锁保留不等于账务正确。

最小修复：所有状态共用一套严格成交身份验证、去重、聚合与完整性结果，Unknown仅表示订单终态未知，不表示成交可以宽松。匹配组identity矛盾、重复、超目标、无穷/溢出、错方向/无效字段均按共同契约处理；不能复制第三套聚合逻辑。

## D3 原C3剩余：HTTP分页不能静默丢同毫秒/截断

get_my_trades使用latest_time+1翻页，同毫秒还有未返回fill时会直接跳过；固定5页耗尽后仍Ok(all_fills)，无不完整状态。严格side解析对坏行直接continue，查询端也不知道证据被丢弃。新共享helper还用于xnlh-ops的fills检查，不应让它把截断子集描述成全窗口事实。

最小修复：分页边界带重叠并按稳定成交身份去重；同毫秒饱和、无进展、超过预算、跳过相关坏记录等必须显式不完整/Err，禁止将部分结果作为完整成功。允许有界预算，不要求无限请求。普通订单数量不全保持Unknown已是正确行为；Unknown已知成交摘要应标明证据范围，尤其不能把晚到子集的first_fill_time当完整开仓起点。

验收必须经真实HTTP读取层的本地mock响应：满页边界同毫秒、重复边界、5页仍满、分页429/失败、相关坏记录。最小修改现有helper及受影响消费者的完整性表达，不扩展运维功能；不要仅手工向parser传完整Vec来证明分页正确。

## 独立新增反例

在上述候选源码中临时引入scratch两项parser探针；按正确期望断言D1应Unknown、D2同tid仅计一次。探针全文如下，结果补记在本节。临时源与接线收工撤回，仅提交文档。

下一步沿用agy原分支集中修D1–D3；上述已通过部分保持，新增定向/真实接线测试通过再交codex复核。暂不全量门禁、不合main、不连接生产。

新增探针实测：0 passed / 2 failed / 25 filtered out，cargo退出101（外壳exit1）。取消矛盾返回Cancelled(Some qty6)；相同tid重复成交返回Unknown(Some qty12)，正确应仅计6。
```rust
use super::*;
fn probe_fill() -> HlFill {
    HlFill{symbol:Symbol::new("SNDK"),side:"buy".into(),px:100.0,sz:6.0,time_ms:1792320000000,fee:0.0,closed_pnl:0.0,dir:"Open Long".into(),oid:123,tid:5,cloid:Some("0x11111111111111111111111111111111".into())}
}
#[test]
fn codex_recheck4_cancel_contradiction_must_not_be_terminal() {
    let cloid="0x11111111111111111111111111111111";
    let raw=serde_json::json!({"status":"order","order":{"status":"canceled","order":{"coin":"xyz:SNDK","side":"B","origSz":"10","sz":"10","limitPx":"110","oid":123,"cloid":cloid,"reduceOnly":false}}});
    let exp=OrderQueryExpectation{direction:Some(1),target_qty:Some(10.0),since_ms:None};
    let actual=parse_order_status_and_fills(&raw,&[probe_fill()],&Symbol::new("SNDK"),cloid,Some(&exp)).unwrap();
    assert!(matches!(actual,OrderStatusQuery::Unknown{..}),"zero order cumulative quantity contradicted by fills but settled: {actual:?}");
}
#[test]
fn codex_recheck4_unknown_oid_fills_must_deduplicate() {
    let cloid="0x11111111111111111111111111111111";
    let exp=OrderQueryExpectation{direction:Some(1),target_qty:Some(10.0),since_ms:None};
    let actual=parse_order_status_and_fills(&serde_json::json!({"status":"unknownOid"}),&[probe_fill(),probe_fill()],&Symbol::new("SNDK"),cloid,Some(&exp)).unwrap();
    match actual {
        OrderStatusQuery::Unknown{fills:Some(summary),..}=>assert_eq!(summary.total_sz,6.0,"same tid counted twice: {summary:?}"),
        other=>panic!("known matched fill was discarded: {other:?}")
    }
}
```
