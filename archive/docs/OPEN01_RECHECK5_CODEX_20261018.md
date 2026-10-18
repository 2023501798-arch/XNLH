# OPEN01 3c12ff4：D1–D3已修，剩余有符号成交字段回归

codex主审及Rust专审；对象3c12ff4，基线4f03675。本轮未查询生产，未跑全量门禁。

## 本轮不再返工的已修点

- D1矛盾状态不再跳过expected_fill_sz=0的检查；D2普通状态和unknownOid共用严格聚合；原两项反例已成为正式通过用例。
- HTTP时间窗、同毫秒重叠、跨页去重、满页无进展/预算耗尽显式报错、429及坏条目测试已接真实本地HTTP入口。
- custom_info_url默认None，from_env无生产重定向配置；本轮未发现其改变生产默认端点。
- codex在独立worktree恢复候选Rust源码并实际重新编译，独立运行hl-client：32单测+3集成测试通过（单测4.79s）；引擎codex_定向结果见补记。不重复跑192项/全量门禁。

## E1：新共享解析器把合法亏损及负费用静默变零

位置client.rs:1015–1041。新parse_num统一要求finite且>=0，然后fee/closedPnl使用unwrap_or(0)。合法closedPnl=-12.5、fee=-0.01因此都返回0；该回归由D3严格解析引入，旧实现保留负值。

现役消费者xnlh-ops/main.rs:1154的run_fills复用get_my_trades，在打印与汇总漏记平仓盈亏时会使用这些值，亏损会被显示成零。该影响由源码核实，不声称已在生产发生。

最小修复范围只有共享HTTP fill字段解析及对应测试：

1. px/sz保留finite且>0；fee与closedPnl允许合法有限有符号值。
2. 不能将合法负数当解析失败吞掉；必填字段损坏、NaN/Inf要按原契约明确失败，避免新默认值伪造数据。
3. 使用同一个HTTP mock参数化验证负/零/正盈亏及负/零/正费用，并验证坏值，不修改开仓状态机、分页或风控参数。
4. 定向hl-client及现有codex_通过后交codex核对这一处差分；暂不跑全量门禁、不合main/部署。此次不要求重做已通过D1–D3或全链路审核。

## 独立HTTP反例

调用真实get_my_trades，mock返回一笔有效Close Long（closedPnl=-12.5、fee=-0.01），正确期望保留(-12.5,-0.01)。探针全文及结果如下；仅归档证据，临时测试接线与脚本收工撤回。

独立实测：`cargo test -p hl-client codex_signed_fill_values -- --nocapture`，0 passed / 1 failed / 32 filtered out，6.08秒，cargo退出101（外壳exit1）。断言实际 `(0.0,0.0)`，正确期望 `(-12.5,-0.01)`。没有访问真实交易所，使用本地HTTP mock及候选真实读取函数。

引擎codex_独立结果：9 passed，183 filtered out，0.09秒，命令退出0。
```rust
#[tokio::test]
async fn codex_signed_fill_values_must_survive_http_parsing() {
    let (url, handle)=run_mock_info_server(|_| (200,serde_json::json!([{
        "coin":"xyz:SNDK","side":"A","px":"100","sz":"1","time":1000,
        "fee":"-0.01","closedPnl":"-12.5","dir":"Close Long","oid":123,"tid":42
    }]))).await;
    let client=create_mock_client(&url).await;
    let fills=client.get_my_trades(Some(100)).await.unwrap();
    handle.abort();
    assert_eq!(fills.len(),1);
    assert_eq!((fills[0].closed_pnl,fills[0].fee),(-12.5,-0.01),"legal signed fill values were silently replaced");
}
```
