# T-DEP-20261021-PATHS 发布准备（codex）

> **执行追加**：用户后续已批准合入及生产backup/部署/面板重启，限定发布已完成；本文件保留准备时点事实，当前状态以[实施收据](T_DEP_20261021_PATHS_EXECUTION_CODEX.md)为准。

- 用户“还是继续吧”后执行发布准备；尾项修复候选0b1cd96尚未批准合main。本分支从最新origin/main1635bf9创建，仅cherry-pick自身候选提交，业务源码与受测7561796逐文件一致。
- 本分支是统一后继候选，包含原修复与本次发布文档；若后续批准本分支，旧核查/修复/状态分支不再分别合。不将“继续”解释为合入、生产库读取、上传/安装/停启或回滚授权。
- 按xnlh-aliyun技能只读核查systemctl属性、源文件/二进制/运行exe SHA与脱敏心跳摘要。未读取.env/凭据、生产数据库，未运行会写状态或发送通知的ops命令。

## 发布边界与来源

| 运行端 | 更新内容 | 拟动作 |
|---|---|---|
| 本地WSL Go | quant-go/bin/xnlh-ctl，ELF产物1c9b4e331a1d… | 合入后独立更新；旧8f8b96f751b2…已备份本机scratch，当前未替换 |
| 云端Python | 下表9文件 | 暂停dashboard后逐文件同目录stage/核验/rename，写入方先于paths；完成后启动dashboard |
| 云端ops | /opt/xnlh/bin/xnlh-ops，2105c0846a38… | 校验/备份/原子替换，无常驻ops服务需要重启 |
| 保持运行 | xnlh-real、xnlh-market-collector | 不替换、不停启；不改配置、cron、库实体、Gate或阈值 |

Rust业务/测试来源7561796ad7e1ac4b261a83ce9f9a84444f71605d，全量13/13、450passed/6skip、数字退出0；新ops复用已绑定artifact。Go复用33d2dd079473b7949b4e8503a5725fae566caba7已验证产物，完整quant-go树与本候选diff为空；实际安装目标已确认Linux ELF。不重复构建/门禁，不发布云端Go服务。

## 云端文件精确范围

| 相对/opt/xnlh | 现场旧SHA前缀 | 包内新SHA前缀 |
|---|---|---|
| bin/xnlh-ops | 38756e4a2cc5… | 2105c0846a38… |
| quant/universe/config.py | 759a89cd00ef… | 38c1498685f1… |
| quant/dashboard/app.py | 2e4e7d620e98… | 526a4760ab77… |
| quant/hl/feed_watch.py | 5688ed349fa5… | b45d8e0e7236… |
| quant/hl/signal_auditor.py | 0537b0843f2c… | 3b70d2262373… |
| quant/config/paths.py | bbcc28a05aef… | b639f22bc62f… |
| quant/trading/db.py | cc31ed92287a… | 3372fdf9fd6d… |
| quant/trading/state.py | 284439f1499c… | ba32e54eb2ec… |
| quant/trading/pool_bridge.py | c94569fbc832… | fc29b588a721… |
| quant/universe/data_refresh.py | d78828bcc5e4… | 1d947bca5298… |

完整SHA、字节数、mode/uid/gid和原始时点见[证据JSON](T_DEP_20261021_PATHS_PREP_EVIDENCE_CODEX.json)。不新增模块、依赖或数据库迁移，不改目录实体/链接。旧SHA是本轮只读快照，执行前再核；漂移或未知时停止，不覆盖现场。

## 常驻消费者与观察边界

- 观察时三服务active；real PID2581079，运行/磁盘SHA80fb4cf1…；dashboard PID2613783，collector PID1755712。是该时点事实，不承诺未来不变。
- collector为python -m quant.scripts.market_collector；其入口/hl.client/signal_builder/market_calendar与候选的字节差异仅CRLF/LF，LF归一后同源。首次原始字节对照未通过，进一步归因后不作为业务故障。
- collector间接导入paths。云端旧paths与99cd4a6一致，候选仅取消顶层mkdir，所复用的常量/函数未改。保持其进程及已加载模块，不声称它重载了新模块；下次自然启动使用磁盘新版。
- 未见所列run_daily/signal_auditor进程，仅是时点/已知进程名核查，执行前重查并避开当前调度。逐文件rename不是10文件事务；先写入方后paths，停dashboard防止其加载混合模块，不宣称锁住所有外部手工进程。
- 所读最新日志10:02:14 UTC显示785.76/0仓，仅为引擎展示值。本批没有SQLite backup，capital精确值/peak/kill/consecutive_losses/Gate尚未核，不引用旧副本充当新基线。

## 本地准备验证

- payload为10个普通成员：9 Python+ops；已验证gzip/tar两层SHA、严格成员集合、无软/硬链、逐载荷SHA与9文件AST。包在scratch/path-release-prep-20261021/cloud-paths-7561796.tar.gz，未上传。
- Go help/version和ops heartbeat --help在私有env/HOME/CWD与禁网namespace退出0，私有目录无新增文件。仅是可启动检查，不升级为生产功能验收。
- 业务代码未改，复用13/13收据；本轮文档/包/帮助检查，不重复全量。回滚仅bash -n验证，未执行。临时脚本转存本文后清理，包/产物/Go旧备份与JSON保留。

## 执行前仍需完成

1. 用户批准统一候选合main；核对main业务内容与受测7561796一致，当前未获批准。
2. 单独允许当批production trading_log.db以mode=ro创建SQLite backup、gzip/scp下载、双层SHA、本地副本核查与专属远端临时目录清理。基线须含peak/kill/consecutive_losses/capital/equity节拍时间/Gate/在途键，日志与旧副本不能替代。
3. 刷新服务/运行磁盘SHA、10文件旧SHA和写入进程；将安装、备份、必要sudo、dashboard停启、临时清理逐项报备，再待用户明确“执行”。不继承既往部署许可，不自动回滚。

## 执行清单（未执行）

- 本地Go：复核旧8f8…及已准备备份，复制新ELF到同目录stage、验SHA、rename；不运行sync/check/account，不启动云端服务。
- 云端在专属/tmp上传gz/manifest，验证两层SHA、10普通成员和载荷，再复查旧SHA；备份10原件和清单至/opt/xnlh/backup/paths-20261021-7561796，逐项验后才能停面板。
- 预备所有同目录stage并核mode/owner/SHA；停dashboard确认MainPID=0；按manifest顺序逐项mv -T，state/db/data_refresh先、paths后，再换ops。失败退出，不自动回滚。
- 启动dashboard，核10文件SHA、新面板PID、real/collector原PID及运行exe不漂移、无stage残留；未认证HTTP应401。认证API需专用凭据授权，无则记未验证，不读主.env凑凭据。
- 获批部署后backup复核财务/风控/池状态与节拍；正常业务记录增长与异常漂移分开判断。观察自然cron，不人工通知/试单/开Gate。
- 回滚另行批准，只恢复以下10文件与dashboard，不恢复数据库、不操作real/collector。备份尚未在云端创建，下列脚本当前仅为已验证语法的计划。

## 精确回滚模板（待单独授权）

```bash
#!/usr/bin/env bash
set -euo pipefail
# Only after explicit approval for this rollback; no database restoration.
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/config/paths.py | cut -d ' ' -f1)" = bbcc28a05aefc9788c5ee2b5233f73537bd8fd4d82f62f7ed8e5ef6fcba7649f
case "$(sha256sum /opt/xnlh/quant/config/paths.py | cut -d ' ' -f1)" in bbcc28a05aefc9788c5ee2b5233f73537bd8fd4d82f62f7ed8e5ef6fcba7649f|b639f22bc62f03dd0a8f59d5cde2b76f7e0966818e369f2347dafc375c97e44d) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/bin/xnlh-ops | cut -d ' ' -f1)" = 38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33
case "$(sha256sum /opt/xnlh/bin/xnlh-ops | cut -d ' ' -f1)" in 38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33|2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/universe/config.py | cut -d ' ' -f1)" = 759a89cd00efc7e6591805b9856b7dce135487d868d3f0b8e51bb5573a7050f6
case "$(sha256sum /opt/xnlh/quant/universe/config.py | cut -d ' ' -f1)" in 759a89cd00efc7e6591805b9856b7dce135487d868d3f0b8e51bb5573a7050f6|38c1498685f142d11c1b5ad013a5a07bf7a9e1fffd0d76d998e6d07b8ca555e6) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/dashboard/app.py | cut -d ' ' -f1)" = 2e4e7d620e985a5587fb44d197982ddd7002a4e00654c098738096e628beb30d
case "$(sha256sum /opt/xnlh/quant/dashboard/app.py | cut -d ' ' -f1)" in 2e4e7d620e985a5587fb44d197982ddd7002a4e00654c098738096e628beb30d|526a4760ab77699d854c60d825b61ae0d2a98ce20cf559f25947b730895b41ae) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/hl/feed_watch.py | cut -d ' ' -f1)" = 5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6
case "$(sha256sum /opt/xnlh/quant/hl/feed_watch.py | cut -d ' ' -f1)" in 5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6|b45d8e0e723639ba0373b11e75ab644c7cc4272bda3e81e0d3b05602fd5719e7) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/hl/signal_auditor.py | cut -d ' ' -f1)" = 0537b0843f2c29ccb935333f1f4c67b091b535e5a4aef949d908d5ee623f6b40
case "$(sha256sum /opt/xnlh/quant/hl/signal_auditor.py | cut -d ' ' -f1)" in 0537b0843f2c29ccb935333f1f4c67b091b535e5a4aef949d908d5ee623f6b40|3b70d22623738cd518865a3e9dc789263be1c62ccad55f46f7c42052b81dc28b) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/trading/db.py | cut -d ' ' -f1)" = cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede
case "$(sha256sum /opt/xnlh/quant/trading/db.py | cut -d ' ' -f1)" in cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede|3372fdf9fd6d40cd2b9012d76ddfdf542daf1f6671d7a3fbb7bd11d7a913ec6b) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/trading/state.py | cut -d ' ' -f1)" = 284439f1499ce4b9513895e6d0a0e408524164ed0fa89707eb22d9524e5a6610
case "$(sha256sum /opt/xnlh/quant/trading/state.py | cut -d ' ' -f1)" in 284439f1499ce4b9513895e6d0a0e408524164ed0fa89707eb22d9524e5a6610|ba32e54eb2ecc2682abf86be19fa030e640854fdabec04874baee736c86add56) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/trading/pool_bridge.py | cut -d ' ' -f1)" = c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c
case "$(sha256sum /opt/xnlh/quant/trading/pool_bridge.py | cut -d ' ' -f1)" in c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c|fc29b588a72159ec07615f3ab984da5048ecba80f558d6eee08cba08b6a31c7d) ;; *) exit 1 ;; esac
test "$(sha256sum /opt/xnlh/backup/paths-20261021-7561796/quant/universe/data_refresh.py | cut -d ' ' -f1)" = d78828bcc5e438fd1c7b27574459a09a6488fb99ad2ecc8f2c73e24f76c7fade
case "$(sha256sum /opt/xnlh/quant/universe/data_refresh.py | cut -d ' ' -f1)" in d78828bcc5e438fd1c7b27574459a09a6488fb99ad2ecc8f2c73e24f76c7fade|1d947bca529815e658605acc240979691acad2c90500283dc14ed5b264cd1467) ;; *) exit 1 ;; esac
sudo -n systemctl stop xnlh-dashboard
sudo -n install -m 775 -o 1000 -g 1000 -- /opt/xnlh/backup/paths-20261021-7561796/quant/config/paths.py /opt/xnlh/quant/config/.paths.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/config/.paths.py.rollback-paths-7561796 | cut -d ' ' -f1)" = bbcc28a05aefc9788c5ee2b5233f73537bd8fd4d82f62f7ed8e5ef6fcba7649f
sudo -n mv -T -- /opt/xnlh/quant/config/.paths.py.rollback-paths-7561796 /opt/xnlh/quant/config/paths.py
sudo -n install -m 755 -o 0 -g 0 -- /opt/xnlh/backup/paths-20261021-7561796/bin/xnlh-ops /opt/xnlh/bin/.xnlh-ops.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/bin/.xnlh-ops.rollback-paths-7561796 | cut -d ' ' -f1)" = 38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33
sudo -n mv -T -- /opt/xnlh/bin/.xnlh-ops.rollback-paths-7561796 /opt/xnlh/bin/xnlh-ops
sudo -n install -m 775 -o 1000 -g 1000 -- /opt/xnlh/backup/paths-20261021-7561796/quant/universe/config.py /opt/xnlh/quant/universe/.config.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/universe/.config.py.rollback-paths-7561796 | cut -d ' ' -f1)" = 759a89cd00efc7e6591805b9856b7dce135487d868d3f0b8e51bb5573a7050f6
sudo -n mv -T -- /opt/xnlh/quant/universe/.config.py.rollback-paths-7561796 /opt/xnlh/quant/universe/config.py
sudo -n install -m 644 -o 0 -g 0 -- /opt/xnlh/backup/paths-20261021-7561796/quant/dashboard/app.py /opt/xnlh/quant/dashboard/.app.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/dashboard/.app.py.rollback-paths-7561796 | cut -d ' ' -f1)" = 2e4e7d620e985a5587fb44d197982ddd7002a4e00654c098738096e628beb30d
sudo -n mv -T -- /opt/xnlh/quant/dashboard/.app.py.rollback-paths-7561796 /opt/xnlh/quant/dashboard/app.py
sudo -n install -m 644 -o 0 -g 0 -- /opt/xnlh/backup/paths-20261021-7561796/quant/hl/feed_watch.py /opt/xnlh/quant/hl/.feed_watch.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/hl/.feed_watch.py.rollback-paths-7561796 | cut -d ' ' -f1)" = 5688ed349fa555d74627494f1ef60b0d77a8dcf68cd232db684f7518e6b894d6
sudo -n mv -T -- /opt/xnlh/quant/hl/.feed_watch.py.rollback-paths-7561796 /opt/xnlh/quant/hl/feed_watch.py
sudo -n install -m 775 -o 1000 -g 1000 -- /opt/xnlh/backup/paths-20261021-7561796/quant/hl/signal_auditor.py /opt/xnlh/quant/hl/.signal_auditor.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/hl/.signal_auditor.py.rollback-paths-7561796 | cut -d ' ' -f1)" = 0537b0843f2c29ccb935333f1f4c67b091b535e5a4aef949d908d5ee623f6b40
sudo -n mv -T -- /opt/xnlh/quant/hl/.signal_auditor.py.rollback-paths-7561796 /opt/xnlh/quant/hl/signal_auditor.py
sudo -n install -m 644 -o 0 -g 0 -- /opt/xnlh/backup/paths-20261021-7561796/quant/trading/db.py /opt/xnlh/quant/trading/.db.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/trading/.db.py.rollback-paths-7561796 | cut -d ' ' -f1)" = cc31ed92287aae21575f8fb1140716555927f3723db1ec813b1a32e28d937ede
sudo -n mv -T -- /opt/xnlh/quant/trading/.db.py.rollback-paths-7561796 /opt/xnlh/quant/trading/db.py
sudo -n install -m 775 -o 1000 -g 1000 -- /opt/xnlh/backup/paths-20261021-7561796/quant/trading/state.py /opt/xnlh/quant/trading/.state.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/trading/.state.py.rollback-paths-7561796 | cut -d ' ' -f1)" = 284439f1499ce4b9513895e6d0a0e408524164ed0fa89707eb22d9524e5a6610
sudo -n mv -T -- /opt/xnlh/quant/trading/.state.py.rollback-paths-7561796 /opt/xnlh/quant/trading/state.py
sudo -n install -m 644 -o 0 -g 0 -- /opt/xnlh/backup/paths-20261021-7561796/quant/trading/pool_bridge.py /opt/xnlh/quant/trading/.pool_bridge.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/trading/.pool_bridge.py.rollback-paths-7561796 | cut -d ' ' -f1)" = c94569fbc83253368ccf18d9d0685d3d00548b8e24b1bb1e273d2a6e473da45c
sudo -n mv -T -- /opt/xnlh/quant/trading/.pool_bridge.py.rollback-paths-7561796 /opt/xnlh/quant/trading/pool_bridge.py
sudo -n install -m 644 -o 0 -g 0 -- /opt/xnlh/backup/paths-20261021-7561796/quant/universe/data_refresh.py /opt/xnlh/quant/universe/.data_refresh.py.rollback-paths-7561796
test "$(sha256sum /opt/xnlh/quant/universe/.data_refresh.py.rollback-paths-7561796 | cut -d ' ' -f1)" = d78828bcc5e438fd1c7b27574459a09a6488fb99ad2ecc8f2c73e24f76c7fade
sudo -n mv -T -- /opt/xnlh/quant/universe/.data_refresh.py.rollback-paths-7561796 /opt/xnlh/quant/universe/data_refresh.py
sudo -n systemctl start xnlh-dashboard
systemctl is-active xnlh-dashboard
```
