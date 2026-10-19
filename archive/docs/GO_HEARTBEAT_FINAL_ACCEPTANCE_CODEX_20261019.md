# Go心跳巡检最终限定验收（codex）

- 结论：通过，具备申请主干合入条件；本记录不批准合入或生产发布。
- 候选：agy/T-FIX-20261019-GO-HEARTBEAT@ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632；基线main@83a74d6。相对主干4文件1704+/12−，独有4条提交均为agy本单，未夹带codex审阅提交。

## 实际复核

逐轮业务差分已审，最后cc6c9de→ab3693a仅收尾心跳采集编码：移除mktemp/错误文件重定向/rm，编码错误全内存处理；分别捕获base64、最后tr规范化的非零结果，失败清空payload、传递ENCODE_FAILED及退出码。生产片段与本地fixture共用HeartbeatRemoteScriptSnippet，不再复制测试模板。

既有R1/R2/R3/B1/B2修复保持：独立完整OK行、后续未知/未完成块不能HEALTHY，失败覆盖旧成功，合法新成功恢复；新协议按键存在性识别，空/未知/矛盾状态与坏payload不回退；完整UTC时间及零未来容差；生产wrapper传zero clock，在SSH响应后取时。没有改Rust、策略、风控或cron。

本轮独立运行：`go test -count=1 -run 'TestCheckHeartbeat|TestRunRemoteCheck|TestCodexHeartbeat|TestRemoteHeartbeatBash' ./pkg/ops`，退出0，0.095s。包含前轮反例、base64/tr空及部分输出失败、同源fixture和只读检查。gofmt -l两份Go文件无输出，git diff --check通过。未重复执行执行方race/全包或全量pytest。

## 全量原始证据核对

- 实际读取主仓scratch/code_check_receipt_go_heartbeat_final.json与code_check_full_go_heartbeat_final.log：受测业务SHA即ab3693a，数字proc_returncode=0，13/13 PASS；门禁311.26s/外部单调311.34s；TESTS 424 passed / 6 skipped，PARITY_CONTRACT 2 passed / 20 deselected。
- 本轮实际计算日志SHA256=`acae6d0c1ef01e9fe4f4b7b139b75e0d83c010a80a62fe5fa5d1c7ac051eff82`，与收据一致；实际Rust后端摘要与收据一致：ops=`d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`，backtest-cli=`1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f`。只作当前环境后端绑定，不升格L3独立环境重建。
- 数据目录为主仓scratch/fresh_data，worktree data及universe.db为该受控目录链接。初始缺库失败轮按执行方报告留存_fail文件，不以重新挂载数据抹去失败历史。
- 原日志仅pytest汇总；6项skip和20项deselected均未执行，本轮未取得原运行逐项skip原因，明确保持未验证，不假设均需凭据或均无关紧要。不为补这段描述再跑全套pytest。
- 原始收据完整副本见附录；候选报告/看板在提交时尚写“准备全量”，由本终验保存已完成结果与后续状态，不能据旧文案误读实际门禁未跑。

## 限定结论及后续

本批修复Go消费者的日志状态可信度，保留既有Strict行为：CRIT在strict模式退出1；WARN为DEGRADED、非strict的既有返回语义不改。15m/60m是本批Go显示策略，不冒称Rust权益阈值或全系统SLA。未知/未完成日志不显示HEALTHY，不保证精确区分进程正在运行与运行中断。

采集片段静态已无新增显式写盘命令，fixture无临时文件残留；不由此声称SSH整个远端探针或操作系统层面从无任何写入。legacy辅助函数是测试内同构说明，不作为旧提交真实执行证明。

用户批准后才可快进合入agy候选；不要求合入codex审阅分支。合入后在后续文档收尾校准本单状态与终验引用，清理worktree。当前主仓干净、未合main、未连接生产、未部署。生产发布、读生产库、重启仍需另行报备授权；不因Go修复而重启Rust交易引擎。

## 附录：直接捕获的全量门禁收据

```json
{
  "command": [
    "/home/man_shan_ji/xnlh-venv/bin/python",
    "quant/scripts/code_check.py",
    "--full"
  ],
  "interpreter": "/home/man_shan_ji/xnlh-venv/bin/python",
  "interpreter_sha256": "e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f",
  "cwd": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-HEARTBEAT",
  "env_xnlh_data_dir": "/mnt/d/XNLH/scratch/fresh_data",
  "git_commit": "ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632",
  "ops_bin_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-HEARTBEAT/quant-rs/target/release/xnlh-ops",
  "ops_bin_size_bytes": 8240696,
  "ops_bin_sha256": "d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062",
  "backtest_cli_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-HEARTBEAT/quant-rs/target/release/backtest-cli",
  "backtest_cli_size_bytes": 2794896,
  "backtest_cli_sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f",
  "proc_returncode": 0,
  "elapsed_seconds_monotonic": 311.34,
  "time_start_utc": "2026-10-19T14:42:35.231820+00:00",
  "time_end_utc": "2026-10-19T14:47:46.569142+00:00",
  "log_path": "/mnt/d/XNLH/scratch/code_check_full_go_heartbeat_final.log",
  "log_sha256": "acae6d0c1ef01e9fe4f4b7b139b75e0d83c010a80a62fe5fa5d1c7ac051eff82"
}
```
