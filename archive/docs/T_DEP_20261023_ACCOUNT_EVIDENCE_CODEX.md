# 账户证据基础生产发布 — codex — 2026-10-23

**当前状态：deployed_verified。** 用户完成基线报备后明确“执行本批 real 部署”，已完成下列清单；实际结果见末节。

历史前检状态：preflight_ready_pending_final_execution_confirmation。用户“合 并且部署”已明确批准核心候选合入及本批发布；随后单独批准“允许本批前后取副本核查并清理”。按AGENTS §3 Ask First 3，在实际二进制替换前报备以下基线、身份和回滚；本阶段未上传发布物、创建stage、替换或重启。

## 主干与来源

- 主干已快进到0c52aa94ecb400f5090542d48c0aa7a22d731ce5；本候选曾报备13文件4593+/13−（四业务文件，其余文档/证据），用户“合”批准。主仓原有CLAUDE.md与.claude/settings.json删除保持不动，未声称主仓干净。
- 发布准备独立工作树从上述最新主干建立，git diff 0c52aa94ecb400f5090542d48c0aa7a22d731ce5 --为空。与受测业务dcdf5fd347daeb2b29bfc90018d2cd9e8e18c9ed的quant-rs差分为空。最终全量13/13、直捕0/155.285s，Rust301通过；不重复门禁。
- 本地新real 395f09b0ea4b6abd7758b54fb0ee76264d5f4d904c4ca5d17610eb382c82fea1，7009400字节；gzip 5ea167fe4c5cbf5e2d14584d76295dd2a71428a68bfed762df4bc2c82fc6cd9f，3314240字节，解压回环相同。
- 禁网、隔离.env及私有目录的--once --dry-run退出0；刻意空池/无真实账户与行情，不作为真实成交验收。日常venv/PyO3不改。

## 09:52:08–09:52:09 UTC前基线

只读.backup下载后两层SHA/大小匹配，integrity_check ok；本地mode=ro&immutable=1核查前后摘要不变，远端前检目录已清理。

- 原real运行与磁盘均939351e78e96b88d2d602d06e58aa06ba99e0d21b7aa0c45838e1491e0c22ed5；PID2694862，07:59:06 UTC启动，active/running/NRestarts0。dashboard、collector active。
- 资金/equity 785.76031；peak805.651642，连亏0，kill0/reason空，day_start785.76031，exposure0。
- 最新equity及完整__FLAT__快照09:51:41 UTC，0仓；最近权益间隔34/30秒。未决影子键0、成交20，未调用新证据表；当前account_evidence_*表不存在。
- Gate ON/asof2026-10-23 06:00/b_now0.0857/drop_pp-14.3/needs_human=true；五标的池保留。最新自然巡检09:50:01 OK。
- 原件SHA f7f01228f8bd5f48d6da351b6938b97b65a8d343b019e2ba70fa365e1a6cb948；gzip SHA b5d8c67f2076d42adc63bfab52d2abe636586e788578b724e8817508102d73cb。这些是账面与日志事实，交易所实时挂单未独立核查。

## 报备清单

1. 刷新实际运行/磁盘旧SHA、PID和即时只读副本；核对本批基线、无run_daily、来源和发布物不漂移。任何漂移或未知停止，不默认继续。
2. gzip/scp -O -C上传固定三成员包到/tmp/xnlh-ledger-20261023-0c52aa9；核对压缩、tar、内层gzip与真实binary摘要，拒绝多余/软硬链成员。
3. 备份旧real、字节不变的ops与manifest，安装固定守卫回滚脚本到/opt/xnlh/backup/account-evidence-20261023-0c52aa9；同目录stage新real并校验。备份存在不免除旧运行SHA断言。
4. 仅stop xnlh-real，确认inactive/MainPID0/无残留；停服副本下载核查通过后，同目录mv -T只替换real并start；核对active/新PID及/proc、磁盘双SHA。
5. 核查锁/参数签名/池/REST与WS/新心跳；前后副本对资金、全部shadow/池/成交及新表仍未启用；正常过期事件/快照另按id验证。等待自然巡检，不触发手动通知或下单。
6. 清理本批传输目录与stage，保留安全旧版备份和本地副本。ops、unit、其他服务、配置、cron、Gate、模型及风险阈值不改。

回滚命令（仅报备，未获执行回滚授权）：

```bash
bash /opt/xnlh/backup/account-evidence-20261023-0c52aa9/rollback.sh
```

回滚目标real939351e7/opsd8df08e5均为当前TLS安全版，不恢复数据库；异常只取证报告，不擅自执行回滚。新接口没有接入运行循环，本批部署不自动调整本金、净值、成本归集或解熔断。

完整身份、基线与执行期收据统一追加至[T_DEP_20261023_ACCOUNT_EVIDENCE_CODEX.json](T_DEP_20261023_ACCOUNT_EVIDENCE_CODEX.json)。

## 实际执行与验收

发布复用此前已验分段驱动及仓内deploy_rust_binary.py的守卫回滚生成器；通用execute_cutover还包含主库直查、ops与unit替换，超出本批范围，因此未整段调用。实际仅执行已报备的只读副本、固定real备份/stage/切换/启动/核验/清理，各阶段脚本与数字退出收据在JSON中保留。

- **批准**：user“合 并且部署”；独立批准本批前后副本与清理；来源/前基线/回滚报备后user“执行本批 real 部署”。未获或执行实际回滚授权，不虚构消息精确秒数。
- **固定身份**：仅real939351e7→395f09b0，10:01:05 UTC启动，新PID2699039；10:05:55仍active/running、NRestarts0，/proc与磁盘均完整新SHA。opsd8df08e5、dashboard2637525/collector1755712未变，unit/配置/cron/Gate/模型/参数不改。
- **传输与切换**：压缩包/tar/严格3个普通成员/内层gzip/binary摘要逐层通过；固定旧版备份与回滚脚本留/opt/xnlh/backup/account-evidence-20261023-0c52aa9。两次停服前旧PID/运行与磁盘断言通过，确认inactive/MainPID0/无残留后才替换。取停服副本本地核查通过，仅同目录mv -T real并启动，未自动重试或回滚。
- **五份副本**：前检加pre/ready/stopped/post，均mode=ro仅.backup、gzip/scp-O-C下载及双层摘要核查；仅本地immutable只读SQL。最新post权益/快照2026-10-23 10:01:47 UTC，785.76031/账面空仓、peak805.651642、连亏0/kill0、Gate ON/未决0，全部shadow/池/成交表逐行相同。新account_evidence_*表仍不存在，接口未被自动调用。
- **启动维护**：删除235条快照，逐id确认全过30天，共同快照字段不变；新增2个快照，event归档新增0。没有恢复此前已误删历史，未把正常过期清理当业务值漂移。
- **现场运行**：锁获取、参数bd92ed9d、五标的、10 HIP-3 DEX解析、真实REST/WS及360 bars同步正常；正常启动按已有配置设置五标的2x isolated，不是新增策略参数。启动周期Gate ON拦新入场，持续785.76/0仓，至10:05观察无panic/ERROR/TLS错误；自然巡检10:05:01 OK。未等下一11:00自然小时，不声称已验自然成交或资金流水事件。
- **日志边界**：保留v1混合stdout原始记录；最终v2严格解析UTC前缀，无法归属时刻的SDK/历史混合行另存，不将旧行当新周期事实。客户端与服务器时刻分别保留，不推导精确停机秒数。
- **清理与留底**：10:05:55确认本批/tmp/xnlh-ledger-20261023-0c52aa9和real stage均不存在；旧real/ops、manifest/守卫回滚入口保留并核SHA。未执行回滚、未手动下单或改Gate；交易所实时挂单未独立查询。
- **交付**：本轮无业务源码修改，不重跑代码门禁；生产实施记录在独立文档分支待后续批准合主干。临时执行脚本完整归档后删除，下载副本与引用原始日志保留scratch/account-evidence-deploy-20261023。
