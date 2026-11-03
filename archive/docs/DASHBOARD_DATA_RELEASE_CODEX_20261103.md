# 面板数据加载双文件发布 — codex / 2026-11-03

## 授权、来源与范围

- user本轮明确“部署吧”；本批授权记录时间2026-11-02 17:45:50 UTC。只发布app.py、static/js/panel.js，备份/同目录stage与原子替换，仅停启xnlh-dashboard并核验清理。
- 来源4a18c3c1cf0c2add1e14fb9079cc40ecfa0737af；打包前git status为空、git diff 4a18c3c为空；受测业务/测试b1c39bd完整13/13、805通过/7跳过、直接退出0，4a仅追加文档。
- app.py：新05500d66f40fd188f2f0485831a9f92f7671e61d22ff2d6f459e2cad0ea9ecf9 / 91698字节；旧9aa33a084bd7e33e497fbca2edf1daca287db6cc041b287da3f6a4b1ab11641c。
- panel.js：新247ee945929867047008af89e7f7bc7abb076ea88bdf9219182c0d51731ccdf9 / 110886字节；旧9fbae3aa1fefb859fc8dd98e3eefd977d193cd542c0238241835c9306c5697fc。
- TAR 8b4e88679a2e71f577eda294824d257e0567adc017a07738be61eb1be2fccaaa / 215040字节；GZIP ee0632736fb7182673e5dd1271306d8e036fadd16ef65b40d42618ebbc22947a / 61832字节。
- main保持e1feecd，本轮未获合入指令，不推main。共享脚本基于已合主干，含此前未发的时窗说明；本批没有另改窗口规则、视频、落雪、HTML/CSS或壁纸。

## 前检（17:46:03 UTC）

三服务均active/running且NRestarts0。dashboard PID3073362 / 14:46:22 UTC，real PID3070170 / 11:35:16 UTC，collector PID2976573 / 10-29 08:45:00 UTC。面板旧两件摘要与预期匹配，原件mode0775、UID/GID1000保留。未认证/api/health和/api/fast_poll?account=1均401。

部署前仅查服务、源码/静态元数据、未认证入口及已有日志；没有生产读库、凭据访问或交易操作。日志有持仓与交易所查询限流提示，只作为当时日志事实，不作为财务/止损状态独立核验。本批不操作real和collector。

## 固定动作与留底

专属暂存/tmp/xnlh-dashboard-data-4a18c3c-20261103；原件备份/opt/xnlh/backup/deploy-dashboard-data-20261103-4a18c3c。上传前后GZIP/TAR与两成员SHA校验，验证Python AST，逐项复核旧文件/服务无漂移后，正常停止面板并核实PID0/cgroup为空，再逐文件同目录rename，启动面板。后检新PID/worker、两件SHA、其他静态件与real/collector未变化、未认证401及启动日志，成功后删除本批暂存并保留备份。

失败保留当次状态和原件，不自行回滚；若未来获明确回滚授权，使用备份app.py和static/js/panel.js分别install为目标同目录.rollback临时文件、验证旧SHA、在面板停止后逐件mv -T恢复，再只启动dashboard。回滚也不改交易进程/采集器/数据库。实际执行和前后证据追加在下方。


## 实际发布完成

- 2026-11-02 17:56:11 UTC正常停服，确认inactive/PID0及原cgroup无进程后，两件同目录原子替换；同秒启动新面板，master PID3075214、worker PID3075216。17:56:16 UTC初检通过并清理专属暂存。
- 2026-11-02 17:58:27 UTC独立后检仍active/running/NRestarts0；两件摘要与固定发布物逐字节匹配。HTML、CSS、视频、壁纸与Gunicorn配置的SHA/字节/mtime/权限均与前基线一致。
- real PID3070170、collector PID2976573及各自启动时点/NRestarts保持，不重启、不换件。两项未认证入口继续401，启动日志无Traceback/模块缺失/worker timeout。未访问认证财务API或生产数据库，因此不把此验证写成线上财务数据或真实API提速实测。
- 旧原件与baseline/source-manifest、阶段状态及receipt保存在/opt/xnlh/backup/deploy-dashboard-data-20261103-4a18c3c。远端/tmp/xnlh-dashboard-data-4a18c3c-20261103已删除，两个同目录stage均不存在；未执行回滚。
- 首次连接在SSH banner握手前超时，未创建暂存/上传/停服。改用已探通的7897代理后，只读复核服务与源SHA保持、该批暂存/备份均不存在，再执行一次完整发布。失败原始日志、只读复核与成功收据分别保留。
- 发布源4a18c3c来自codex候选分支；本轮授权仅部署，main仍是e1feecd，没有推main。面板数据加载修复与这些发布记录待后续明确合入；原待发时窗说明随当前共享脚本发布补齐，原信号/退出规则没改。
- [完整前后/执行材料](dashboard-data-release-20261103/)；[发布收据](dashboard-data-release-20261103/receipt.json)；[独立后检](dashboard-data-release-20261103/postcheck.json)。临时执行脚本已逐字节归档后删除，数据源/发布物/收据留在本地scratch，不向生产放常驻脚本。

## 仅供未来获准回退时使用（本轮未执行）

以下恢复同一备份的两件原件，只停启面板。执行前须按原规程另获回滚批准，并复核新/旧两件摘要与当时服务基线；不能因本页有命令就视为授权。

```bash
sudo -n systemctl stop xnlh-dashboard
sudo -n install -o 1000 -g 1000 -m 0775 /opt/xnlh/backup/deploy-dashboard-data-20261103-4a18c3c/app.py /opt/xnlh/quant/dashboard/.app.py.rollback-4a18c3c
sudo -n install -o 1000 -g 1000 -m 0775 /opt/xnlh/backup/deploy-dashboard-data-20261103-4a18c3c/static/js/panel.js /opt/xnlh/quant/dashboard/static/js/.panel.js.rollback-4a18c3c
sudo -n sha256sum /opt/xnlh/quant/dashboard/.app.py.rollback-4a18c3c /opt/xnlh/quant/dashboard/static/js/.panel.js.rollback-4a18c3c
# 上两行必须分别核对旧SHA 9aa33a08... 与 9fbae3aa...，确认停止且PID0后才继续。
sudo -n mv -T /opt/xnlh/quant/dashboard/.app.py.rollback-4a18c3c /opt/xnlh/quant/dashboard/app.py
sudo -n mv -T /opt/xnlh/quant/dashboard/static/js/.panel.js.rollback-4a18c3c /opt/xnlh/quant/dashboard/static/js/panel.js
sudo -n systemctl start xnlh-dashboard
```

## 主干归集（2026-11-03）

用户明确“合入吧”，候选043f9e9与本收尾记录从e1feecd快进归集main。相对完整门禁受测提交b1c39bd，后续差分均为文档与归档。生产面板仍以本页两件文件的发布收据为版本依据。
