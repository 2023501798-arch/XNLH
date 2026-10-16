# STOP-01 修复预审（codex；2026-10-16）

- 候选：agy/T-FIX-20261016-SL-01，b0633723378bcaf67e857e4f897bab575b566b20。
- 主干：0d83c21be33a8591292a7a0a063571e31ac0c4a3。
- 结论：需要返工，尚未最终验收。仅本地离线验证；未连接生产、未合主干。
- 独立审阅协作：source_boundary_review 只读检查告警恢复和 dry-run；codex独立跑候选测试与反例。

## 已验证的修复

在独立codex worktree用cargo编译当前候选源码，复用agy target依赖缓存，不把旧二进制直接当候选验证。移除TG及HL私钥环境变量，使用私有SQLite和模拟Broker。

命令（quant-rs目录）：

```bash
env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID -u TG_BOT_TOKEN -u TG_CHAT_ID -u HL_AGENT_PRIVATE_KEY CARGO_TARGET_DIR=/mnt/d/XNLH-wt/agy-T-FIX-20261016-SL-01/quant-rs/target cargo test --offline --package xnlh-real --bin xnlh-real test_stop01
```

实际结果：5 passed / 0 failed / 0 ignored / 113 filtered，测试执行0.10s，退出0。覆盖多空查询失败破位、结构止损、未知时暂停补挂、重启未知和告警首次进入。未独立重跑fmt/clippy及全量门禁，agy报告的检查不冒称codex实测。

## R1：P1，未知状态未解除却误报恢复

位置：engine.rs:280–282、352–359、396、428；degrade.rs:209–229。

触发：订单查询Err使orders_query_unknown=true。接着持仓查询失败，main调用report_exit_risk_failure，仅observe ExitRiskFailed。距上次SL查询事件满60秒，notifier便把SlQueryDegraded恢复；整个过程没有一次订单查询成功。持仓降级返回空而跳过查询也存在相同静态路径。

独立动态探针复用候选模拟Broker和真实engine入口，先运行查询失败周期，再只把notifier.last_seen设为61秒前，调用生产错误分支同款report_exit_risk_failure。没有改系统时间、没有等待或成功查询。结果：

```text
[DegradeNotifier] alert (sl_query_degraded)
[DegradeNotifier] alert (exit_risk_failed)
[DegradeNotifier] recovered (sl_query_degraded)
CODEX unknown=true notifying=false
1 passed; 0 failed; 118 filtered out; finished in 0.08s
```

此探针是“错误行为刻画”，通过表示复现误恢复，不能作为修复后的正常断言合入。

最小要求：正常观测和提前错误上报都必须保留仍未解除的SL查询未知事件。只有可信查询/可信空仓等明确事实才能解除对应状态；跳过、失败不是恢复证据。复用原限频，补无成功查询不得恢复及可信恢复后的正向测试。

## R2：P2，新增dry-run提前返回改变模拟行为

位置：engine.rs:2041–2043；对照arm_exchange_sl:1843–1854。候选无条件dry_run return绕开原有模拟补挂路径；原路径写sl_px、sl_cloid=DRY_RUN，记录Would arm并更新模拟补挂状态。属于静态确认的模拟功能回归，不声称生产资金受此影响。

最小要求：撤回无关提前返回，保留dry-run原模拟武装/档位更新。未知状态守卫限制真实交易所操作，补dry-run缺键及价格档位更新回归。不得新增真实下单。

## R3：验收缺口，不另造生产缺陷

当前告警测试只证明首次观测及立即未恢复；传入engine的t0+10秒不控制notifier内Utc::now。未测试跨60秒可信恢复。重启测试只测未知与破位；缺非破位下恢复有效SL、恢复缺SL并正常补挂的分支。缺本次未知状态下部分成交/reduce-only拒单不误清持仓的组合验证。应复用既有Broker和测试，补关键结果断言，无需新平台或重构。

返工后先跑定向及相邻保护单回归，交codex复核；通过后再跑最终13/13。STOP02/STOP03保持独立，禁止扩入本单；突破信号/参数/风控阈值不变。核心路径合入须用户批准，部署另行授权。

## 动态反例可复现源码

在b063372的独立临时worktree根目录，先把以下脚本保存到scratch执行，再运行上述cargo命令，过滤器改为test_codex_stop01_unknown_false_recovery并加-- --nocapture。脚本仅追加测试辅助代码；本次取证完成已恢复两份Rust文件并清理scratch，不提交反例断言。

```python
from pathlib import Path

root = Path('quant-rs/bins/xnlh-real/src')
degrade = root / 'degrade.rs'
s = degrade.read_text()
s += '''
#[cfg(test)]
impl DegradeNotifier {
    pub fn codex_age_query_event(&mut self) {
        self.state_mut(DegradeKind::SlQueryDegraded).last_seen =
            Some(Utc::now() - Duration::seconds(61));
    }
}
'''
degrade.write_text(s)
tests = root / 'position_protection_tests.rs'
s = tests.read_text()
start = s.index('async fn test_stop01_degrade_alarm_observed_and_recovers()')
body = s[start:]
cut = body.index('    // 恢复正常查询')
body = body[:cut]
body = body.replace('test_stop01_degrade_alarm_observed_and_recovers', 'test_codex_stop01_unknown_false_recovery')
body += '''
    assert!(engine.orders_query_unknown);
    engine.degrade.codex_age_query_event();
    // No successful query follows: main uses this exact path on risk-cycle error.
    engine.report_exit_risk_failure();
    println!("CODEX unknown={} notifying={}", engine.orders_query_unknown,
        engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded));
    assert!(engine.orders_query_unknown);
    assert!(!engine.degrade.is_notifying(crate::degrade::DegradeKind::SlQueryDegraded),
        "characterization: current candidate falsely recovers without a successful query");
    drop(engine);
    let _ = std::fs::remove_file(path);
}
'''
tests.write_text(s + '\n#[tokio::test]\n' + body)
```
