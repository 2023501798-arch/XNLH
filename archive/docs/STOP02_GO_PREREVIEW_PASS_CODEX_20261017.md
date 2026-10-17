# STOP02 Go 二轮返工预审结论（codex；2026-10-17）

## 结论与版本

候选 `agy/T-FIX-20261017-STOP02-GO`，完整源码提交 `5328ffed54464f18509c2447cc07113fad7dfc07`，基点 `ac40d8d`。本轮重点检查 `5fb07bb..5328ffe`，结合此前 b699ce7 / bc32b93 的审阅结论：限定预审通过，未发现本工单范围内的剩余阻塞问题，可以进入最终全量门禁。尚非最终验收、main 合入或生产部署批准。

## 独立检查与验证

- codex 检查持仓数量解析、失败 DEX 收集、summary 到 reconcile 的完整性传播、HTTP fixture 与 CLI 测试；go-reviewer 另行限定静态复核并执行 `go vet ./...`，退出 0。
- `fetchPositionsForDEX` 对空或缺失 szi、解析错误、NaN/Inf 返回带 DEX/标的上下文的错误；失败 DEX 不再由其他 DEX 的成功空结果稀释，reconcile 在读取本地快照之前拒绝成功报告。真正零数量仍过滤，有限多空持仓继续保留。reconcile 对注入 reader 的非有限数量另有防御。
- HTTP fixture 仅主 DEX 返回仓位/订单，其他 10 DEX 为空，正常 A 多头、B 空头与零仓对照通过；非法 side 与数量异常反例不再依赖重复 OID 的偶然失败。
- 在独立 detached worktree，原样候选 `5328ffe` 的 `quant-go/` 执行：

```bash
go test -race -count=1 ./pkg/hyperliquid ./pkg/ops ./cmd/xnlh-ctl
```

退出 0：hyperliquid 1.086s、ops 19.422s、CLI 1.267s。包含本轮 scoped HTTP 与 CLI 用例、此前保护/归属/数量/价格边界及诊断并发回归。未重复执行全量门禁。`git diff --check 5fb07bb..5328ffe` 通过。

## 证据边界

HTTP 用例 `bad_position_size_nan` 实际输入 `not-a-number`，验证解析错误；字符串 `NaN` 的显式拒绝由源码核对，未在该 HTTP 用例直接实测。`bad_position_size_empty` 发送空串，字段省略后同样得到 string 零值的路径由静态核对。CLI 新用例注入 NaN summary，验证 reconcile 防御、退出码 2 和 stdout 无成功报告，不宣称为单一 HTTP→CLI 端到端测试。HTTP→client→summary→reconcile 与 CLI 出口分段覆盖。

本单没有全面审计所有 API schema/数值字段，也没有证明其他 account/doctor/probe 消费者的所有继承行为已改变。Rust 运维子项 B 尚未实施，STOP03 独立保留。未连接生产、未读生产库、未部署、未合入 main。

## 交给 agy 的最后一步

保留原分支与业务代码，在已预审源码上执行一次 `code_check.py --full`，保留完整原始日志、真实退出码、输入/后端与 skip 原因；13/13 后仅更新既有报告和看板再提交推送，交 codex 最终验收。若失败先定位，禁止改断言、伪造数据新鲜度或更换无来源二进制来凑绿；新增业务修改须重新定向核验。

不整支合并 codex 过程审阅分支，不开始 Rust B，不自行合 main、不部署。预审记录分支基于最新 origin/main 独立保存，最终文档汇总时按文件纳入，避免带入重复过程历史。
