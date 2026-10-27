# A/B/C合入、本地工具采用与面板后端发布

记录日期：2026-10-28（北京时间）；执行收据使用UTC。codex独立执行，无子代理。

## 批准与来源

用户原话：“合入 上线 给我一个 比较清晰的示意图 让我也清楚 整套系统 目前是怎么运转的”。
批准人user；消息没有可核实的精确秒数，不补造授权时刻。
已报备范围：本地采用新版Go工具；仅发布app.py/runtime_status.py并停启dashboard；保留原前端、Rust、collector和配置，不含C的三件删除或任何回滚。

- 合入：codex/T-OPS-20261027-asset-retention，c9e818c8e60826cad0b5a38fcdac49a70b86afbf，586320a→c9e818c纯快进；本地main已ff-only同步。
- 业务验证沿用3c74b63最终完整13/13、657通过/5跳过、直接0。后续到c9e818c只有文档/证据，业务指纹逐项重核一致；未为发布记录重跑全量门禁。
- [源与授权核对](deploy-dashboard-backend-c9e818c-20261028/source-verification.json)记录完整SHA、空差分/指纹、合入差分和既有门禁来源。

## 本地Go工具

- 按相同构建参数从固定c9e818c重建，摘要与最终门禁产物一致：ea914351794e03d6266299437149baf842fb95675d07442da8edb1ed0aef7a39。
- version/help在配置加载前返回0；同目录暂存后替换本地quant-go/bin/xnlh-ctl。
- 原25f20fdc…字节保存在quant-go/bin/xnlh-ctl.bak-25f20fdc，复核一致；不是云端Rust xnlh-ops，也未部署Go serve。
- [采用收据](deploy-dashboard-backend-c9e818c-20261028/local-go.json)。

## 固定发布物与前基线

只发布两个后端文件，不上传HTML/JS/CSS。载荷逐字节匹配Git blob，AST通过；tar只含两份源码和manifest，gzip与解压tar两级摘要见[包清单](deploy-dashboard-backend-c9e818c-20261028/package.json)。

| 文件 | 发布前 | 发布后 |
|---|---|---|
| quant/dashboard/app.py | 7851f552c9081e493ec18b6d5051cd60db5a8248321f6428fd78df2981024844 | 085bd52e45de2aa9fcd9d4ff3984c34f935b613ff4cadbd65a7dac534f4c1f4c |
| quant/dashboard/runtime_status.py | 不存在 | 274bae7f5278ae52ac9d00d4e5fd3393059a185bcf5567d2c5c3f34677c37710 |

前检dashboard PID2900248，real2855416、collector2903448；三服务active/running，未认证API401。
原real运行/磁盘ad5ec661…、ops磁盘d8df08e5…；前端、Gunicorn配置、目录兼容入口与collector源码另做文件守卫。
没有读取生产数据库/凭据或认证财务API，没有取新财务基线，不将旧资金/持仓数值写成当前核查结果。
[前检](deploy-dashboard-backend-c9e818c-20261028/baseline.json)。

## 备份、切换与校验误报

- gzip+scp -O -C上传；两层摘要、严格普通成员、源码摘要/AST、旧源及旁路守卫通过。
- 原app、发布manifest及受新/旧SHA保护的rollback.py保存在/opt/xnlh/backup/dashboard-backend-c9e818c-20261027/；新模块的原状态明确为不存在。
- 两件同目录stage完成后再停止dashboard；确认inactive/MainPID0/Result=success/cgroup为空后逐件原子替换并启动。
- **新dashboard启动：2026-10-27 16:49:44 UTC，即北京时间2026-10-28 00:49:44；MainPID2934780。**
- 首次执行在启动后的最后参数比较处退出1：我把systemd ExecStart里的动态start_time/pid一起做了原值摘要，重启后必然不同。
  这是发布助手校验错误；实际文件切换、worker启动、401与旁路守卫已先完成。原[错误输出](deploy-dashboard-backend-c9e818c-20261028/activate-error.txt.gz)完整保留，不改写成退出0。
- 独立只读核对确认服务与新文件正确。修正仅限定归一化start_time/pid，精确复原停服前原始摘要；参数变化或未知格式仍拒绝。
  私有反例和真实比对见[诊断](deploy-dashboard-backend-c9e818c-20261028/activation-diagnosis.json)。没有再次停启服务、没有改生产业务源码迁就校验。
- [stage](deploy-dashboard-backend-c9e818c-20261028/stage.json) / [现场独立核对](deploy-dashboard-backend-c9e818c-20261028/activation-inspect.json) / [后检](deploy-dashboard-backend-c9e818c-20261028/post.json)。

## 最终验证与边界

- dashboard active/running，MainPID2934780、NRestarts0，两件新源码SHA/mode/owner符合清单；本次没有额外重启。
- real PID2855416和collector PID2903448、启动时点、重启数及可核对源码/二进制守卫保持前值；原前端文件逐件不变。
- 未认证/api/system_status返回401。发布后的helper做了只读主机探针，得到三个active服务及十项任务登记结构；未执行helper内的数据库检查或认证财务API，不把这些当生产财务完整性验收。
- 本地回退文件函数六项验证：新、混合、全旧均恢复旧app和新模块原本不存在的状态；第三方app/模块内容或坏备份在目标写入前拒绝。没有执行真实回滚。
- /tmp/xnlh-dashboard-backend-c9e818c-20261027在2026-10-27 17:22:02 UTC核对后逐件清除，backup留底；C批三个重复文件没有删除。
- [本地回退验证](deploy-dashboard-backend-c9e818c-20261028/rollback-local-tests.json) / [暂存清理](deploy-dashboard-backend-c9e818c-20261028/cleanup.json) / [收尾核验](deploy-dashboard-backend-c9e818c-20261028/verification.json)。

实际回滚另需用户明确批准。留底命令：python3 -B /opt/xnlh/backup/dashboard-backend-c9e818c-20261027/rollback.py --execute-approved。
它仅恢复旧app、核实后移除原本不存在的新helper并停启dashboard，不恢复数据库，不替换实盘或采集器。

## 系统示意图与交付状态

[查看示意图](SYSTEM_FLOW_20261028.md) · [PNG](SYSTEM_FLOW_20261028.png) · [SVG](SYSTEM_FLOW_20261028.svg)。
图以三个云端数据支路和本地运维边界说明职责，不新增页面、平台或自动同步。

状态：deployed_verified_pending_docs_merge。业务源c9e818c已经合入并发布；本次发布记录与图在codex/T-DEP-20261027-dashboard-backend另行提交，不未经批准追加到main。
