# B 批：现有面板运行说明补齐

> **当前方案已调整**：用户明确要求“保留 B 批成果，只是不显示在面板上”。本报告和截图保留为原候选证据；新增界面已撤回，后端接口、检查与回归仍保留。当前状态见[前端恢复记录](DASHBOARD_BACKEND_ONLY_CODEX_20261027.md)，不得把下文旧截图当作当前面板。

日期：2026-10-27；执行/复核：codex 独立，无子代理。
业务源：0e01c603079bfa76f4ccca50f1262af87f18b36f；
分支：codex/T-FIX-20261027-dashboard-runtime。
远程主干基点 586320a9246d2a9eb084ef4fd8727b5e0a57f569；承接已推送的 A 批 31b4eb4，
原调查/A 候选不要再分别合入。本批没有合入、安装工具或生产操作。

## 1. 范围与结果

按用户“继续下一批吧”实施调查第 7 节 B，保留壁纸、导航和原有交易/信号/费用口径。
只在现有系统页增加运行链和计划登记；不新建平台、不连接本地与云端、不改模型或目录。
API 的 host/data_root 明确当前面板所观察的主机及数据目录，本地文件不冒充云端当前状态。

已复现旧 /api/system_status 仍列 dca、缺少逐链观测的四项失败，见[原反例输出](dashboard-runtime-20261027/before.log)。
过去定向测试主要覆盖账户/费用/信号展示，没有断言逐链来源与旧健康结果失效。
本次通过真实认证 Flask 入口、实际共享脚本和私有数据固化回归。

### 观测字段与时间窗

每条返回 id/title/status/detail/source/at；外层携带 observed_at/host/data_root/scope。
外层 valid=true 只表示响应格式有效，各条状态独立，不等于所有系统健康。

| 条目 | 实际来源 / 展示范围 | 判定与限制 |
|---|---|---|
| 三项服务 | 一次 systemctl show：real/dashboard/collector | 1.5 秒超时；失败返回 unknown，内存未知不填 0；移除 dca |
| 引擎落盘 | trading_log.db / equity.ts | 最新落盘不超过 10 分钟；未来报异常，过期提醒；不等于交易所账户对账 |
| 引擎 K 线 | 生效池 + alpha_os.db / ohlcv_1h | 逐标的检查闭合 bar，取最旧者；缺成员不绿；沿用 ops 150 分钟 bar 起点窗口 |
| 盘口样本文件 | market_data 下 gzip 分片修改时间/大小 | 3 分钟更新窗；目录扫描限时/限量；只证明文件更新，未解析内容或证明全部标的完整 |
| 逐笔样本文件 | trades 下 gzip 分片修改时间/大小 | 3 分钟更新窗；旧文件显示暂无新样本，不能仅凭安静市场判进程死亡 |
| 选股→池配置 | universe.kv 的轮换/桥接记录 + pool_symbols | pending/到期提醒；只核提交记录，不冒称引擎已加载；沿用 14 天并对齐周二 12:15 UTC |
| 广度门禁 | shadow_state.breadth_gate_state | 严格 JSON/状态/数值/UTC；超过 36 小时不绿；ON 拦新仓、OFF 此门禁放行 |
| 定时巡检 | logs/heartbeat.log 最后完成块 | 新失败覆盖旧 OK；未完成新轮提醒；15 分钟提醒、60 分钟异常；不导出原始日志 |
| 巡检告警回执 | real_heartbeat_state.json / last_alert | 正值只标历史发送接口回执；零/缺失显示未核实；不证明当前通知链或实际收件 |
| 浏览器报价流 | 当前连接 + 本地最近 20 秒接收价格 | 与服务器链独立，时间来自真实接收时刻；浏览器有价不能点亮引擎 K 线 |
| 十种计划登记 | 当前面板用户 crontab | 仅返回已识别任务名称、五段 UTC cron 和登记状态；不返回命令/环境；未提供各作业最近执行收据 |

十项计划为 heartbeat/breadth/doctor/fills/report/signals/preflight/run_daily/账本备份/选股库备份。
登记是中性状态，不能替代一次执行成功或备份恢复验证。

前端每 30 秒随既有慢轮询获取；接口失败立即丢弃旧成功，90 秒无新响应自动失效，
秒级刷新同时清除旧服务行。时间非法、未来或缺来源不显示已核实。
行情新鲜度 API 只选已闭合 bar；顶栏 QUOTES 代表面板可用报价，不再冒充引擎 WS。
本批只为新增运行区提高对比度和自适应列数，未重做其它页面样式。

## 2. 文件与副作用边界

- [runtime_status.py](../../quant/dashboard/runtime_status.py)：纯只读主机观测。SQLite mode=ro、查询限时/限行，
  不调用建表/WAL 初始化 helper；缺库不创建。日志/状态/目录读取限量，返回错误不带原始凭据 URL。
- [app.py](../../quant/dashboard/app.py)：现有认证 /api/system_status 接线；复用同一次 Gate 结果；
  /api/data_status 选闭合 bar，不改引擎或选股输入。
- Python 与 Go 三对现有 HTML/JS/CSS 保持逐字节一致。Go serve 没有这份新 Python runtime API 时显示未核实，
  本批不扩写 Go 后端，也不把它称为线上面板。
- [Python 发布清单](../../quant/scripts/deploy.py)及 [Go 发布清单](../../quant-go/pkg/ops/deploy.go)
  补入新模块；正式清单测试同时防漏。Gunicorn 入口和部署动作未改。
- 无新增第三方依赖、认证放宽、HTTP 控制入口、凭据读取、数据库写入或策略/风控变更。

实际发布至少要包含 app.py、runtime_status.py 及三项前端资源；只上传旧 app.py 会漏导入依赖。
这里仅给交付闭包，不构成部署授权。面板服务用户读取系统元数据/crontab/样本的线上权限待发布核验。

## 3. F4 一次有限裁决

[正式测试](../../quant/tests/test_selection_closed_bar_observation.py)
固定 2026-10-27 12:15 UTC，用真实 FeedWatcher 解析、私有 SQLite、
真实 _load_1h_data/evaluate_symbol/_generate_signal，仅替换 HTTP/DNS 与时钟，未联网。

- 96 根合成小时线末根起点 12:00，当时未闭合，fetch_candles 返回了它。
- 默认 evaluate_symbol 把该根传到信号生成入口；显式 cutoff_date=2026-10-27
  则截断至当天零点之前。两者边界确实不同。
- 本用例未证明该根在周二评估中改变最终评分/池/成交，不将输入差异直接定性为已发生前视交易。
- 本批不改 feed、rolling_engine、突破函数或风险参数。若后续要统一截止策略，
  先限定评估时点和实际消费 bar 的验收，再单独确认实现范围；不自动新增大扫描或研究任务。

面板的闭合线观测已修，不等于选股行为已改变或 F4 的所有结果影响已证明。

## 4. 验证与证据

1. [定向最终输出](dashboard-runtime-20261027/targeted.log)：**114 passed，27.41 秒，退出 0**。
   覆盖认证先于探针、缺库不建、只读文件摘要、局部失败、未来/陈旧/缺标的/坏 JSON、
   新失败不被旧 OK 掩盖、真实 fetch 失败/过期/转义、两套脚本、既有只读/WSGI/环境/信号/费用兼容及 F4。
2. [部署清单定向测试](dashboard-runtime-20261027/deploy-manifest.log)：Go 与 Python 目标路径完全相同、所有成员存在。
3. [真实浏览器收据](dashboard-runtime-20261027/browser.json)：
   认证 Flask 私有 fixture 响应驱动实际模板/脚本；Chrome 独立临时 profile、CDP 1440/390 像素视口，
   19 行（8 项服务端事实 + 浏览器报价 + 10 项登记）均呈现，页面无横向溢出，人工查看文本可读。
   fetch/WebSocket 是离线替身，截图服务/数据均为私有 fixture，不是生产现场。
   [电脑截图](dashboard-runtime-20261027/desktop.png) / [手机截图](dashboard-runtime-20261027/mobile.png)。
4. **固定业务源完整门禁：13/13 PASS**；TESTS **659 passed / 5 skipped**，
   门禁 87.18 秒，外部单调 87.32 秒，子进程直接退出 **0**。
   [原始日志](dashboard-runtime-20261027/full.log) /
   [直接收据](dashboard-runtime-20261027/full.json) 绑定完整 SHA、源文件、解释器、实际 Rust 后端和日志摘要。
   5 项跳过不算已验证，门禁通过也不等于生产自然成交验收。
5. 门禁临时构建的 Go CLI 已核对后恢复原字节 25f20fdc...；
   本地工具未安装候选。A 批首轮合成回测一致性偶发失败仍按[原报告](GO_INSPECTION_FIX_CODEX_20261027.md)
   保留，原因未明；本轮通过不追认其根因已修。
6. 新业务差分自查、共享资源/发布闭包、文档链接、原任务与十三项准则保留检查见
   [收尾校验](dashboard-runtime-20261027/verification.json)。复核由 codex 本人完成，没有调用子代理。

## 5. 交付状态与停止点

B 的有限实现与离线验收结束。候选仍待用户合入；没有 SSH、生产读库/凭据访问、上传、
配置变更、重启、部署、回滚或实单。线上仍按 STATUS 的带时点记录解释。
C 资产保留与处置未开始；不用这次页面补齐替代清理授权。
