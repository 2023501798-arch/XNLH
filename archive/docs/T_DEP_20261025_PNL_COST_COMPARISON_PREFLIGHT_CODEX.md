# 退出风险与费用只读差异：单件 real 发布前检

- 负责人：codex；北京时间任务日 2026-10-25。
- 状态：`deployed_verified_pending_docs_merge`。用户已明确“部署”；本批数据库副本与完整基线后的最终执行尚待授权，未上传、停服或替换。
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

## 本批授权副本核查完成：2026-10-25 03:48:58 UTC

用户明确“允许本批前后取副本核查并清理”。以源库mode=ro执行SQLite backup，下载压缩包后解压，远端与本地两层摘要一致；本地 mode=ro&immutable=1 核查前后文件SHA不变。仅删除本批两个临时副本文件并rmdir，远端返回CLEAN，无部署载荷上传/替换/停服。

| 项目 | 本轮实测 |
|---|---|
| 原始副本 | 18,481,152字节；SHA256 `9a515633cd391a9004b8880f0fa062ce8acafb25f3f81edaff6e6fc76d452f47` |
| gzip副本 | 2,790,963字节；SHA256 `80b5264572654e9d2d4e2e78496127e3082314e5eba74f9edb0eb147ec98bacf` |
| 完整性 | integrity_check=ok |
| 最新账本/完整持仓快照 | 2026-10-25 03:48:52 UTC；equity=capital=785.76031，positions=0；同批唯一__FLAT__、size/notional=0 |
| 权益节拍 | 03:47:17、03:47:48、03:48:21、03:48:52，均785.76031/0仓，间隔31–33秒 |
| 峰值与日初 | peak_equity=805.651642；day_start_equity=785.76031；daily_anchor_day=2026-10-25 |
| 熔断与连亏 | kill_switch_stopped=0、reason空；consecutive_losses=0；shadow exposure_pct=0 |
| 门禁 | ON/拦新仓；asof=2026-10-24 06:00:00 UTC、b_now=0.1429、drop_pp=-8.6、needs_human=true；保留实际计算时间，不冒称当日实时重算 |
| 在途/止损键 | entry_inflight_、sl_inflight_、pending_sl_cancel_、sl_cloid_匹配0；仅账面，不推定交易所实时挂单绝对为空 |
| 成交 | 20笔；最新2026-09-28 06:00:00 KORU/eod，无新成交 |
| 证据/费用 | batches439、events0、checkpoints3；cost_heads1/revisions251/claims0；现head revision251 |
| 风险决定审计 | risk_decision_audit表尚不存在；无真实退出触发，不生成假样本，不称差异功能实盘已验 |
| 当前服务/版本 | real active PID2835204/NRestarts0；运行与磁盘旧065c31b3全SHA如上；ops仍d8df08e5；dashboard2637525、collector1755712均active |

### 固定最终切换清单（等待用户执行）

- 源码为已合`156e2fa5d3ff5621341602cec5e8b5cf6d1769cc`，业务构建源`6d0b06a7d83cb1e803effd8f821ad68bd0089e32`；两者业务目录差分为空，发布工作树未改业务；最终全量13/13/数字0及隔离启动0复用既有固定源证据。
- 只将 `/opt/xnlh/bin/xnlh-real` 从 `065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558` 替换为 `5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c`。停启仅该服务；保持admin:admin/775。ops、其他服务、配置、cron、Gate、阈值均不改。
- 执行前重新核身份、运行/磁盘旧SHA、最新授权副本资金/持仓/风控，出现漂移或非空持仓即停止本批切换并报告；不拿此处旧时间窗直接越过即时守卫。副本/传输异常也立即停止，备份存在不豁免旧SHA检查。
- gzip+scp -O -C上传，两层SHA校验；旧real备份至 `/opt/xnlh/backup/pnl-comparison-20261025-156e2fa/xnlh-real`，逐件校验；同目录stage通过后停服确认MainPID=0再mv -T替换；开机验证新运行/磁盘SHA与日志、后台摘要及前后副本。
- 执行期间不清理其他历史备份。异常保留现场，不自动回滚。
- **已本地固化、bash -n通过但未执行的守卫回滚命令**：`wsl -d Ubuntu-24.04 bash /mnt/d/XNLH/scratch/deploy-pnl-comparison-20261025/rollback-real.sh --execute-approved`。仅在本批已生成旧备份、且线上仍为本批新SHA时恢复旧real并停启该服务；无数据库/ops恢复。回滚另需明确授权。脚本全文随本节证据归档，远端尚未放脚本。

原始收据及回滚模板归档：[索引](PNL_COMPARISON_DEPLOY_20261025/index.json)、[收据包](PNL_COMPARISON_DEPLOY_20261025/preflight-receipts.tar.gz)。数据库副本只在本地scratch留存，不进Git。本轮只有副本核查和既定临时清理，没有生产二进制上传、替换或重启。

## 执行状态更新

user已明确“执行本批 real 部署”；本批已单件替换并重启real，PID2852486/新5b25d037，财务风控无漂移，后台首轮摘要真实输出不可用边界，专属暂存已清理。前文待授权描述是当时前检快照；实际见[执行收据](T_DEP_20261025_PNL_COST_COMPARISON_EXECUTION_CODEX.md)。
