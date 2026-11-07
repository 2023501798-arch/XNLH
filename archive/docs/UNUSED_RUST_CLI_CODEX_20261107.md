# 未使用Rust CLI清理（任务3）
codex；固定基点a50177185525d936c6e7094ccfb127d28f207619。

## 改动
删除rolling-cli和portfolio-cli四个文件（572行），移除Cargo workspace两项和lock中两个本地包31行。没有改生产或回测算法。未删其他crate。

## 引用核查
脚本、测试、门禁无运行调用。除workspace/lock与CLI本身，仍有quant-rs/README.md:48–49的说明和engine.rs:2882历史注释；归档里还保留旧构建清单与历史报告。这些文字不是运行依赖。README受单独规则变更批准约束，本批未修改；后续文档清理需删除那两行工具介绍。engine.rs属于本批禁止修改的核心路径，未为旧注释扩范围。

## portfolio-engine必须保留
quant-pyo3/Cargo.toml直接依赖Rust portfolio-engine；其src/lib.rs:4、run_rolling_backtest调用rolling::run_rolling_backtest_with_config，Python quant/core/rust_accel.py:163调用该扩展。不能因两个CLI删掉就删crate，否则保留的研究入口会编译失败/能力丢失。
quant/backtest/portfolio_engine.py是独立Python实现；test_backtest_fixes引用的是该Python类。pipeline/provenance记录Rust rolling.rs来源指纹；rust_contract_audit给该回测域分类。删除Rust crate还需要重写扩展调用、Python加速回退及来源指纹规则，超出本批，不值得为当前精简目标去做。

## 验证
构建命令与release_real.sh一致：cargo build --release --offline -p xnlh-real -p xnlh-ops -p backtest-cli，CARGO_TARGET_DIR为现有xnlh-release缓存。没有执行任何发布脚本。
real SHA256：bc4709d09fd08d748056ffb190cf1ddfbf0d2b4752ff84836f2eac3363fba9ce。
ops SHA256：fd8ac7b1bed8d11c2ab2b08a3b62b5113f71107f62a0c8ae72330e86fbd7b30e。
两者均与用户指定和构建前缓存锚点完全一致。
独立ext4工作树、独立输入复制且逐文件摘要一致：完整12/12 PASS，747 passed / 2 skipped / 1 warning；门禁89.19s，包装器90.01s，子进程直接退出0。
受测差分SHA256：da73fc35c0b147ea5695c031563ba64fe2b18b094d73584a0df9d39625ed1937。
原日志SHA256：0cacdf8b83b89381cfa51f1c926d4e1639f968f762760d2d5ffb49150b18b7e0。
源日志/收据：D:/XNLH/scratch/codex-20261107/r3/。本报告与看板最终状态为门禁后纯文档更新。

## 边界
未修改核心风控、run_daily、研究模型或规则文件；未读取密钥/.env、未连生产、未合main、未部署。门禁的封存后输入仅由自动门禁使用，未人工研究分析。
