# STOP01 生产发布独立验收（codex；2026-10-17）

- 执行交付：agy/T-DEP-20261017-SL01-preflight @ ac40d8d。
- 业务来源：e23f5db941f0fa6e4de6dac6868b72073b4bc342。
- 结论：新二进制上线与基础运行核验通过。本候选只汇总部署文档和限定证据结论，业务代码零变更，待用户批准合入main。

## 独立线上只读验证

codex于2026-10-17 05:07:22 UTC通过既有SSH读取服务属性、/proc、磁盘/旧备份及trading.log，不读生产数据库、不sudo、不上传文件、不控制服务、不下单。

```text
MainPID=2548010
NRestarts=0
ExecMainStartTimestamp=Sat 2026-10-17 04:52:00 UTC
ActiveState=active
SubState=running
123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06  /proc/2548010/exe
123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06  /opt/xnlh/bin/xnlh-real
f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad  /opt/xnlh/bin/xnlh-real.bak-f69dc785
new size=7881848 mode=755 uid=0 gid=0
backup size=7878648 mode=755 uid=0 gid=0
PID_STABLE=2548010
TEMP_DIRECTORY_ABSENT
```

读取窗口覆盖04:49:26至05:07:07心跳和04:52启动：参数签名bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85未变，独占锁获得，5标的加载、WS AllMids订阅、Boot同步360 bars。05:00整点再次同步360 bars、记录5信号，广度ON/CLOSED拦新仓；最新所读心跳05:07:07为$785.76、0仓、敞口0%。所读窗口未见panic/ERROR，不升级为所有历史日志零异常。

上述命令可复现：systemctl show xnlh-real -p MainPID -p ActiveState -p SubState -p NRestarts -p ExecMainStartTimestamp；用前后两次相同MainPID核对sha256sum /proc/PID/exe、目标文件与旧备份；stat记录字节/属主/权限；tail -n 70 /opt/xnlh/data/logs/trading.log。一次性脚本已清理，不落服务器。

## 数据与授权证据边界

04:49:50/04:52:18两次backup数值及SHA来自agy交付；相关本地副本与执行脚本已清理，codex未独立重验这两份副本或整段执行过程。此前04:20:01副本曾由codex只读独立核验，不能代替部署后副本。当前最新资金/仓位表述分别标明账面副本与日志时点，交易所实时持仓/未结订单仍未独立核查，不能由空SL影子键或event_log推出“无未决挂单”。

执行授权由agy交付报告记载在其会话取得，04:48:30为agy记录时刻，codex没有原始消息UTC佐证，不补造精确用户发言时刻。codex本轮仅做已允许的线上只读取证。旧备份保留，但回滚仍须用户明确授权，未执行回滚。

## 状态与接力

STOP01工程修复、代码合入与生产替换已完成；离线反例/回归证明与自然实盘事件观察分开。未在线上注入查询失败、试单或改Gate，不宣称自然查询失败下的真实止损成交已验收。下一张主动工程为STOP02独立保护对账，其后STOP03撤旧单追踪；均先离线、独立分支与最小复现，不因当前进程正常取消这些既有问题。

本次汇总来自agy三份Markdown，codex补证据边界、独立核验与当前交接，旧过程审阅分支只作追溯，不再分别合入。按文档级验证检查差分、Markdown与链接，不重复全量门禁。未修改任何生产文件或服务。
