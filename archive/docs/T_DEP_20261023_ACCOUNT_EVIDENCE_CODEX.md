# 账户证据基础生产发布 — codex — 2026-10-23

状态：preflight_ready_pending_final_execution_confirmation。用户“合 并且部署”已明确批准核心候选合入及本批发布；随后单独批准“允许本批前后取副本核查并清理”。按AGENTS §3 Ask First 3，在实际二进制替换前报备以下基线、身份和回滚；本阶段未上传发布物、创建stage、替换或重启。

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
