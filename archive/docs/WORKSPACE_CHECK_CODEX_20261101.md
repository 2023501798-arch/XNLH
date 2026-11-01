# 本地开发准备检查（codex，2026-11-01）

用户要求从可直接看到效果的维护改进开始，本批实施第一项。基于 origin/main@9b38e65，独立分支 codex/T-OPS-20261101-workspace-check；与待合的文档整理候选分开，不携带多 DEX 候选代码。

## 使用

在 WSL 的项目 quant-go 目录运行：

~~~bash
go run ./cmd/xnlh-ctl workspace check
go run ./cmd/xnlh-ctl workspace check --root /mnt/d/XNLH --python /home/man_shan_ji/xnlh-venv/bin/python --json
~~~

新增 --root、--python、--data-dir、--target-dir；全局 --json、--quiet、--timeout 继续生效。相对参数路径按所选 root 解释；CARGO_TARGET_DIR 相对路径按 root/quant-rs 解释。未指定 root 时只从当前目录向上识别，不猜另一个仓库或加载账户配置。

- 解释器选择顺序：显式 --python → VIRTUAL_ENV/bin/python → PATH 的 python/python3。显式路径或已选虚拟环境坏了，不退回其他解释器。
- 数据路径：--data-dir → 非空 XNLH_DATA_DIR → root/data；宇宙库核查 root/quant/universe/universe.db，与现有门禁入口一致。只看非空普通文件元数据，不打开 SQLite、不读行、不检查业务新鲜度；不存在也不建库/建链。
- 依赖从 quant/requirements.txt 的固定版本声明读取，以 Python -I -B -S 和标准库元数据查询比较；不执行项目或依赖导入、不运行 .pth/sitecustomize，不安装包。未来非固定版本/包含式声明需显式扩展解析，不能静默略过。
- Go/Cargo/rustc 只核实 PATH 可执行入口，不调用工具链自动安装；产物按 --target-dir → CARGO_TARGET_DIR → root/quant-rs/target 检查。Cargo 配置另设 target 时用参数明确选择。
- xnlh-ops/backtest-cli 是门禁输入；real 缺失显示 WARN，发布前单独构建核验。文件存在不代表构建来自当前源码，报告固定 financial_checked=false、build_verified=false。
- 准备项齐备退出 0，缺项退出 1；用法/根目录错误退出 2。报告列出实际选择路径和处理建议；不自动修复。

## 接线与验证

main.go 在加载账户/SSH/.env 配置之前分流 workspace；新增独立命令适配与本地检查模块。没有修改 doctor/check 的现役语义、依赖锁文件、Python/Rust、发布清单或生产服务。

正式回归覆盖：缺库、0 字节/目录/坏软链、缺产物/执行权限、显式路径防回退、依赖缺失/版本冲突/名称归一化、坏解释器响应/退出/取消/超时、真实 Python 隔离启动、CLI JSON/文本/quiet/帮助/坏参数与默认根目录发现。针对本批的测试先于实现编写；旧代码没有该命令，预期失败，不解释为生产故障。

定向 go test、Go 全八包 -race 与 go vet 通过；最新补充后再定向复核。真实二进制的本地运行记录见 [local-smoke.json](workspace-check-20261101/local-smoke.json)：普通非登录环境默认 Python 缺依赖，正确解释器下已有本地目录齐备，新独立工作区如实报告缺少的数据和产物；四份本地数据文件大小/修改时间未变。该本地数据目录属于 agy 候选工作树，不能将它当成主干或云端财务核验。

未运行全量发布门禁，也未提 PR/合入 main/采用为现用工具；含代码主干合入前仍需按 AGENTS 跑完整门禁。没有连接生产、联网查账户、安装依赖、读取 .env、建立软链或更改数据库。
后续 Go 巡检总览与门禁自动保存属于另两项体验改进，本批未混入。

## 后续归集（2026-11-01）

上述独立验证保留原时点；现已归集到 `codex/T-CLOSE-20261101-maintenance`。联合验证与最终交付边界见[收尾记录](MAINTENANCE_CLOSEOUT_CODEX_20261101.md)，不据旧“未带入/未跑”文字推断新候选状态。
