# 止损保护补证独立验收与STOP-01修复边界

- codex；2026-10-16；主干0d83c21be33a8591292a7a0a063571e31ac0c4a3。
- 对象agy@e15958d3ddeca507aeaf75b22e8276cb51f2bff5。两业务文件engine.rs、reconcile.go相对主干无修改；仅新增Rust/Go反例测试及两份文档。
- 结论：**补证通过，缺陷未修复**。STOP-01真实入口多空缓存抑制、恢复接管及重启软兜底已复现；STOP-02 Go真实只读入口有仓缺保护却匹配已复现。Rust运维STOP-02仍为静态证据。原诊断F已撤回；STOP-03低优先级保留。

## 独立执行收据

- 独立worktree基于主干，取候选两测试文件精确副本。通过Cargo重新判断源码依赖并构建测试，复用agy target仅为编译缓存，不直接运行来历未绑定的旧二进制；没有修改业务。
- Rust原候选：2 passed、113 filtered out、0 ignored、退出码0，0.08s测试执行时间（不含编译）；Go：-count=1精确筛选1项通过，退出码0、约0.04s。
- 针对候选测试多处let _=吞掉入口Result的问题，codex只在独立副本将各阶段调用改成expect；另将多转空的合成场景推进1秒，避免同symbol/同秒两次模拟闭仓造成trade_id唯一约束警告。强化版再执行2项，0.08s、退出码0。它证实反例不是因入口提前返回错误而假通过；补丁归档如下，临时测试文件最终恢复，不向本候选提交测试代码。
- 首次两个日志重定向前因scratch目录不存在而未执行测试，建目录后正常执行；这不是测试失败。正式执行命令与全部输出另附。
- Telegram/HL敏感环境键在执行时unset；Broker/账户reader全为本地桩，只使用测试私有SQLite，没有生产、外部RPC、真实订单或告警发送。

## 为什么不能直接合这些测试或称修复完成

现有新增测试刻画的是坏行为：Rust断言旧alive仍为true且破位后订单数0；Go断言IsMatched=true。通过是缺陷证据，不能把它们原样作为“正确行为回归”合main。修复时应将这些期待翻转为正确语义，并保留旧行为反例在报告中。无需为补证分支跑全量门禁或把报告先合main。

## 下一单只修STOP-01（STOP-02/03单列）

建议分支agy/T-FIX-20261016-SL-01，基于最新origin/main，不整支cherry-pick e15958d。按需取Rust测试并修正语义，Go的缺陷刻画测试留待STOP-02独立修复；不把对账或撤单队列工程混进当前单。

### 最小行为契约

1. 订单查询成功且匹配有效保护才可作为当前确认，查询Err转未知，不能继续用旧“正常”无限压制结构/固定止损；成功确认缺失与查询未知严格分开。三态可用最小状态实现，不要求全平台重构或堆无消费者时间字段。
2. Unknown时价格越过既有止损条件，本地reduce-only兜底可按原出场链执行；不改结构/固定止损百分比、信号、BE/Trailing/TP/Timeout/EOD规则或参数。
3. Unknown时不因旧repair标记、重启旧影子键或价格档位漂移盲目补挂/换防。原报告“禁止未知补挂”与“漂移可补挂”存在冲突，本单选明确信任边界：先恢复可信查询事实再处理已有仓位保护修复。正常新开仓的首次武装链不借机重写。
4. 恢复查到有效保护时避免重复平仓/补挂；恢复确认无单时按现有补挂节流与先挂后撤处理，已确认平掉的仓位不能补挂孤儿单。不能仅清空集合而让ensure_exchange_sls同轮继续盲挂。
5. reduce-only限制反向扩仓，不提供exactly-once平仓保证；未知回执/部分成交/reduce-only拒单继续走既有可信仓位核对，不能据拒单就当空仓/清本地状态。确定性ID不自动解决跨时刻重复请求。
6. 查询未知需可观测，优先复用既有降级告警及限频/恢复机制；不要新增无依据的“连续2次/3轮”阈值。未知恢复与“重新确认有有效保护”分开，不能查询一成功就宣称保护正常。

### 验收用例

- 原反例多/空：先有效→查询Err→破位，实际IOC退出字段和数量正确，旧确认不抑制；入口Result逐阶段expect。
- 至少一项结构SL比固定3%更紧的场景，避免只验证固定止损。
- 查询Unknown且未破位：不平仓、不盲挂，覆盖旧repair=true及峰值漂移两种组合。
- 重启Unknown、恢复有效、恢复缺失，各核对订单数量/种类与状态，验证正常有效单不重复下单、已平仓不补孤儿单。
- 未知期间本地退出遇部分成交、reduce-only拒单且持仓仍在，不误清或虚报空仓；沿用相关既有保护测试，不做无关订单状态机重构。
- 告警用fake发送端核对未知/恢复语义和限频，不实际发Telegram。

### 停止点与审批

旧反例→最小修复→定向测试/格式→提交草稿交codex预审后停止，暂不跑最终全量。engine.rs属于核心执行路径，合入前须按AGENTS单独报备并得到用户明确批准；最终含代码候选仍须全量13/13。生产部署完全另行授权。本补证审阅没有实施修复或部署。

## 独立运行命令

在本审阅独立worktree的quant-rs执行，target只复用缓存；下列两测试源来自e15958d，强化版差分见后文：

```bash
env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID -u TG_BOT_TOKEN -u TG_CHAT_ID -u HL_AGENT_PRIVATE_KEY CARGO_TARGET_DIR=/mnt/d/XNLH-wt/agy-T-AUD-20261016-stop-protection/quant-rs/target cargo test --offline --package xnlh-real --bin xnlh-real test_stop01
```

在quant-go：

```bash
env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID -u TG_BOT_TOKEN -u TG_CHAT_ID -u HL_AGENT_PRIVATE_KEY go test -v -count=1 -run '^TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition$' ./pkg/ops
```

## 强化副本差分

为保留原始diff的单空格上下文行，以下以Base64原样归档；解码后为相对e15958d的Rust测试补丁。

```base64
ZGlmZiAtLWdpdCBhL3F1YW50LXJzL2JpbnMveG5saC1yZWFsL3NyYy9wb3NpdGlvbl9wcm90ZWN0aW9uX3Rlc3RzLnJzIGIvcXVhbnQtcnMvYmlucy94bmxoLXJlYWwvc3JjL3Bvc2l0aW9uX3Byb3RlY3Rpb25fdGVzdHMucnMKaW5kZXggYjdkY2VmOC4uMjg5YTE4NSAxMDA2NDQKLS0tIGEvcXVhbnQtcnMvYmlucy94bmxoLXJlYWwvc3JjL3Bvc2l0aW9uX3Byb3RlY3Rpb25fdGVzdHMucnMKKysrIGIvcXVhbnQtcnMvYmlucy94bmxoLXJlYWwvc3JjL3Bvc2l0aW9uX3Byb3RlY3Rpb25fdGVzdHMucnMKQEAgLTEwNTMsNyArMTA1Myw3IEBAIGFzeW5jIGZuIHRlc3Rfc3RvcDAxX2V2YWx1YXRlX2V4aXRzX2FuZF9yaXNrX3N0YWxlX3NsX2NhY2hlX3N1cHByZXNzaW9uX2FuZF9yZWNvCiAgICAgLy8g6Zi25q61IDEgKOWkmuWktOato+W4uOWcqOS9jeehruiupCk6IG1pZD0xMDAuMCwg6ZO+5LiK6L+U5Zue5ZCI5rOV5L+d5oqk5Y2VCiAgICAgLy8gLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLQogICAgIG1pZHNfbW9jay5sb2NrKCkudW53cmFwKCkuaW5zZXJ0KHN5bS50b19zdHJpbmcoKSwgUHJpY2U6Om5ldygxMDAuMCkudW53cmFwKCkpOwotICAgIGxldCBfID0gZW5naW5lLmV2YWx1YXRlX2V4aXRzX2FuZF9yaXNrKHQwLCBmYWxzZSkuYXdhaXQ7CisgICAgZW5naW5lLmV2YWx1YXRlX2V4aXRzX2FuZF9yaXNrKHQwLCBmYWxzZSkuYXdhaXQuZXhwZWN0KCJTVE9QLTAxIHN0YWdlIG11c3QgcmVhY2ggY29tcGxldGlvbiIpOwogICAgIGFzc2VydCEoCiAgICAgICAgIGVuZ2luZS5saXZlX2V4Y2hhbmdlX3Nscy5jb250YWlucyhzeW0pLAogICAgICAgICAi5q2j5bi45p+l6K+i5oiQ5Yqf5pe277yMbGl2ZV9leGNoYW5nZV9zbHMg5b+F6aG75q2j56Gu56Gu6K6k5Zyo5L2NIgpAQCAtMTA3MSw3ICsxMDcxLDcgQEAgYXN5bmMgZm4gdGVzdF9zdG9wMDFfZXZhbHVhdGVfZXhpdHNfYW5kX3Jpc2tfc3RhbGVfc2xfY2FjaGVfc3VwcHJlc3Npb25fYW5kX3JlY28KICAgICAqb3Blbl9vcmRlcnNfbW9jay5sb2NrKCkudW53cmFwKCkgPSBFcnIoYW55aG93Ojphbnlob3chKCI0MjkgVG9vIE1hbnkgUmVxdWVzdHM6IHJhdGUgbGltaXQgZXhjZWVkZWQiKSk7CiAgICAgcGxhY2VkX2ludGVudHMubG9jaygpLnVud3JhcCgpLmNsZWFyKCk7CiAKLSAgICBsZXQgXyA9IGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0OworICAgIGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0LmV4cGVjdCgiU1RPUC0wMSBzdGFnZSBtdXN0IHJlYWNoIGNvbXBsZXRpb24iKTsKIAogICAgIC8vIOS6i+WunuiusOW9lSAxOiDml6cgYWxpdmUg57yT5a2Y6KKr5rC45LmF5L+d5oyB77yM5pyq6KKr572u5Li65pyq55+l5oiW5aSx5pWICiAgICAgYXNzZXJ0ISgKQEAgLTEwOTksNyArMTA5OSw3IEBAIGFzeW5jIGZuIHRlc3Rfc3RvcDAxX2V2YWx1YXRlX2V4aXRzX2FuZF9yaXNrX3N0YWxlX3NsX2NhY2hlX3N1cHByZXNzaW9uX2FuZF9yZWNvCiAgICAgKm9wZW5fb3JkZXJzX21vY2subG9jaygpLnVud3JhcCgpID0gT2sodmVjIVt2YWxpZF9zbF9vcmRlci5jbG9uZSgpXSk7CiAgICAgcGxhY2VkX2ludGVudHMubG9jaygpLnVud3JhcCgpLmNsZWFyKCk7CiAKLSAgICBsZXQgXyA9IGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0OworICAgIGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0LmV4cGVjdCgiU1RPUC0wMSBzdGFnZSBtdXN0IHJlYWNoIGNvbXBsZXRpb24iKTsKICAgICBhc3NlcnQhKGVuZ2luZS5saXZlX2V4Y2hhbmdlX3Nscy5jb250YWlucyhzeW0pKTsKICAgICBsZXQgZHVwbGljYXRlX2V4aXRzOiBWZWM8T3JkZXJJbnRlbnQ+ID0gcGxhY2VkX2ludGVudHMKICAgICAgICAgLmxvY2soKQpAQCAtMTEyMCw3ICsxMTIwLDcgQEAgYXN5bmMgZm4gdGVzdF9zdG9wMDFfZXZhbHVhdGVfZXhpdHNfYW5kX3Jpc2tfc3RhbGVfc2xfY2FjaGVfc3VwcHJlc3Npb25fYW5kX3JlY28KICAgICAqb3Blbl9vcmRlcnNfbW9jay5sb2NrKCkudW53cmFwKCkgPSBPayhWZWM6Om5ldygpKTsKICAgICBwbGFjZWRfaW50ZW50cy5sb2NrKCkudW53cmFwKCkuY2xlYXIoKTsKIAotICAgIGxldCBfID0gZW5naW5lLmV2YWx1YXRlX2V4aXRzX2FuZF9yaXNrKHQwLCBmYWxzZSkuYXdhaXQ7CisgICAgZW5naW5lLmV2YWx1YXRlX2V4aXRzX2FuZF9yaXNrKHQwLCBmYWxzZSkuYXdhaXQuZXhwZWN0KCJTVE9QLTAxIHN0YWdlIG11c3QgcmVhY2ggY29tcGxldGlvbiIpOwogCiAgICAgLy8g5LqL5a6e6K6w5b2VIDM6IOafpeivouaBouWkjeS4uuepuuWQju+8jOaXp+e8k+WtmOiiq+enu+mZpO+8jOacrOWcsOi9r+atouaNn+ino+mZpOaKkeWItu+8jOeri+WIu+WPkeWHuuW5s+S7k+WNle+8gQogICAgIGFzc2VydCEoCkBAIC0xMTcxLDE0ICsxMTcxLDE0IEBAIGFzeW5jIGZuIHRlc3Rfc3RvcDAxX2V2YWx1YXRlX2V4aXRzX2FuZF9yaXNrX3N0YWxlX3NsX2NhY2hlX3N1cHByZXNzaW9uX2FuZF9yZWNvCiAgICAgbWlkc19tb2NrLmxvY2soKS51bndyYXAoKS5pbnNlcnQoc3ltLnRvX3N0cmluZygpLCBQcmljZTo6bmV3KDEwMC4wKS51bndyYXAoKSk7CiAgICAgKm9wZW5fb3JkZXJzX21vY2subG9jaygpLnVud3JhcCgpID0gT2sodmVjIVtzaG9ydF9zbF9vcmRlci5jbG9uZSgpXSk7CiAgICAgcGxhY2VkX2ludGVudHMubG9jaygpLnVud3JhcCgpLmNsZWFyKCk7Ci0gICAgbGV0IF8gPSBlbmdpbmUuZXZhbHVhdGVfZXhpdHNfYW5kX3Jpc2sodDAsIGZhbHNlKS5hd2FpdDsKKyAgICBlbmdpbmUuZXZhbHVhdGVfZXhpdHNfYW5kX3Jpc2sodDAgKyBjaHJvbm86OkR1cmF0aW9uOjpzZWNvbmRzKDEpLCBmYWxzZSkuYXdhaXQuZXhwZWN0KCJTVE9QLTAxIHN0YWdlIG11c3QgcmVhY2ggY29tcGxldGlvbiIpOwogICAgIGFzc2VydCEoZW5naW5lLmxpdmVfZXhjaGFuZ2Vfc2xzLmNvbnRhaW5zKHN5bSkpOwogCiAgICAgLy8g56m65aS06YGH5Yiw5p+l6K+iIEVyciArIOS7t+agvOa2qOegtOatouaNn+e6vyAxMDQuMCA+IDEwMy4wCiAgICAgbWlkc19tb2NrLmxvY2soKS51bndyYXAoKS5pbnNlcnQoc3ltLnRvX3N0cmluZygpLCBQcmljZTo6bmV3KDEwNC4wKS51bndyYXAoKSk7CiAgICAgKm9wZW5fb3JkZXJzX21vY2subG9jaygpLnVud3JhcCgpID0gRXJyKGFueWhvdzo6YW55aG93ISgiNDI5IFJhdGUgbGltaXRlZCIpKTsKICAgICBwbGFjZWRfaW50ZW50cy5sb2NrKCkudW53cmFwKCkuY2xlYXIoKTsKLSAgICBsZXQgXyA9IGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0OworICAgIGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCArIGNocm9ubzo6RHVyYXRpb246OnNlY29uZHMoMSksIGZhbHNlKS5hd2FpdC5leHBlY3QoIlNUT1AtMDEgc3RhZ2UgbXVzdCByZWFjaCBjb21wbGV0aW9uIik7CiAKICAgICAvLyDkuovlrp7orrDlvZUgNDog56m65aS05ZCM5qC36KKr5pen5a2Y5rS757yT5a2Y5Y6L5Yi277yM5pyq5Y+R5Ye6IENsb3NlU2hvcnQg5bmz5LuT5Y2VCiAgICAgYXNzZXJ0IShlbmdpbmUubGl2ZV9leGNoYW5nZV9zbHMuY29udGFpbnMoc3ltKSk7CkBAIC0xMTk4LDcgKzExOTgsNyBAQCBhc3luYyBmbiB0ZXN0X3N0b3AwMV9ldmFsdWF0ZV9leGl0c19hbmRfcmlza19zdGFsZV9zbF9jYWNoZV9zdXBwcmVzc2lvbl9hbmRfcmVjbwogICAgIC8vIOepuuWktOaBouWkjeafpeivouS4lOehruiupOaXoOWNlSAtPiDmjqXnrqHlj5Hlh7ogQ2xvc2VTaG9ydCDljZUKICAgICAqb3Blbl9vcmRlcnNfbW9jay5sb2NrKCkudW53cmFwKCkgPSBPayhWZWM6Om5ldygpKTsKICAgICBwbGFjZWRfaW50ZW50cy5sb2NrKCkudW53cmFwKCkuY2xlYXIoKTsKLSAgICBsZXQgXyA9IGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0OworICAgIGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCArIGNocm9ubzo6RHVyYXRpb246OnNlY29uZHMoMSksIGZhbHNlKS5hd2FpdC5leHBlY3QoIlNUT1AtMDEgc3RhZ2UgbXVzdCByZWFjaCBjb21wbGV0aW9uIik7CiAgICAgYXNzZXJ0ISghZW5naW5lLmxpdmVfZXhjaGFuZ2Vfc2xzLmNvbnRhaW5zKHN5bSkpOwogICAgIGxldCBzaG9ydF9yZWNvdmVyeV9leGl0czogVmVjPE9yZGVySW50ZW50PiA9IHBsYWNlZF9pbnRlbnRzCiAgICAgICAgIC5sb2NrKCkKQEAgLTEyNjcsNyArMTI2Nyw3IEBAIGFzeW5jIGZuIHRlc3Rfc3RvcDAxX3Jlc3RhcnRfcXVlcnlfZmFpbHVyZV9hbmRfcmVjb3ZlcnlfbWF0cml4KCkgewogICAgIC8vIOWcuuaZryBBOiDku7fmoLzlpITkuo7mraPluLjljLrpl7QgKG1pZD0xMDAuMCnvvIzpppbova7mn6Xor6LlpLHotKUKICAgICAvLyAtLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tCiAgICAgbWlkc19tb2NrLmxvY2soKS51bndyYXAoKS5pbnNlcnQoc3ltLnRvX3N0cmluZygpLCBQcmljZTo6bmV3KDEwMC4wKS51bndyYXAoKSk7Ci0gICAgbGV0IF8gPSBlbmdpbmUuZXZhbHVhdGVfZXhpdHNfYW5kX3Jpc2sodDAsIGZhbHNlKS5hd2FpdDsKKyAgICBlbmdpbmUuZXZhbHVhdGVfZXhpdHNfYW5kX3Jpc2sodDAsIGZhbHNlKS5hd2FpdC5leHBlY3QoIlNUT1AtMDEgc3RhZ2UgbXVzdCByZWFjaCBjb21wbGV0aW9uIik7CiAKICAgICAvLyDpqozor4HnirbmgIE6CiAgICAgLy8gMS4gbGl2ZV9leGNoYW5nZV9zbHMg5Yid5aeL5Li656m677yM5p+l6K+i5aSx6LSl5ZCO5LuN5Li656m6CkBAIC0xMjkzLDcgKzEyOTMsNyBAQCBhc3luYyBmbiB0ZXN0X3N0b3AwMV9yZXN0YXJ0X3F1ZXJ5X2ZhaWx1cmVfYW5kX3JlY292ZXJ5X21hdHJpeCgpIHsKICAgICAvLyAtLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tCiAgICAgbWlkc19tb2NrLmxvY2soKS51bndyYXAoKS5pbnNlcnQoc3ltLnRvX3N0cmluZygpLCBQcmljZTo6bmV3KDk2LjApLnVud3JhcCgpKTsKICAgICBwbGFjZWRfaW50ZW50cy5sb2NrKCkudW53cmFwKCkuY2xlYXIoKTsKLSAgICBsZXQgXyA9IGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0OworICAgIGVuZ2luZS5ldmFsdWF0ZV9leGl0c19hbmRfcmlzayh0MCwgZmFsc2UpLmF3YWl0LmV4cGVjdCgiU1RPUC0wMSBzdGFnZSBtdXN0IHJlYWNoIGNvbXBsZXRpb24iKTsKIAogICAgIC8vIOmqjOivgeS6i+Wunjog6YeN5ZCv5ZCOIGxpdmVfZXhjaGFuZ2Vfc2xzIOS4uuepuu+8jOWboOatpCBoYXNfZXhjaGFuZ2Vfc2wgPSBmYWxzZe+8gQogICAgIC8vIOi9r+atouaNn+S4jeS8muWPl+WIsOaXpyBhbGl2ZSDnvJPlrZjnmoTomZrlgYfmipHliLbvvIzmiJDlip/lj5Hlh7rluILku7flubPku5PljZXmjqXnrqHvvIEK
```

## 原始输出 rust-stop01.log

SHA256 `6d03306fe16d0f2ab780492a7cddf487b0f403be3517533714e6c8912bd64b23`；对应工具进程exit_code=0。

```text
   Compiling quant-core v1.0.0 (/mnt/d/XNLH-wt/codex-T-AUD-stop-evidence/quant-rs/crates/quant-core)
   Compiling sltp-engine v1.0.0 (/mnt/d/XNLH-wt/codex-T-AUD-stop-evidence/quant-rs/crates/sltp-engine)
   Compiling hl-client v1.0.0 (/mnt/d/XNLH-wt/codex-T-AUD-stop-evidence/quant-rs/crates/hl-client)
   Compiling signal-builder v1.0.0 (/mnt/d/XNLH-wt/codex-T-AUD-stop-evidence/quant-rs/crates/signal-builder)
   Compiling xnlh-real v1.0.0 (/mnt/d/XNLH-wt/codex-T-AUD-stop-evidence/quant-rs/bins/xnlh-real)
    Finished `test` profile [unoptimized + debuginfo] target(s) in 38.62s
     Running unittests src/main.rs (/mnt/d/XNLH-wt/agy-T-AUD-20261016-stop-protection/quant-rs/target/debug/deps/xnlh_real-10f33460b2c1fecd)

running 2 tests
2026-10-16 12:00:09 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-16 12:00:09 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-16 12:00:09 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-16 12:00:09 [Engine] 方向范围: 双向 (多 + 空)
2026-10-16 12:00:09 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-16 12:00:09 [Engine] 方向范围: 双向 (多 + 空)
2026-10-16 12:00:09 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SPCX", "SNDK"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-16 12:00:09 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): 2026-10-16 12:00:09 [Engine] Initial account equity: $1000.00
{"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-16 12:00:09 [Engine] Initial account equity: $1000.00
2026-10-16 12:00:09 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 503 Service Unavailable. Maintaining current alive cache.
2026-10-16 12:00:09 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 429 Too Many Requests: rate limit exceeded. Maintaining current alive cache.
2026-10-16 12:00:09 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 503 Service Unavailable. Maintaining current alive cache.
2026-10-16 12:00:09 [SL-Guard] WARN: Owned SL missing or incompatible for 2026-10-16 12:00:09 [Exit] Triggered exit on XYZ-ARM: StopLoss at $96.0000 (Reason: structural stop (engine-side; no exchange SL))
XYZ-ARM. Local soft stop remains active; replacement preserves the old cloid until new protection is accepted.
2026-10-16 12:00:09 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(186160370697202044516025508693286593840), outcome: Filled { oid: 8888, avg_px: "95.03999999999999", total_sz: "1" } }
2026-10-16 12:00:09 [Exit] Triggered exit on XYZ-ARM: StopLoss at $96.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-16 12:00:09 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(186160370697202044516025508693286593840), outcome: Filled { oid: 8888, avg_px: "95.03999999999999", total_sz: "1" } }
2026-10-16 12:00:09 [SL-Guard] Cancelled exchange SL for XYZ-ARM
2026-10-16 12:00:09 [SL-Guard] Cancelled exchange SL for XYZ-ARM
2026-10-16 12:00:09 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 429 Rate limited. Maintaining current alive cache.
2026-10-16 12:00:09 [SL-Guard] WARN: Owned SL missing or incompatible for XYZ-ARM. Local soft stop remains active; replacement preserves the old cloid until new protection is accepted.
2026-10-16 12:00:09 [Exit] Triggered exit on XYZ-ARM: StopLoss at $104.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-16 12:00:09 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(186160370697202044516025508693286593840), outcome: Filled { oid: 8888, avg_px: "105.04", total_sz: "1" } }
2026-10-16 12:00:09 [Exit] [E01 Warning] Failed to insert trade record for XYZ-ARM: UNIQUE constraint failed: trades.trade_id
test engine::tests::test_stop01_restart_query_failure_and_recovery_matrix ... ok
2026-10-16 12:00:09 [SL-Guard] Cancelled exchange SL for XYZ-ARM
test engine::tests::test_stop01_evaluate_exits_and_risk_stale_sl_cache_suppression_and_recovery ... ok

test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 113 filtered out; finished in 0.08s
```

## 原始输出 rust-stop01-stronger.log

SHA256 `3d443f9380e3d56636dad721eb2e5f7b1334cdf580837ce1e728fdf60252b7a1`；对应工具进程exit_code=0。

```text
   Compiling xnlh-real v1.0.0 (/mnt/d/XNLH-wt/codex-T-AUD-stop-evidence/quant-rs/bins/xnlh-real)
    Finished `test` profile [unoptimized + debuginfo] target(s) in 28.34s
     Running unittests src/main.rs (/mnt/d/XNLH-wt/agy-T-AUD-20261016-stop-protection/quant-rs/target/debug/deps/xnlh_real-10f33460b2c1fecd)

running 2 tests
2026-10-16 12:01:37 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-16 12:01:37 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-16 12:01:37 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-16 12:01:37 [Engine] 方向范围: 双向 (多 + 空)
2026-10-16 12:01:37 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-16 12:01:37 [Engine] T-FIX-25: asset meta missing for 2026-10-16 12:01:37 [Engine] 方向范围: 双向 (多 + 空)
2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-16 12:01:37 [Engine] T-FIX-25: asset meta missing for 2026-10-16 12:01:37 [Engine] Initial account equity: $1000.00
2 pool symbol(s): {"SPCX", "SNDK"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-16 12:01:37 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 2026-10-16 12:01:37 [Engine] Initial account equity: $1000.00
503 Service Unavailable. Maintaining current alive cache.
2026-10-16 12:01:37 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 429 Too Many Requests: rate limit exceeded. Maintaining current alive cache.
2026-10-16 12:01:37 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 503 Service Unavailable. Maintaining current alive cache.
2026-10-16 12:01:37 [SL-Guard] WARN: Owned SL missing or incompatible for 2026-10-16 12:01:37 [Exit] Triggered exit on XYZ-ARM: StopLoss at $96.0000 (Reason: structural stop (engine-side; no exchange SL))
XYZ-ARM. Local soft stop remains active; replacement preserves the old cloid until new protection is accepted.
2026-10-16 12:01:37 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(186160370697202044516025508693286593840), outcome: Filled { oid: 8888, avg_px: "95.03999999999999", total_sz: "1" } }
2026-10-16 12:01:37 [Exit] Triggered exit on XYZ-ARM: StopLoss at $96.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-16 12:01:37 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(186160370697202044516025508693286593840), outcome: Filled { oid: 8888, avg_px: "95.03999999999999", total_sz: "1" } }
2026-10-16 12:01:37 [SL-Guard] Cancelled exchange SL for XYZ-ARM
2026-10-16 12:01:37 [SL-Guard] Cancelled exchange SL for XYZ-ARM
2026-10-16 12:01:37 [SL-Guard] Warning: Failed to query open orders for SL alive verification: 429 Rate limited. Maintaining current alive cache.
2026-10-16 12:01:37 [SL-Guard] WARN: Owned SL missing or incompatible for XYZ-ARM. Local soft stop remains active; replacement preserves the old cloid until new protection is accepted.
2026-10-16 12:01:37 [Exit] Triggered exit on XYZ-ARM: StopLoss at $104.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-16 12:01:37 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(293268190208880882943704511562222924971), outcome: Filled { oid: 8888, avg_px: "105.04", total_sz: "1" } }
2026-10-16 12:01:37 [SL-Guard] Cancelled exchange SL for XYZ-ARM
test engine::tests::test_stop01_restart_query_failure_and_recovery_matrix ... ok
test engine::tests::test_stop01_evaluate_exits_and_risk_stale_sl_cache_suppression_and_recovery ... ok

test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 113 filtered out; finished in 0.08s
```

## 原始输出 go-stop02.log

SHA256 `c3d89ec3ba1c82d8caa01a17559d3fbc2e93399f8e60b7d92f10e21831ff88a4`；对应工具进程exit_code=0。

```text
=== RUN   TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition
    reconcile_test.go:146: [STOP-02 实测记录] 有仓缺止损但 IsMatched=true, Items 总数=2, JSON 报告:
        {
          "timestamp": "2026-10-16T11:59:33Z",
          "duration_ms": 0,
          "is_matched": true,
          "items": [
            {
              "category": "EQUITY",
              "symbol": "USDC",
              "status": "MATCH",
              "remote_val": "$789.64",
              "local_val": "$789.64",
              "delta": "+0.00",
              "likely_cause": "链上与本地账本记录高度吻合"
            },
            {
              "category": "POSITION",
              "symbol": "NBIS",
              "status": "MATCH",
              "remote_val": "size=1.2700 (entry=247.7000)",
              "local_val": "size=1.2700 (entry=247.7000)",
              "delta": "0.0",
              "likely_cause": "持仓量与入场价完全同源"
            }
          ]
        }
--- PASS: TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition (0.04s)
PASS
ok  	xnlh/ops/pkg/ops	0.044s
```
