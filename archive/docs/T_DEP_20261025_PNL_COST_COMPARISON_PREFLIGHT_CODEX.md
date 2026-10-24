# 退出风险与费用只读差异：单件 real 发布前检

- 负责人：codex；北京时间任务日 2026-10-25。
- 状态：`preflight_ready_pending_batch_database_authorization`。用户已明确“部署”；本批数据库副本与完整基线后的最终执行尚待授权，未上传、停服或替换。
- 已合主干：`156e2fa5d3ff5621341602cec5e8b5cf6d1769cc`。
- 业务构建源：`6d0b06a7d83cb1e803effd8f821ad68bd0089e32`。本工作树干净，与已合主干在 quant-rs、quant-go、quant/scripts、quant/services 的差分为空。复用该源最终全量 13/13、直接退出码0与571 Rust测试证据，不重复门禁。

## 固定发布物与本地验证

- real：7,583,288字节；SHA256 `5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c`。
- gzip：3,559,671字节；SHA256 `e66610b2e03510e3629ccf8f081c06475b20e9d3be95a65709ae64f7b06c4804`。本轮已复核压缩层和解压层。
- 本地固定目录：`/mnt/d/XNLH/scratch/deploy-pnl-comparison-20261025/`。
- 实际release的 `--dry-run --once` 在私有网络/挂载与私有数据目录隔离运行，真实退出码0。空行情、缺元数据及Gate等告警来自离线空夹具，不能视作线上故障或真实交易验收；无外部HTTP/WS。参数签名 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`。
- 原始收据：上述目录 `offline-smoke.json` / `offline-smoke.log`。

## 线上只读核查：2026-10-24 20:29:25 UTC

- real：active/running，PID2835204，启动15:35:13 UTC，NRestarts0；运行与磁盘SHA均 `065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558`，7,558,424字节，admin:admin/775。
- ops磁盘SHA：`d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`。
- dashboard PID2637525、collector PID1755712，均active/running，NRestarts0。
- 引擎最新已见心跳20:29:02 UTC，四舍五入权益785.76、0仓；巡检最新成功20:25:01 UTC。本轮日志没有显示run_daily进程；该瞬时取证不保证稍后无调度。
- cmdline原始字节摘要 `208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d`；不与不同算法的参数签名混比。
- 本轮未读取生产数据库，精确资金、峰值、日初权益、连亏、熔断、Gate与侧账基线均待本批只读副本核实。历史副本不作为本轮即时证明。
- 只读取证进程退出码0；原始 `remote-readonly.log` SHA256 `b03ed72101587aba3d31a3f1421799accd837a913e91681550e69a7550d99979`，同目录JSON保留命令与边界。

## 拟定发布闭包（尚未执行）

1. 单独取得本批前后只读 `.backup` /下载核查/专属临时目录清理授权；只用副本核查精确资金持仓、风控Gate、费用与风险审计基线。
2. 补齐完整前基线和守卫回滚清单后，报用户最终“执行”。远端计划临时目录 `/tmp/xnlh-deploy-pnl-comparison-156e2fa`，备份目录 `/opt/xnlh/backup/pnl-comparison-20261025-156e2fa`。
3. gzip+scp传输，两级SHA校验，同目录暂存；重新核对运行/磁盘旧SHA及状态，停服确认无进程后仅原子替换real，保持现场属主权限；仅启动xnlh-real。
4. 核运行/磁盘新SHA、REST/WS/心跳、后台摘要与错误；核前后副本及无关服务/ops未漂移，清理专属暂存。自然真实退出尚未发生时，比较功能保持待事件验收。
5. 不改变ops、dashboard、collector、service配置、cron、策略、风控阈值或Gate。现有通用发布器会同时处理ops/service并直接查库，故本批不用其整体执行路径，沿既有单件real分段规程执行。
6. 守卫回滚命令将在前基线完成时固化：仅恢复本批备份的旧real并停启该服务，不回写数据库、不回滚ops；需另获回滚授权，不自动执行。此时回滚脚本尚未安装，不报不存在的命令为可用。

本批只新增展示/只读核对；原即时风险决定、连亏、阈值、资金费未归属与最终性未知边界不改变。
