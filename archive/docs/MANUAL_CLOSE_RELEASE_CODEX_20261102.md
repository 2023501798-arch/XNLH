# 手动平仓修复 real 单件发布 — codex / 2026-11-02

## 已批准与当前停止点

user 明确“合入 部署”，候选198e444已快进合origin/main（24dcfbc→198e444）。生产 .backup 下载与本批临时目录清理另获“允许本批前后取副本核查并清理”。user在本清单报备后明确“执行本批 real 部署”；已完成下方实际发布核验。下述前基线与固定清单保留为当时依据，不当作尚未执行的状态。

## 固定发布物

- 受测/编译业务来源d1cca80b4992947e39168c2b1797ed085048bc8a；编译、全量门禁前后该提交工作树干净。合入198e444d6dbf4db13808605375a91cbb3fc86747只追加验收文档，Rust源码差分为空；本轮开工git status为空。
- 新real SHA256 0f095a4ae237c1b502a08ef2b3510c7bda9e3d96c9c63ed7084b450b20da24ad；7612216字节；gzip SHA256 c4cec6e5d9f483b974ab42d401350ff2832634996072097d9b874a17535426bc / 3574879字节。包和原件已本地固定。
- 最近门禁13/13、直接退出0、Rust407项通过；见[修复验收](MANUAL_CLOSE_CODEX_20261102.md)。不重复跑纯文档门禁。
- 本批仅替换 /opt/xnlh/bin/xnlh-real，停启 xnlh-real.service。面板、采集器、ops、参数、Gate、下单入口均不扩大操作范围。

## 新鲜前基线（2026-11-02 11:12:41 UTC）

- equity=capital 762.743071，positions=0；equity与FLAT完整批次同拍 2026-11-02 11:12:38 UTC，最近8次写入间隔30–34秒。
- peak_equity 805.651642；kill_switch_stopped=0 / reason为空；consecutive_losses=0；day_start_equity 762.25447 / anchor2026-11-02；Gate OFF，B0.2571，asof2026-11-02 06:00:00。
- 三服务active/running、NRestarts0：real PID3068210，08:25:59 UTC启动；dashboard PID3059329；collector PID2976573。
- 运行进程与磁盘旧SHA一致：6cfdbae3cae1289506c6574a1d23ad4773abf935e9a00ab8dd5a1e65d553e189。
- trades28；唯一未决项 external_close_pending_KORU。25.5份、开价11.918、开仓05:00:01 UTC、检测平仓05:51:55 UTC；身份/止损cloid与本地已测输入一致，未清除。
- .backup原件 26656768字节 / b605652860d82121a5d4123228ff34826e7aa62e36907c452d6769598b1cc6af；压缩包 4093460字节 / ba88b2157f4b0afa4653a4ba4b7f1cffe0fe1ac4aa7ab5e3615cc5a52c38ff03。两级摘要与本地回环解压/只读核验通过，原库未写入。

## 收到执行后的固定顺序

1. 刷新旧进程/磁盘SHA、完整账本副本与本基线；漂移则停止。不把部署前副本等同交易所挂单实时证明。
2. gzip+scp上传并两级核验；原件备份到 /opt/xnlh/backup/deploy-manual-close-20261102-d1cca80/bin/xnlh-real；验证旧件后用同目录 .xnlh-real.stage-manual-close-d1cca80 暂存。
3. 停服前再次断言旧PID/运行/磁盘SHA。正常停止real，确认inactive/MainPID0/无残余进程后 mv -T 原子替换，再启动real。不人工强杀，不自动回滚。
4. 检查新进程/磁盘双SHA、参数签名bd92ed9d…、锁/WS/心跳与错误日志；面板和采集器PID/启动时间/文件摘要保持。
5. 授权后检副本核验：账户资金与风险锚点保持；真实引擎应将KORU自动补记一次，trades28→29、pending消失，真实退出时间05:51:54；账本净额0.610670634 / 配置费0.052329366，区别于公开实际费0.174399 / 实际费后0.488601。不会再次从余额扣费用。
6. 后检副本下载并核对摘要；只清理 /tmp/xnlh-deploy-manual-close-d1cca80 本批已知文件，保留旧二进制回退。若实际成交/挂单或新风险状态变化，保留现场并报告，不擅自改库或清pending。

## 回退清单（报备，不自动执行）

旧件计划保留 /opt/xnlh/backup/deploy-manual-close-20261102-d1cca80/bin/xnlh-real，SHA 6cfdbae3cae1289506c6574a1d23ad4773abf935e9a00ab8dd5a1e65d553e189；只在另获明确回滚授权后：验证旧件摘要 → 复制为同目录rollback stage → 正常停real并确认PID0 → 原子替换 → 启动并核验运行/磁盘旧SHA。回退不回滚已提交财务数据，已补记交易不删除。

命令（必须先验证旧件存在及摘要，以下仅为清单）：

```bash
sudo -n sha256sum /opt/xnlh/backup/deploy-manual-close-20261102-d1cca80/bin/xnlh-real
sudo -n install -o root -g root -m 0755 /opt/xnlh/backup/deploy-manual-close-20261102-d1cca80/bin/xnlh-real /opt/xnlh/bin/.xnlh-real.rollback-manual-close-d1cca80
sudo -n systemctl stop xnlh-real
# 必须核实inactive、MainPID=0及无残余进程才继续
sudo -n mv -T /opt/xnlh/bin/.xnlh-real.rollback-manual-close-d1cca80 /opt/xnlh/bin/xnlh-real
sudo -n systemctl start xnlh-real
```

原始收据与脚本保存在 manual-close-release-20261102/；生产数据库副本与二进制只在scratch本地留存，不入Git。实际发布结果见下一节。


## 实际发布完成收据

- **批准**：user明确“执行本批 real 部署”，记录于 2026-11-02 11:33:47 UTC；原始回复尾部标点保留在 cutover-approval.json，不改变授权动作。副本下载/清理另已获准。
- **停服与替换**：切换前运行/磁盘旧SHA均6cfdbae3…且账面FLAT0/资金762.743071、trades28/KORU未决1项。旧件备份并核验后，同目录stage新件；停服实测inactive/dead、MainPID0、无残余real进程，再mv -T原子替换。未强杀、未回滚。
- **新进程**：2026-11-02 11:35:16 UTC启动，PID3070170；运行与磁盘SHA均0f095a4ae237c1b502a08ef2b3510c7bda9e3d96c9c63ed7084b450b20da24ad，active/running、NRestarts0；参数签名bd92ed9d…保持。独占锁、5标的、WS和初周期取数按新日志核实。
- **真实自动补记**：引擎日志11:36:01确认KORU external execution inserted=true；后检副本trades28→29，交易ID EXT_KORU_20261102_050001，实际退出05:51:54、均价11.944、exit_type=external_close。external_close_pending_KORU清除，无新增在途键。只记一次，不是手工SQL补账。
- **账本与资金**：该笔按现行配置费记net0.610670634、fee0.052329366；公开实际费用后的0.488601仍是另一口径，不把前者冒称实际净额。账户equity/capital仍762.743071、持仓0；peak805.651642、kill0、连亏0、day_start762.25447与GateOFF/B0.2571均保持，未二次扣款。
- **下载验证**：before/after .backup本地下载、两层摘要与回环解压通过；后检只读副本复核29笔及唯一KORU记录、真实退出时间/均价/净额/费率、pending为空。原件和压缩包摘要见before.json、after.json，副本不入Git。
- **连续运行与未动范围**：最终 2026-11-02 11:38:38 UTC 核查仍为同PID/运行磁盘同SHA/NRestarts0，连续心跳正常；本观察窗口未见panic/[ERROR]/Invalid nonce或KORU remains unknown。dashboard PID3059329、collector PID2976573及启动时间和面板JS/HTML摘要保持。本批未发布前端，既有日期时窗面板文件仍待另批发布。
- **清理与回退**：2026-11-02 11:37:02 UTC本批/tmp目录清理实测CLEAN；stage不存在；旧real保留 /opt/xnlh/backup/deploy-manual-close-20261102-d1cca80/bin/xnlh-real，最终再次核验旧SHA6cfdbae3…。回退未执行，不回滚已补记财务记录。
- **记录状态**：业务已合main@198e444；本发布记录由user本轮明确“合入”批准，随codex/T-DEP-20261102-manual-close快进归集主干。未重复运行纯文档全量门禁，未启用子代理。

## 合入收尾

user本轮明确“合入”，本批仅归集部署记录与任务状态，业务源码对198e444保持零差分，不重复跑代码门禁、不操作生产。快进后注销本批工作树；其scratch原样转存至 /mnt/d/XNLH/scratch/retained-manual-close-20261102，保留已授权数据库副本、测试输入、发布物与原始日志。历史收据路径仍表示当次执行位置，不改写历史内容；共享构建缓存保留，其他Agent工作树/分支不动。
