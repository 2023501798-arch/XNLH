# Rust 持仓输入修复返工复核（codex；2026-10-17）

候选agy/T-FIX-20261017-RS-POSITION-INPUT@2227f146f91806a8b4fc4dfb9f6e4064118303a1，基点7d5c76f。限定代码预审通过，R1/R2未见剩余阻塞，待最终全量门禁与用户核心路径合入确认。不代表已合入或部署。

## 真实接线与独立验证

- parse_clearinghouse_positions由真实get_positions调用，非法/非有限szi不下发，混合响应保留可信部分但整体降级；辅助浮点、策略/阈值未扩改。
- DexScanBatchOutcome由生产与测试共用：record_parsed将可信成功DEX加入解除队列，commit解除真实pending；失败/坏记录保留未决，其他成功不能稀释。
- 429短路调用record_short_circuit_skipped(dex_list.iter().skip(i+1).copied())，将原本未在active/pending的剩余命名DEX登记重查；只在其自身可信成功后解除。
- 生命周期测试通过真实record→commit，不再自己修改临时Vec替代生产接线。rust-reviewer独立静态复核同意限定通过。

codex独立detached worktree原样2227f14，quant-rs顺序执行以下链，退出0：

```bash
cargo test -p hl-client
cargo clippy -p hl-client --all-targets -- -D warnings
cargo fmt --check
```

16单元+3集成通过，0失败/忽略；clippy无警告，fmt无差分。未重复workspace、消费者或项目全量门禁。没有改候选源文件。git diff --check在报告头部Markdown双空格硬换行处提示尾空白，非业务问题，不为此重复测试。

## 证据边界

本轮运行真实私有解析、扫描列表及状态累积/提交函数，并静态核对生产调用。未对硬编码外部端点发HTTP异常报文，缓存/冷却外层路径以源码核对为主，不宣称完整查询实例已离线实测。共享消费者的既有degraded守卫未改；原a1245eb消费者结果不能冒充2227f14新运行结果，最终门禁前按下述要求补一次当前消费者回归。

## 交给agy的最终验证

保持已审Rust业务代码不变：
1. 在当前候选执行cargo test -p xnlh-real -p xnlh-ops，核对共享客户端消费者兼容；不修改引擎测试/断言凑绿。若失败先定位，新增业务修改须回预审。
2. 构建本地门禁所用cargo build --release -p xnlh-ops --bin xnlh-ops，记录源码完整SHA及实际产物路径/SHA并确认OPS_PARITY选中。hl-client已变，不能用旧5974d055产物证明当前候选；不构建/上传生产交易引擎发布包。
3. 准备有来源的本地测试数据，不改时间戳或断言；一次code_check.py --full。使用scratch包装器subprocess.run直接捕获returncode，monotonic包围完整进程，保留新原始日志、独立JSON、日志SHA、源码身份/未提交差分、数据与实际后端来源、skip清单。包装器源码附既有报告，临时执行脚本清理；旧日志不覆盖。
4. 门禁13/13后仅更新报告/看板，提交推送原分支交codex最终验收；不整支合入codex过程分支，不合main、不部署、不连接生产、不读凭据。核心hl-client合入另报具体差分待用户明确批准。

不为补齐未知边界新增HTTP框架/公共API、不启动新模型或其他修复。当前目标是按既定范围交付主干候选，不继续增加无关工程。
